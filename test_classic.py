import unittest
from unittest.mock import MagicMock, patch

from classic_steps import assert_authorized_url, validate_delete_action
import classic_steps
from module_plan import ModulePlan


class ClassicScopeTests(unittest.TestCase):
    def test_empty_source_stops_before_destination_or_delete(self):
        page = MagicMock(url='https://mylearning.suny.edu/d2l/home/2889135')
        plan = ModulePlan(1, 'Module 1: Title', '11', 'Module 1 Overview', '22')
        with patch('classic_steps.read_toc'), patch('classic_steps.build_module_plan', return_value=[plan]), \
             patch('classic_steps.read_overview', return_value=('', '', '')), \
             patch('classic_steps.open_description') as edit, patch('classic_steps.delete_overview') as delete, \
             patch('classic_steps.Path.mkdir'), patch('classic_steps.Path.write_text'):
            with self.assertRaisesRegex(RuntimeError, 'empty or has not loaded'):
                classic_steps.apply_steps(page, start_module=1, end_module=1)
            edit.assert_not_called()
            delete.assert_not_called()

    def test_failed_persisted_copy_never_deletes_overview(self):
        page = MagicMock(url='https://mylearning.suny.edu/d2l/home/2889135')
        editor, reopened = MagicMock(), MagicMock()
        editor.inner_html.return_value = '<p>Original</p>'
        reopened.inner_html.return_value = '<p>Changed</p>'
        snapshot = {'text': 'Original', 'links': [], 'images': [], 'bullets': 0,
                    'headings': [], 'heading_colors': [], 'centered': True, 'spaced': True}
        editor.evaluate.return_value = snapshot
        reopened.evaluate.return_value = dict(snapshot, text='Changed')
        page.evaluate.return_value = snapshot
        plan = ModulePlan(1, 'Module 1: Title', '11', 'Module 1 Overview', '22')
        with patch('classic_steps.read_toc'), patch('classic_steps.build_module_plan', return_value=[plan]), \
             patch('classic_steps.read_overview', return_value=('raw','styled','formatted')), \
             patch('classic_steps.open_description', side_effect=[editor,reopened]), \
             patch('classic_steps.upload_icons', return_value='formatted'), \
             patch('classic_steps.common.prepare_description', return_value=('replacement',snapshot)), \
             patch('classic_steps.source_code_replace'), patch('classic_steps.expect'), \
             patch('classic_steps.Path.mkdir'), patch('classic_steps.Path.write_text'), \
             patch('classic_steps.delete_overview') as delete:
            with self.assertRaisesRegex(RuntimeError, 'text'):
                classic_steps.apply_steps(page, start_module=1, end_module=1)
            delete.assert_not_called()

    def test_delete_requires_exact_course_topic_and_topic_type(self):
        correct = 'https://mylearning.suny.edu/d2l/le/content/2889135/delete/CreateDialog?objectId=67261739&deletableObjectType=0'
        validate_delete_action(correct, '67261739')
        for url in [correct.replace('2889135', '1842284'), correct.replace('67261739', '67261701'),
                    correct.replace('ObjectType=0', 'ObjectType=1'),
                    correct.replace('mylearning.suny.edu', 'other.example')]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_delete_action(url, '67261739')

    def test_authorized_home_and_content(self):
        for path in ['/d2l/home/2889135', '/d2l/le/content/2889135/Home',
                     '/d2l/le/content/2889135/viewContent/123/View']:
            assert_authorized_url('https://mylearning.suny.edu' + path)

    def test_other_courses_and_origins_are_rejected(self):
        for url in ['https://mylearning.suny.edu/d2l/home/28891350',
                    'https://mylearning.suny.edu/d2l/le/content/1842284/Home',
                    'https://sunydleqa-sunydle.brightspace.com/d2l/home/2889135',
                    'https://mylearning.suny.edu.other.example/d2l/home/2889135',
                    'https://mylearning.suny.edu/d2l/login',
                    'http://mylearning.suny.edu/d2l/home/2889135']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                assert_authorized_url(url)
