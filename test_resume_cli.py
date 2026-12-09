import unittest
import csv
import io
from unittest.mock import MagicMock, mock_open, patch

import brightspace_runner
import course_steps
from module_plan import MissingOverviewError, NoModulesFound, build_module_plan


class ResumeTests(unittest.TestCase):
    def test_empty_course_is_skippable_before_editing(self):
        with self.assertRaises(NoModulesFound):
            build_module_plan({'Modules': []})
        with patch('course_steps.discover_modules', side_effect=NoModulesFound('No modules')), \
             patch('course_steps._edit') as edit:
            with self.assertRaises(NoModulesFound):
                course_steps.apply_steps(MagicMock(), {'course_name': 'Empty', 'course_id': '41'}, 'https://school.example')
            edit.assert_not_called()

    def test_empty_course_logged_with_link_and_next_course_runs(self):
        session = MagicMock()
        courses = [{'course_name': 'Empty', 'course_id': '41'},
                   {'course_name': 'Practice', 'course_id': '42'}]
        output = mock_open()
        with patch('sys.argv', ['brightspace_runner.py', '--csv', 'courses.csv']), \
             patch('builtins.input', side_effect=['', 'RUN', '']), \
             patch('playwright.sync_api.sync_playwright', return_value=session), \
             patch('brightspace_runner.read_courses', return_value=courses), \
             patch('brightspace_runner.open_course_by_name'), \
             patch('brightspace_runner.course_steps.apply_steps', side_effect=[NoModulesFound('No modules'), None]) as apply, \
             patch('pathlib.Path.mkdir'), patch('pathlib.Path.open', output), patch('builtins.print') as printed:
            self.assertEqual(brightspace_runner.main(), 0)
        self.assertEqual(apply.call_count, 2)
        rows = list(csv.DictReader(io.StringIO(''.join(call.args[0] for call in output().write.call_args_list))))
        self.assertEqual([row['status'] for row in rows], ['skipped', 'passed'])
        self.assertEqual(rows[0]['course_name'], 'Empty')
        self.assertEqual(rows[0]['course_url'], brightspace_runner.DEFAULT_BASE_URL + '/d2l/home/41')
        self.assertIn(rows[0]['course_url'], str(printed.call_args_list))

    def test_missing_overview_skips_without_editing_and_logs_link(self):
        from test_module_plan import fixture
        toc = fixture()
        toc['Modules'][-1]['Topics'] = []
        log = []
        with patch('module_plan.read_toc', return_value=toc), patch('course_steps._edit') as edit:
            plans = course_steps._discover_resumable(MagicMock(), {'course_id': '42', 'course_name': 'Practice'},
                                                     'https://school.example', 1, 2, skip_log=log)
        self.assertEqual([p.number for p in plans], [2])
        edit.assert_not_called()
        self.assertEqual(log[0]['status'], 'skipped')
        self.assertEqual(log[0]['module_url'], 'https://school.example/d2l/le/lessons/42/units/717')

    def test_all_overviews_missing_writes_skip_reports_without_edits(self):
        import json
        from test_module_plan import fixture
        toc = fixture()
        for module in toc['Modules']:
            module['Topics'] = []
        with patch('module_plan.read_toc', return_value=toc), patch('course_steps._edit') as edit, \
             patch('course_steps.Path.mkdir'), patch('course_steps.Path.write_text') as write:
            course_steps.apply_steps(MagicMock(), {'course_id': '42', 'course_name': 'Practice'}, 'https://school.example')
        edit.assert_not_called()
        records = [json.loads(call.args[0]) for call in write.call_args_list]
        self.assertEqual(len(records), 15)
        self.assertTrue(all(record['status'] == 'skipped' for record in records))

    def test_cli_passes_explicit_module_range_to_workflow(self):
        browser = MagicMock()
        playwright = MagicMock()
        playwright.chromium.launch.return_value = browser
        session = MagicMock()
        session.__enter__.return_value = playwright
        course = {'course_name': 'Practice', 'course_id': '42'}
        argv = ['brightspace_runner.py', '--csv', 'courses.example.csv', '--start-module', '2', '--confirm-each']
        with patch('sys.argv', argv), patch('builtins.input', side_effect=['', 'RUN', 'yes', '']), \
             patch('playwright.sync_api.sync_playwright', return_value=session), \
             patch('brightspace_runner.read_courses', return_value=[course]), \
             patch('brightspace_runner.open_course_by_name'), \
             patch('brightspace_runner.course_steps.apply_steps') as apply, \
             patch('pathlib.Path.mkdir'), patch('pathlib.Path.open', mock_open()), patch('builtins.print'):
            self.assertEqual(brightspace_runner.main(), 0)
            apply.assert_called_once_with(browser.new_context.return_value.new_page.return_value,
                                          course, brightspace_runner.DEFAULT_BASE_URL,
                                          start_module=2, end_module=15)

    def test_explicit_range_overrides_old_debug_values_before_any_edit(self):
        page = MagicMock()
        course = {'course_name': 'Practice', 'course_id': '42', '_start_module': '1', '_end_module': '1'}
        with patch('course_steps.discover_modules', side_effect=ValueError('stop after discovery')) as discover, \
             patch('course_steps._edit') as edit:
            with self.assertRaisesRegex(course_steps.PreflightError, 'Selected modules 2-15'):
                course_steps.apply_steps(page, course, 'https://school.example', start_module=2, end_module=15)
            discover.assert_called_once_with(page, 'https://school.example', '42', start=2, end=15)
            edit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
