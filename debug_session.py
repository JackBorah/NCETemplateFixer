"""Keep a visible, authenticated browser open for incremental workflow debugging.

Run with: python -i debug_session.py
Log in manually, then use the Python prompt to inspect page and rerun helpers.
No course changes happen automatically. Call close_session() when finished.
"""
from playwright.sync_api import sync_playwright

from brightspace_runner import DEFAULT_BASE_URL, read_courses
from pathlib import Path

pw = sync_playwright().start()
browser = pw.chromium.launch(headless=False, slow_mo=350)
context = browser.new_context()
context.set_default_timeout(15_000)
context.set_default_navigation_timeout(60_000)
page = context.new_page()
page.goto(f'{DEFAULT_BASE_URL}/d2l/login?logout=1', wait_until='domcontentloaded')
base_url = DEFAULT_BASE_URL
course = read_courses(Path('courses.example.csv'))[0]
course['_start_module'] = '1'
course['_end_module'] = '1'


def close_session():
    browser.close()
    pw.stop()


print('Visible debugging browser ready. Log in manually; this session makes no automatic edits.')
