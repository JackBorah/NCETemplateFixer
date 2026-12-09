# Brightspace module overview cleanup

Each batch now writes both `results/run-<timestamp>.csv` (all selected courses) and
`results/run-<timestamp>-attention.csv` (everything not fully completed). Both modes
include course names, resolved course links, module ranges, completed/skipped counts,
and details. Statuses describe this run: `completed`, `partially_modified` (some
modules completed but others skipped or the run stopped), `possibly_modified`
(a write may have happened but no module finished), `unmodified`, and `not_started`.
Courses left after a stop are included as `not_started`. Links are blank until a
course has been resolved by name. Missing overviews may indicate a previous run;
they are not proof that the course is already complete. Reports update at module
checkpoints and on normal error/interruption exits; they do not reconstruct old runs.

Top-level modules accept `Module N` followed by anything,
including no suffix, punctuation, or letters without a separating space. Examples:
`Module 1`, `Module 1: Origins`, `Module 1-Introduction`, `Module 1 (Start Here)`,
and `Module 1Overview`. Matching ignores case and cosmetic whitespace. The full
number is read, so `Module 10` never matches Module 1. Overview topics must start
with the matching `Module N` and contain the word `Overview` anywhere in the name,
such as `Module 1: Origins Overview` or `Module 1 Overview - Start Here`.
`Module 1` and `Module 1 Quiz` alone are not overview topics.
If multiple overview topics match within a module, the script stops before editing rather
than choosing one. This naming rule applies to both classic and NCE.
Arbitrary titles without a Module number are not mapped by position.
Overview topics also still accept `UNIT 1 Origins Overview`; Unit numbering can
differ from its containing module.
Reading overviews such as `Epics Overview` are excluded. All 15 numbered top-level
modules are still required. Course and module names are never renamed.

## Classic Brightspace — CSV batches

Classic mode uses the same login, name-based course search, CSV batch loop, confirmations, module ranges, skips, and run reports as NCE. Only the Content-area workflow differs. The former restriction to course 2889135 has been removed. Classic mode defaults to `https://mylearning.suny.edu`; use `--base-url` to select another Brightspace site.

1. Create `courses.csv` with the same format used for NCE (exact course selector names, one per row):

   ```csv
   course_name
   Exact name of first course
   Exact name of second course
   ```

2. Open PowerShell in this project directory and run:

   ```powershell
   .\.venv\Scripts\python.exe brightspace_runner.py --classic --csv courses.csv --confirm-each
   ```

3. Log in in the visible browser, complete MFA, then press Enter in PowerShell. Type `RUN`, then answer `YES` or `NO` for each course. Omit `--confirm-each` to process the list without per-course prompts. If `--csv` is omitted, the runner prompts for its path.
4. The script searches each course by name, opens classic Content, preserves the overview styling and existing module images, and updates descriptions through **Source Code → Save → Update**. It verifies each saved copy before removing the overview topic, retaining the underlying source file. Icon uploads and caches are scoped to the current site and course.
5. Review the console and `results/run-*.csv` report, then press Enter to close the browser. Per-module backups are in `results/classic-<course-id>-...`. Courses with no modules and modules without overviews are skipped; other errors stop the batch for review, as in NCE.

To process only the first CSV course and Module 1:

```powershell
.\.venv\Scripts\python.exe brightspace_runner.py --classic --csv courses.csv --limit 1 --end-module 1 --confirm-each
```

To start at Module 4 for every course in the CSV:

```powershell
.\.venv\Scripts\python.exe brightspace_runner.py --classic --csv courses.csv --start-module 4 --confirm-each
```

`--base-url`, `--slow-ms`, `--record`, and the other shared runner options also work in classic mode. The legacy `debug_classic.py` and repair helper still default to the original single test course; use the main runner for CSV batches. This CSV integration has not been tested, as requested.

Live validation on November 17, 2026 completed Modules **1, 2, and 3** in course **2889135**. Saved descriptions were verified; overview topics were removed with their source files retained. Module 2 required repair from its retained source file after an iframe-loading race; that race is now fixed with document-load and nonempty-content checks. The repaired description was verified and visually inspected. Module 3 completed automatically with those fixes. No other course was edited. Modules 4–15 were not changed during this test. To continue this historical test course, put only its exact course name in `courses.csv` and run:

```powershell
.\.venv\Scripts\python.exe brightspace_runner.py --classic --csv courses.csv --start-module 4
```

Reports: `results/classic-2889135-20261117-110233-939130/module-01.json` and `results/classic-2889135-20261117-111452-553074/repair-module-02-112003.json`, and `results/classic-2889135-20261117-112031-562684/module-03.json`. Screenshots: `results/classic-module-01-verified.png` and `results/classic-module-02-verified.png`.

## New Content Experience

The runner logs in through your browser, searches each CSV course by its full name, and processes Modules 1–15. The SUNY QA login URL is already configured. Your original recording is preserved in `recordings/single_module_original.py`.

The browser is always visible, with a 350 ms delay between browser actions. Use `--slow-ms 750` for slower playback or `--slow-ms 0` for normal speed. After a batch finishes, the browser stays open until you press Enter in PowerShell. Course discovery uses background read-only requests; edits are performed in the visible browser.

For each module, it keeps the title page's existing images and moves only the overview's text and text formatting into the top-level module description. It centers headings, adds blank-line spacing after each bullet, saves, and reopens the description to verify both the text and preserved images. Only after verification does it remove the original overview topic. Course and module names remain unchanged.

## 1. Install once

Open PowerShell in this project directory:

```powershell
cd "C:\Users\borah\OneDrive\Documentos\ChatGPT\NCETemplateFixer"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

If `.venv` already exists and Playwright is installed, skip installation. Commands below use its Python executable explicitly; you do not need to activate it. With `(.venv)` in your prompt, `python .\brightspace_runner.py ...` also works. Do not run just `brightspace_runner.py ...` in PowerShell.

## 2. Prepare courses.csv

Copy `courses.example.csv` to `courses.csv`. Use only the full existing course name:

```csv
course_name
Jack Borah - NCE Test 1
```

Add one course per row. Names must exactly match the course selector link. Quote names containing commas, for example `"Biology, Section A"`. Save as CSV UTF-8 if using Excel. No IDs or new course names are required.

## 3. Test Module 1 in one practice course

The workflow is now configured; you do not need to paste the old recording again. Run:

```powershell
.\.venv\Scripts\python.exe brightspace_runner.py --csv courses.csv --limit 1 --end-module 1 --confirm-each
```

1. Log in at the SUNY QA page in the browser that opens, including any MFA.
2. Return to PowerShell after your Brightspace homepage loads and press Enter.
3. Check the course name and module range, then type `RUN`.
4. Type `YES` at the course confirmation prompt.
5. Watch Module 1 run. After completion, check its top-level description, bullet spacing, heading alignment, links, and images in Brightspace. Confirm the original Module 1 Overview topic was removed.

This changes the practice course. It is not a dry run. `--limit 1` limits the number of courses; `--end-module 1` limits the modules processed.

Confirmations accept any capitalization: `Yes`, `yes`, and `YES` all run the course. Enter `NO` to skip. A blank answer or typo asks again. The terminal reports completed and skipped counts so an entirely skipped batch is explicit.

## 4. Finish the same course, then run other courses

After the Module 1 test succeeds, finish Modules 2–15 in that same course:

```powershell
.\.venv\Scripts\python.exe brightspace_runner.py --csv courses.csv --limit 1 --start-module 2 --confirm-each
```

For other courses that have not been processed, put only those names in your CSV and run:

```powershell
.\.venv\Scripts\python.exe brightspace_runner.py --csv courses.csv --confirm-each
```

By default, the runner checks Modules 1–15. A module without a matching overview topic is skipped without editing or requiring a previous completion report. Its name, module link, and skip reason appear in the console and in a module JSON report in `results/`. Remaining modules and courses continue, including when all overview topics are absent. Ambiguous overview matches still stop the run. Omit `--confirm-each` for automatic continuation after the initial `RUN` confirmation.

## 5. Module discovery and formatting

Module and overview matching tolerates extra spaces, nonbreaking spaces, and capitalization differences, including `Module  15: Title`. The original titles are preserved for navigation; the script does not rename them. If a module is still missing, the error lists the actual top-level titles returned by Brightspace to help diagnose the mismatch.

After opening a course, the script clicks **Content**, reads the course structure, and validates the 15 numbered top-level modules. Module subtitles are optional. It selects a unique Module/Unit overview within each selected module, including nested content. Missing overviews are skipped and logged; ambiguous matches stop before editing. Reading overviews such as `Epics Overview` and `Period Introduction Overview` are excluded. Paragraph-only overviews are supported; headings are centered only when present. IDs are discovered independently for each course.

Discovery uses read-only Brightspace API requests with the signed-in browser session and negotiates the supported LE API version. If this site's API does not accept the session or account permissions, discovery stops before editing; an authenticated navigation recording or a supported API authentication method will be needed to adapt discovery. See [D2L's content API](https://docs.valence.desire2learn.com/res/content.html) and [API version discovery](https://docs.valence.desire2learn.com/res/apiprop.html).

The script uses the recorded iframe titles and Options > Edit actions. It transfers formatted text through the rich-text editor instead of relying on the system clipboard. Existing destination images and their layout wrappers are retained above the overview text. The overview's banner, other images, embedded media, scripts, stylesheets, and image-based styling are excluded. Text, headings, lists, and text links are retained; headings are centered and each list item's bottom margin is set to `1em`. Existing description text is replaced to avoid duplicate overviews, but existing module images are preserved. If the module has no image, none is imported from the overview.

Before removing the overview, the script reopens the saved description and compares text, link URLs, bullet count, and heading text against the prepared result, and image URLs and attributes against the destination's original images. It also checks heading alignment and list spacing. Verification failure leaves the overview topic in place and stops the run.

The Edit and Delete menu items are inside Brightspace's content-app iframe. Delete then opens a separate **Delete Topic** iframe. Before confirming, the script checks the dialog URL against the expected course and topic IDs and explicitly selects **Remove the topic from Content but keep the associated file or activity in the course**. The underlying HTML file is retained.

Copied TinyMCE HTML can contain cached `data-mce-style` attributes. The formatter removes those caches so the updated centering and bullet spacing survive Save and Close.

## 6. Reports, backups, and recovery

Each run creates a course-level CSV under `results/`. Per-module JSON files under `results/modules-<course-id>-<timestamp>/` include:

- The module and overview identifiers.
- Original overview HTML and original module-description HTML, saved before replacement.
- Replacement HTML and the verified saved description.
- Progress status and any error.

HTML backups are not full course exports and do not include binary image/file contents. Keep reports private; the project is inside OneDrive and may sync normally.

On failure, inspect the browser before pressing Enter to close it. The script stops on the first failing module/course; it does not roll back changes. A description may have been saved even if deletion failed. If the report says `description_verified`, inspect whether the overview was actually deleted before retrying.

To resume at Module 7 for a course whose Modules 1–6 are complete:

```powershell
.\.venv\Scripts\python.exe brightspace_runner.py --csv courses.csv --start-module 7 --confirm-each
```

Use a CSV containing only the course(s) that need the same resume range. Completed modules may remain in the range: modules without overview topics are skipped without reopening their descriptions. If an overview still exists, retry that module after resolving the failure; the destination text is replaced, not appended. Course reports record `start_module` and `end_module`, and the terminal prints the effective range before discovery.

## 7. Record interface differences if necessary

The existing `--record` mode remains available for a course workflow:

```powershell
.\.venv\Scripts\python.exe brightspace_runner.py --record --csv courses.csv
```

For recording login/navigation or a missing Delete step separately:

```powershell
.\.venv\Scripts\python.exe -m playwright codegen --target python "https://sunydleqa-sunydle.brightspace.com/d2l/login?logout=1"
```

Log in, then clear the recording so credentials are excluded. Record only the necessary actions on a practice course. Copy the Python code before closing Inspector. Recording performs real actions, including deletion if you click Delete.

Course lookup uses the recorded `Select a course...` button, `Search` searchbox, and links inside `#courseSelectorId`. The selector ID stays fixed; the search value and exact link name come from the CSV.

## Validation

Overview titles may also use `Unit` and a subtitle, such as `UNIT 1 Origins Overview` or `Module 1: Origins Overview`. Module titles require the corresponding module number; Unit numbering is independent (for example Unit 2 in Module 5). Named overview titles must end in `Overview`; the original title is retained for navigation. Multiple matching overview topics still stop for review.

Discovery accepts top-level names such as `Module 1` or `Module 1: ORIGINS`. Within each module, the overview topic can be named `Module 1` or `Module 1 Overview` (and likewise for 2–15), ignoring capitalization and extra whitespace. The actual discovered title is used for browser navigation. If both topic names exist, the runner stops for review rather than choosing one; quizzes and other partial name matches are excluded.

Overview copying preserves rich text and box formatting (borders, background colors, rounded corners, and padding). Styles visible in the source editor are converted to inline styles so the destination does not depend on the original stylesheet. The supplied FAR `.main-container` template falls back to its teal border when the editor omits the page-head CSS. Existing module images remain; overview images and scripts are excluded. Saved template box formatting is verified before removing the overview. Font Awesome icons are converted to matching SVG images from the FAR template shared assets, so they do not depend on destination CSS or fonts. Each asset is checked before copying, and saved icon markup is verified before overview deletion. An unavailable asset stops the course with the overview retained. Previously completed modules are not reformatted automatically.

If discovery finds no matching top-level modules, the runner skips that course and continues to the next CSV row. The console and run CSV log its course name, course homepage link (`course_url`), and skip reason. A partial module structure or other discovery error still stops the run for review.

For ongoing live debugging without repeated logins, run:

```powershell
.\.venv\Scripts\python.exe -i debug_session.py
```

Log in once in the visible browser. This starts an interactive Python session with `page`, `browser`, `context`, `course`, and `base_url` available; no course changes happen automatically. Keep it open while investigating. Call `close_session()` and then `exit()` when finished. The helper does not save credentials or browser authentication state to disk.

Run local tests with:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_runner.py test_module_plan.py test_course_steps.py test_editor_browser.py
```

The browser test uses a local synthetic editor, not Brightspace. On November 3, 2026, Modules 1 and 2 of `Jack Borah - NCE Test 1` were tested end to end in the live SUNY QA site: copy, formatting, persisted-content verification, and overview-topic removal completed successfully. The underlying files were retained. Modules 3–15 have not been changed by these tests; use `--start-module 3` to continue this course, or include completed modules to exercise skipping absent overview topics.

After the text-only requirement was added, Modules 1 and 2's original title images (`Number1 copy.jpg` and `Number2.jpg`) were restored from their pre-copy backups and verified after saving. The overview banner was removed from the descriptions. Updated completion reports retain the verified saved content for reference and guarded repairs. `repair_module_images.py` contains the guarded repair helper; it requires an explicit backup and refuses to replace a description that no longer matches its completed report.


Live debugging on November 10, 2026 completed the four Unit overviews in Modules 1, 5, 9, and 13 of `Jack Borah - NCE Test 2` from `courses.example.csv`. Paragraph-only content copied and verified after saving; overview topics were removed with source files retained. Reading overview topics remained. See `results/debug-1842284-summary.json` for the completed reports.
