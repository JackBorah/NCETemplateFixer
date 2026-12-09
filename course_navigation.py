"""Name-based course lookup. Adapt these UI locators if your site differs."""
from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from playwright.sync_api import Page


def find_course_search(page, selector):
    """Search may be a sibling of the results list, inside its enclosing menu."""
    deadline = time.monotonic() + 30
    while True:
        scope = selector
        # Walk outward from the results, preferring the nearest shared container.
        for _ in range(30):
            search = scope.get_by_role('searchbox', name='Search', exact=True).and_(
                page.locator(':visible')
            )
            count = search.count()
            if count == 1:
                return search
            if count > 1:
                # Widening further cannot make an ambiguous scope unique.
                break
            parent = scope.locator('xpath=..')
            if parent.count() != 1:
                break
            scope = parent
        # Some Brightspace components place the input in a separate shadow tree.
        # A page-wide fallback is safe only if exactly one Search box is visible.
        visible = page.get_by_role('searchbox', name='Search', exact=True).and_(page.locator(':visible'))
        if visible.count() == 1:
            return visible
        if time.monotonic() >= deadline:
            raise ValueError(
                'Could not identify one visible Search box in the course menu. '
                f'Found {visible.count()} visible Search boxes on the page; no course changes made.'
            )
        page.wait_for_timeout(200)


def open_home(page: Page, base_url: str) -> None:
    """Allow Brightspace to redirect the generic home to an org-unit home."""
    from playwright.sync_api import Error, expect

    home = f"{base_url.rstrip('/')}/d2l/home"
    try:
        page.goto(home, wait_until="commit", timeout=30_000)
    except Error as exc:
        # Only recover the known competing-navigation case. Connection errors,
        # closed tabs, and other failures must still stop the run.
        if "is interrupted by another navigation" not in str(exc):
            raise
    page.wait_for_url(
        re.compile(re.escape(home) + r"(?:/[0-9]+)?/?(?:[?#].*)?$"),
        wait_until="domcontentloaded", timeout=30_000,
    )
    expect(page.get_by_role("button", name="Select a course...", exact=True)).to_be_visible(
        timeout=30_000
    )


def open_course_by_name(page: Page, course: dict[str, str], base_url: str) -> None:
    from playwright.sync_api import expect

    name = course["course_name"]
    open_home(page, base_url)
    # Selectors recorded on the user's SUNY Brightspace site.
    page.get_by_role("button", name="Select a course...", exact=True).click()
    selector = page.locator("#courseSelectorId")
    expect(selector).to_be_visible(timeout=30_000)
    search = find_course_search(page, selector)
    expect(search).to_have_count(1, timeout=30_000)
    search.fill(name)
    search.press("Enter")

    # Never choose the first partial match. Duplicate exact links stop the run.
    # courseSelectorId is the fixed container ID; name comes from the CSV row.
    result = selector.get_by_role("link", name=name, exact=True)
    try:
        expect(result).to_have_count(1, timeout=30_000)
        expect(result).to_be_visible()
        href = result.get_attribute("href") or ""
        target = urlparse(href)
        if target.netloc and target.netloc != urlparse(base_url).netloc:
            raise ValueError("Course result points to a different site.")
        match = re.fullmatch(r"/d2l/home/(\d+)/?", target.path)
        if not match:
            raise ValueError(f"Unexpected course home link: {href}")
        course_id = match.group(1)
        result.click()
        page.wait_for_url(re.compile(re.escape(base_url) + rf"/d2l/home/{course_id}/?(?:[?#].*)?$"))
        # Derived internally for any recorded deep links; never needed in the CSV.
        course["course_id"] = course_id
    except (AssertionError, ValueError) as exc:
        raise ValueError(
            f"Could not uniquely open course {name!r}. Check its exact name, "
            "access, duplicate results, or the locators in course_navigation.py."
        ) from exc
