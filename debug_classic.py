"""Visible debugging session restricted to the user's classic test course."""
from playwright.sync_api import sync_playwright

BASE_URL = 'https://mylearning.suny.edu'
COURSE_ID = '2889135'
COURSE_URL = f'{BASE_URL}/d2l/home/{COURSE_ID}'
pw = sync_playwright().start()
browser = pw.chromium.launch(headless=False, slow_mo=250)
context = browser.new_context()
context.set_default_timeout(30_000)
page = context.new_page()
page.goto(COURSE_URL, wait_until='domcontentloaded')
print('Log in manually. No edits run automatically. Authorized course: ' + COURSE_URL)
