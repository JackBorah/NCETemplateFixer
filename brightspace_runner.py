"""Interactive Brightspace login, recording, and CSV batch runner."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import course_steps
from batch_report import BatchReport
from course_navigation import open_course_by_name

DEFAULT_BASE_URL = "https://sunydleqa-sunydle.brightspace.com"
CLASSIC_BASE_URL = "https://mylearning.suny.edu"


def confirm_course(course_name: str) -> bool:
    while True:
        answer = input(f"Run course {course_name}? YES to run / NO to skip: ").strip().casefold()
        if answer in ("yes", "y"):
            return True
        if answer in ("no", "n"):
            return False
        print("Please enter YES or NO (any capitalization).")


def read_courses(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if "course_name" not in fields or len(set(fields)) != len(fields):
            raise ValueError("CSV needs a course_name header and no duplicate headers.")
        courses = []
        seen = set()
        for line, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV line {line}: number of values does not match headers.")
            course = {key: value.strip() for key, value in row.items()}
            course_name = course["course_name"]
            if not course_name:
                raise ValueError(f"CSV line {line}: course_name must not be empty.")
            if course_name.casefold() in seen:
                raise ValueError(f"CSV line {line}: duplicate course_name {course_name}.")
            seen.add(course_name.casefold())
            courses.append(course)
    if not courses:
        raise ValueError("CSV has no courses.")
    return courses


def normalize_base_url(value: str) -> str:
    parsed = urlparse(value.strip())
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment):
        raise ValueError("Enter only the HTTPS Brightspace site origin, e.g. https://school.brightspace.com")
    return f"https://{parsed.netloc}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--classic', action='store_true',
                        help='Use Classic Content for the courses in the CSV')
    parser.add_argument("--base-url",
                        help="Site origin (default: mylearning.suny.edu for classic, SUNY QA for NCE)")
    parser.add_argument("--csv", type=Path, help="CSV with course_name and optional additional columns")
    parser.add_argument("--record", action="store_true", help="Record actions on the first CSV course only")
    parser.add_argument("--limit", type=int, help="Process only the first N courses")
    parser.add_argument("--confirm-each", action="store_true", help="Ask before each course")
    parser.add_argument("--start-module", type=int, default=1, help="First module to process (default: 1)")
    parser.add_argument("--end-module", type=int, default=15, help="Last module to process (default: 15)")
    parser.add_argument("--slow-ms", type=int, default=350,
                        help="Delay between browser actions in milliseconds (default: 350; 0 disables)")
    args = parser.parse_args(argv)
    try:
        workflow = course_steps
        if args.classic:
            import classic_steps
            workflow = classic_steps
        base_url = normalize_base_url(args.base_url or (CLASSIC_BASE_URL if args.classic else DEFAULT_BASE_URL))
        login_url = f"{base_url}/d2l/login?logout=1"
        if args.limit is not None and args.limit < 1:
            raise ValueError("--limit must be at least 1.")
        if args.slow_ms < 0:
            raise ValueError("--slow-ms must be zero or greater.")
        if not 1 <= args.start_module <= args.end_module <= 15:
            raise ValueError("Module range must satisfy 1 <= --start-module <= --end-module <= 15.")
        if not args.record and not course_steps.CONFIGURED:
            raise ValueError("First record your workflow and configure course_steps.py. See README.md.")
        # Import lazily so CSV validation can be tested without installing browsers.
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            print(f"Opening a visible browser; action delay: {args.slow_ms} ms.")
            browser = playwright.chromium.launch(headless=False, slow_mo=args.slow_ms)
            try:
                context = browser.new_context()
                context.set_default_timeout(30_000)
                context.set_default_navigation_timeout(60_000)
                page = context.new_page()
                page.goto(login_url, wait_until="domcontentloaded")
                print("Log in in the browser, including SSO/MFA. Return here once your Brightspace homepage is visible.")
                input("Press Enter when login is complete: ")
                csv_path = args.csv or Path(input("Path to courses CSV: ").strip().strip('"'))
                courses = read_courses(csv_path)
                if args.limit:
                    courses = courses[:args.limit]
                if args.record:
                    open_course_by_name(page, courses[0], base_url)
                    print("In Playwright Inspector, select Record and perform your workflow.")
                    print("Select Python (sync), copy the code before resuming, then click Resume to finish.")
                    print("Recording performs real actions on this first course.")
                    page.pause()
                    return 0

                print(f"Ready to apply your configured steps to {len(courses)} course(s):")
                print(f"Modules {args.start_module}-{args.end_module}: preserve module images, move overview text, verify, then remove overview topics.")
                for course in courses:
                    print(f"  {course['course_name']}")
                if input("Type RUN to proceed: ").strip().casefold() != "run":
                    print("Cancelled.")
                    return 0
                output_dir = Path(__file__).resolve().parent / "results"
                output_dir.mkdir(exist_ok=True)
                report = output_dir / f"run-{datetime.now():%Y%m%d-%H%M%S-%f}.csv"
                print(f"Report: {report}")
                completed = 0
                skipped = 0
                with BatchReport(report, courses, args.start_module, args.end_module) as handle:
                    writer = handle
                    writer.writeheader()
                    handle.flush()
                    for index, course in enumerate(courses, 1):
                        course_name = course["course_name"]
                        report_fields = dict(course_name=course_name, start_module=args.start_module, end_module=args.end_module)
                        if args.confirm_each and not confirm_course(course_name):
                            writer.writerow(dict(report_fields, status="skipped", detail="User skipped"))
                            handle.flush()
                            skipped += 1
                            print(f"Skipped: {course_name}")
                            continue
                        print(f"[{index}/{len(courses)}] Course {course_name}")
                        workflow_started = False
                        try:
                            open_course_by_name(page, course, base_url)
                            report_fields['course_url'] = f"{base_url}/d2l/home/{course['course_id']}"
                            writer.writerow(dict(report_fields, status='in_progress', detail='Started; final completion not yet recorded.'))
                            course['_flush_report'] = handle.flush
                            workflow_started = True
                            workflow.apply_steps(page, course, base_url,
                                                 start_module=args.start_module, end_module=args.end_module)
                        except course_steps.NoModulesFound as exc:
                            writer.writerow(dict(report_fields, status="skipped", detail=str(exc)))
                            handle.flush()
                            skipped += 1
                            print(f"Skipped: {course_name} — {exc}")
                            print(f"  Course link: {report_fields['course_url']}")
                            continue
                        except Exception as exc:
                            writer.writerow(dict(report_fields, status="failed", detail=str(exc)))
                            handle.flush()
                            print(f"Stopped on course {course_name}: {exc}")
                            if isinstance(exc, course_steps.PreflightError):
                                print("Module discovery failed before editing; no course changes were made.")
                            elif workflow_started:
                                print("Some changes may already have been saved. Review before rerunning.")
                            else:
                                print("Course navigation failed before editing; no course changes were made.")
                            input("Inspect the browser, then press Enter to close: ")
                            return 1
                        writer.writerow(dict(report_fields, status="passed", detail="Workflow and its assertions completed"))
                        handle.flush()
                        completed += 1
                print(f"Finished: {completed} course(s) completed, {skipped} skipped.")
                if completed == 0:
                    print("No course actions were performed.")
                input("Inspect the browser, then press Enter to close: ")
                return 0
            finally:
                browser.close()
    except (ValueError, OSError, ImportError) as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nStopped by user. Review any partially completed course before rerunning.")
        raise SystemExit(130)
