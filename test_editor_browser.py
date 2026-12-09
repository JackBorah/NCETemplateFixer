"""Local browser test: no Brightspace connection or course changes."""
import unittest

from playwright.sync_api import sync_playwright
from course_steps import FORMAT_OVERVIEW, SNAPSHOT, verify_copy, prepare_description, CAPTURE_FORMATTED_HTML
from course_navigation import open_course_by_name, open_home


class EditorBrowserTests(unittest.TestCase):
    def test_classic_snapshot_accepts_blob_icons_and_block_whitespace(self):
        import base64
        from classic_steps import SNAPSHOT as classic_snapshot
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            try:
                page = browser.new_page()
                page.set_content('<div id="icon" style="width:20px;height:20px;background:#006456">X</div><div id="a"></div><div id="b"></div>')
                data = 'data:image/png;base64,' + base64.b64encode(page.locator('#icon').screenshot()).decode('ascii')
                html = '<p>First paragraph.</p>\n<p>Second paragraph.</p><img class="overview-template-icon" src="' + data + '">'
                page.locator('#a').evaluate('(el,html)=>el.innerHTML=html', html)
                page.locator('#b').evaluate('(el,html)=>el.innerHTML=html.replaceAll("\\n", "")', html)
                page.locator('#b img').evaluate('async el=>{el.src=URL.createObjectURL(await (await fetch(el.src)).blob())}')
                expected = page.locator('#a').evaluate(classic_snapshot, 'Overview')
                saved = page.locator('#b').evaluate(classic_snapshot, 'Overview')
                verify_copy(expected, saved)
                page.locator('#b p').first.evaluate('el=>el.textContent="Changed paragraph."')
                with self.assertRaisesRegex(ValueError, 'text'):
                    verify_copy(expected, page.locator('#b').evaluate(classic_snapshot, 'Overview'))
            finally:
                browser.close()

    def test_paragraph_only_overview_can_be_copied_and_verified(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            try:
                page = browser.new_page()
                page.set_content('<div id="destination" contenteditable="true"></div>')
                html = '<p>Origins shape our identity.</p><p>Read <em>Genesis</em> and discuss.</p>'
                formatted = page.evaluate(FORMAT_OVERVIEW, {'html': html, 'title': 'UNIT 1 Origins Overview'})
                merged, expected = prepare_description(page, '<p><img src="/title.jpg"></p>', formatted, 'UNIT 1 Origins Overview')
                destination = page.locator('#destination')
                destination.evaluate('(el, html) => el.innerHTML = html', merged)
                verify_copy(expected, destination.evaluate(SNAPSHOT, 'UNIT 1 Origins Overview'))
                self.assertEqual(expected['headings'], [])
                self.assertEqual(destination.locator('em').inner_text(), 'Genesis')
                self.assertEqual(expected['images'], ['/title.jpg'])
            finally:
                browser.close()

    def test_font_icons_copy_as_images_without_fontawesome_css(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            try:
                page = browser.new_page()
                page.set_content('<div id="destination" contenteditable="true"></div>')
                names = ['crosshairs', 'book-open', 'tasks']
                sources = {'fa-' + name: '/icons/' + name + '.svg' for name in names}
                html = ''.join('<h4><span><i class="fas fa-' + name + ' fa-lg"></i></span></h4>' for name in names)
                html += '<h4>Learning Outcomes</h4><img src="/unwanted-banner.jpg"><ul><li>Learn</li></ul>'
                formatted = page.evaluate(FORMAT_OVERVIEW, {'html': html, 'title': 'Module 1 Overview', 'iconSources': sources})
                merged, expected = prepare_description(page, '<p><img src="/original.jpg"></p>', formatted, 'Module 1 Overview')
                destination = page.locator('#destination')
                destination.click()
                destination.evaluate('(el, html) => el.ownerDocument.execCommand("insertHTML", false, html)', merged)
                self.assertEqual(destination.locator('img.overview-template-icon').count(), 3)
                self.assertNotIn('unwanted-banner', merged)
                self.assertEqual(expected['images'], ['/original.jpg'] + list(sources.values()))
                verify_copy(expected, destination.evaluate(SNAPSHOT, 'Module 1 Overview'))
                again, _ = prepare_description(page, merged, formatted, 'Module 1 Overview')
                self.assertEqual(again, merged)
                destination.locator('img.overview-template-icon').first.evaluate('el => el.remove()')
                with self.assertRaisesRegex(ValueError, 'icons'):
                    verify_copy(expected, destination.evaluate(SNAPSHOT, 'Module 1 Overview'))
            finally:
                browser.close()

    def test_template_border_survives_copy_without_stylesheets(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            try:
                page = browser.new_page()
                page.set_content('<style>.main-container {border: 2px solid #3d8682; padding: 12px; background-color: #f8f9fa}</style>'
                                 '<section id="source"><div class="main-container rounded"><h4>Learning Outcomes</h4><ul><li>Learn</li></ul></div></section>')
                html = page.locator('#source').evaluate(CAPTURE_FORMATTED_HTML)
                formatted = page.evaluate(FORMAT_OVERVIEW, {'html': html, 'title': 'Module 1 Overview'})
                page.set_content('<div id="destination"></div>')
                merged, expected = prepare_description(page, '<p><img src="/original.jpg"></p>', formatted, 'Module 1 Overview')
                destination = page.locator('#destination')
                destination.evaluate('(el, html) => el.innerHTML = html', merged)
                verify_copy(expected, destination.evaluate(SNAPSHOT, 'Module 1 Overview'))
                box = destination.locator('.main-container')
                self.assertEqual(box.evaluate('el => getComputedStyle(el).borderTopWidth'), '2px')
                self.assertEqual(box.evaluate('el => getComputedStyle(el).paddingLeft'), '12px')
                box.evaluate('el => el.style.border = "none"')
                with self.assertRaisesRegex(ValueError, 'border'):
                    verify_copy(expected, destination.evaluate(SNAPSHOT, 'Module 1 Overview'))
                # Head CSS from a full HTML document is inlined as well.
                full = '<html><head><style>.main-container{border:3px solid #3d8682}</style></head><body><div class="main-container bg-light rounded"><h4>Learning Outcomes</h4></div></body></html>'
                result = page.evaluate(FORMAT_OVERVIEW, {'html': full, 'title': 'Module 1 Overview'})
                destination.evaluate('(el, html) => el.innerHTML = html', result)
                self.assertEqual(destination.locator('.main-container').evaluate('el => getComputedStyle(el).borderTopWidth'), '3px')
                self.assertEqual(destination.locator('.main-container').evaluate('el => el.style.borderRadius'), '0.25rem')
                self.assertNotIn('<style', result)
            finally:
                browser.close()

    def test_home_client_redirect(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            try:
                page = browser.new_page()
                page.route('https://school.example/**', lambda route: route.fulfill(
                    content_type='text/html', body=(
                        '<script>location.replace("/d2l/home/7444")</script>'
                        if route.request.url.endswith('/d2l/home') else
                        '<button>Select a course...</button>'
                    )))
                open_home(page, 'https://school.example')
                self.assertEqual(page.url, 'https://school.example/d2l/home/7444')
            finally:
                browser.close()

    def test_course_search_ignores_other_searchbox(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            try:
                page = browser.new_page()
                changes = []
                page.expose_function('recordSearch', lambda field, value: changes.append((field, value)))
                html = '''<input type="search" aria-label="Search" oninput="recordSearch('site', this.value)">
                    <button onclick="document.getElementById('courseMenu').hidden=false">Select a course...</button>
                    <div id="courseMenu" hidden>
                    <input type="search" aria-label="Search" oninput="recordSearch('course', this.value)">
                    <div id="courseSelectorId"><a href="/d2l/home/42">Practice Course</a></div></div>'''
                page.route('https://school.example/**', lambda route: route.fulfill(
                    content_type='text/html', body=html if route.request.url.endswith('/d2l/home') else '<h1>Practice Course</h1>'))
                course = {'course_name': 'Practice Course'}
                open_course_by_name(page, course, 'https://school.example')
                self.assertEqual(changes, [('course', 'Practice Course')])
                self.assertEqual(course['course_id'], '42')
                self.assertEqual(page.url, 'https://school.example/d2l/home/42')
            finally:
                browser.close()

    def test_formatting_preserves_rich_content_and_nested_bullets(self):
        html = '<h1>Module 1 Overview</h1><h2 style="text-align:left" data-mce-style="text-align:left">Learning Outcomes</h2><ul><li style="margin-bottom:0" data-mce-style="margin-bottom:0">First<ul><li>Nested</li></ul></li><li>Second</li></ul><p><a href="/file">Read</a><img src="/banner.png"></p>'
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            try:
                page = browser.new_page()
                page.set_content('<div id="source"></div><div id="destination" contenteditable="true"></div>')
                source = page.locator('#source')
                source.evaluate('(el, html) => el.innerHTML = html', html)
                formatted = page.evaluate(FORMAT_OVERVIEW, dict(html=html, title='Module 1 Overview'))
                self.assertNotIn('data-mce-style', formatted)
                self.assertNotIn('<img', formatted)
                original = '<p style="text-align:center"><img src="/original-title.png" alt="Original" style="max-width:100%"></p><p>Old description</p>'
                merged, expected = prepare_description(page, original, formatted, 'Module 1 Overview')
                self.assertEqual(expected['images'], ['/original-title.png'])
                self.assertNotIn('/banner.png', merged)
                self.assertNotIn('Old description', merged)
                destination = page.locator('#destination')
                destination.fill('Old description')
                destination.press('ControlOrMeta+a')
                self.assertTrue(destination.evaluate("(el, html) => el.ownerDocument.execCommand('insertHTML', false, html)", merged))
                verify_copy(expected, destination.evaluate(SNAPSHOT, 'Module 1 Overview'))
                # Repeat formatting: no duplicate text or extra blank bullet nodes.
                again = page.evaluate(FORMAT_OVERVIEW, dict(html=formatted, title='Module 1 Overview'))
                self.assertEqual(formatted, again)
                rerun, expected_again = prepare_description(page, merged, formatted, 'Module 1 Overview')
                self.assertEqual(rerun, merged)
                self.assertEqual(expected_again['images'], ['/original-title.png'])
                blank_merge, blank_expected = prepare_description(page, '', formatted, 'Module 1 Overview')
                self.assertEqual(blank_expected['images'], [])
                self.assertNotIn('/banner.png', blank_merge)
            finally:
                browser.close()


if __name__ == '__main__':
    unittest.main()
