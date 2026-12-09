import unittest
from unittest.mock import MagicMock, patch

from course_steps import verify_copy, apply_steps, resolve_icon_sources
from module_plan import ModulePlan


class CopyVerificationTests(unittest.TestCase):
    def test_icon_assets_are_checked_and_responses_disposed(self):
        page = MagicMock()
        page.evaluate.return_value = [{'classes': ['fas', 'fa-crosshairs', 'fa-lg'], 'family': 'solid'}] * 2
        response = page.context.request.get.return_value
        response.ok = True
        response.text.return_value = '<svg xmlns="http://www.w3.org/2000/svg"></svg>'
        icons = resolve_icon_sources(page, '<i></i>', 'https://school.example')
        self.assertTrue(icons['fa-crosshairs'].endswith('/svgs/solid/crosshairs.svg'))
        page.context.request.get.assert_called_once()
        response.dispose.assert_called_once()

    def test_unavailable_icon_stops_before_copying(self):
        for ok, body in [(False, ''), (True, '<html>Sign in</html>')]:
            page = MagicMock()
            page.evaluate.return_value = [{'classes': ['fas', 'fa-tasks'], 'family': 'solid'}]
            response = page.context.request.get.return_value
            response.ok = ok
            response.text.return_value = body
            with self.subTest(ok=ok), self.assertRaisesRegex(ValueError, 'icon asset'):
                resolve_icon_sources(page, '<i></i>', 'https://school.example')
            response.dispose.assert_called_once()

    def setUp(self):
        self.source = dict(text='Module 1 Overview Learning Outcomes Do something',
                           links=['/file'], images=['/banner.png'], bullets=1,
                           headings=['Module 1 Overview', 'Learning Outcomes'])
        self.saved = dict(self.source, centered=True, spaced=True)

    def test_accepts_complete_formatted_copy(self):
        verify_copy(self.source, self.saved)

    def test_image_url_encoding_after_save(self):
        path = '/content/enforced/1842284/Nursing Banners-AR 6.jpg'
        encoded = path.replace(' ', '%20')
        expected = dict(self.source, images=[path], image_details=[{'src': path, 'alt': '', 'style': 'max-width: 100%;'}])
        saved = dict(self.saved, images=[encoded], image_details=[{'src': encoded, 'alt': '', 'style': 'max-width: 100%;'}])
        verify_copy(expected, saved)
        # Older reports remain usable during verified resume; comparison is symmetric.
        verify_copy(dict(saved), dict(expected, centered=True, spaced=True))

    def test_image_normalization_does_not_hide_changed_resources(self):
        original = '/content/Nursing Banners-AR 6.jpg'
        expected = dict(self.source, images=[original])
        for changed in ([], [original, original], ['/content/Nursing%20Banners-AR%207.jpg'],
                        ['/content%2FNursing%20Banners-AR%206.jpg'],
                        ['https://other.example' + original],
                        [original + '?version=2']):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, 'images'):
                verify_copy(expected, dict(self.saved, images=changed))

    def test_content_loss_prevents_delete(self):
        for key, value in [('text', 'truncated'), ('links', []), ('images', []),
                           ('bullets', 0), ('headings', [])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_copy(self.source, dict(self.saved, **{key: value}))

    def test_missing_formatting_prevents_delete(self):
        for key in ('centered', 'spaced'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_copy(self.source, dict(self.saved, **{key: False}))

    def test_destination_image_attributes_are_verified(self):
        expected = dict(self.source, image_details=[{'src': '/original.png', 'alt': 'Original'}])
        with self.assertRaisesRegex(ValueError, 'image attributes changed'):
            verify_copy(expected, dict(self.saved, image_details=[{'src': '/original.png', 'alt': 'Changed'}]))

    def test_persisted_content_mismatch_never_reaches_delete(self):
        page = MagicMock()
        source, destination, reopened = MagicMock(), MagicMock(), MagicMock()
        source.inner_html.return_value = '<h1>Module 1 Overview</h1>'
        source.evaluate.side_effect = [self.source, '<h1>Module 1 Overview</h1>']
        destination.inner_html.return_value = 'Original description'
        destination.evaluate.side_effect = [True, self.saved]
        reopened.evaluate.return_value = dict(self.saved, text='Lost on save')
        reopened.inner_html.return_value = '<p>Lost on save</p>'
        page.evaluate.return_value = 'Formatted HTML'
        plan = ModulePlan(1, 'Module 1: Title', '91', 'Module 1 Overview', '153')
        with patch('course_steps.discover_modules', return_value=[plan]), \
             patch('course_steps.resolve_icon_sources', return_value={}), \
             patch('course_steps.prepare_description', return_value=('Formatted HTML', self.source)), \
             patch('course_steps._edit', side_effect=[source, destination, reopened]), \
             patch('course_steps._cancel'), \
             patch('course_steps._delete_overview') as delete, \
             patch('course_steps.Path.mkdir'), patch('course_steps.Path.write_text'), \
             patch('playwright.sync_api.expect'):
            with self.assertRaisesRegex(RuntimeError, 'will NOT be deleted'):
                apply_steps(page, {'course_id': '42', 'course_name': 'Practice'}, 'https://school.example')
            delete.assert_not_called()


if __name__ == '__main__':
    unittest.main()
