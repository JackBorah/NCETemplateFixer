import unittest
from module_plan import build_module_plan


def fixture():
    return {"Modules": [
        {"ModuleId": 700 + n * 17, "Title": f"Module {n}: Title", "Modules": [],
         "Topics": [{"TopicId": 9000 + n * 23, "Title": f"Module {n} Overview"}]}
        for n in range(15, 0, -1)
    ]}


class ModulePlanTests(unittest.TestCase):
    def test_unit_subtitle_overview_preserves_real_title(self):
        for name in ['UNIT 1 Origins Overview', 'unit 1: Origins Overview',
                     ' Module\u00a0 1 — Origins Overview ', 'Unit 1 Overview']:
            toc = fixture()
            toc['Modules'][-1]['Topics'][0]['Title'] = name
            with self.subTest(name=name):
                plan = build_module_plan(toc)[0]
                self.assertEqual(plan.overview_title, name)
                self.assertEqual(plan.topic_id, '9023')

    def test_unit_overview_does_not_match_other_numbers_or_assignments(self):
        for name in ['Module 10 Origins Overview', 'Module 11 Overview',
                     'Unit 1 Origins Overview Quiz', 'Unit 1 Origins', 'Unit 1A Overview']:
            toc = fixture()
            toc['Modules'][-1]['Topics'][0]['Title'] = name
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'found 0'):
                build_module_plan(toc)

    def test_unit_numbers_can_differ_from_containing_module(self):
        toc = fixture()
        module = next(m for m in toc['Modules'] if m['Title'] == 'Module 5: Title')
        module['Topics'][0]['Title'] = 'UNIT 2 HOME OVERVIEW'
        module['Topics'].append({'TopicId': 123456, 'Title': 'Epics Overview'})
        self.assertEqual(build_module_plan(toc)[4].overview_title, 'UNIT 2 HOME OVERVIEW')

    def test_unit_and_module_overviews_together_are_ambiguous(self):
        toc = fixture()
        toc['Modules'][-1]['Topics'].append({'TopicId': 12345, 'Title': 'UNIT 1 Origins Overview'})
        with self.assertRaisesRegex(ValueError, 'found 2'):
            build_module_plan(toc)

    def test_plain_module_and_topic_names_for_all_fifteen(self):
        toc = fixture()
        for module in toc['Modules']:
            name = module['Title'].split(':')[0]
            module['Title'] = name
            module['Topics'][0]['Title'] = name
        plans = build_module_plan(toc)
        self.assertEqual([p.overview_title for p in plans], [f'Module {n}' for n in range(1, 16)])
        self.assertEqual(plans[0].topic_id, '9023')

    def test_subtitled_module_with_plain_topic_preserves_actual_name(self):
        toc = fixture()
        toc['Modules'][-1]['Title'] = 'Module 1: ORIGINS'
        toc['Modules'][-1]['Topics'][0]['Title'] = 'MODULE\u00a0 1 '
        plan = build_module_plan(toc)[0]
        self.assertEqual(plan.title, 'Module 1: ORIGINS')
        self.assertEqual(plan.overview_title, 'MODULE\u00a0 1 ')

    def test_both_accepted_topic_names_are_ambiguous(self):
        toc = fixture()
        toc['Modules'][-1]['Topics'].append({'TopicId': 12345, 'Title': 'Module 1'})
        with self.assertRaisesRegex(ValueError, 'found 2'):
            build_module_plan(toc)

    def test_plain_topic_matching_is_exact(self):
        for name in ['Module 10', 'Module 1 Quiz', 'Module 1 Assignment']:
            toc = fixture()
            toc['Modules'][-1]['Topics'][0]['Title'] = name
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'found 0'):
                build_module_plan(toc)

    def test_orders_all_fifteen_without_assuming_consecutive_ids(self):
        plans = build_module_plan(fixture())
        self.assertEqual([p.number for p in plans], list(range(1, 16)))
        self.assertEqual(plans[0].module_id, "717")
        self.assertEqual(plans[-1].topic_id, "9345")

    def test_actual_page_double_space_in_module_fifteen(self):
        toc = fixture()
        toc['Modules'][0]['Title'] = 'Module  15: Title'
        plans = build_module_plan(toc)
        self.assertEqual(len(plans), 15)
        self.assertEqual(plans[-1].title, 'Module  15: Title')

    def test_whitespace_and_case_variants_preserve_actual_titles(self):
        toc = fixture()
        module = toc['Modules'][0]
        module['Title'] = '  MODULE\u00a0 15 : Course-specific title  '
        module['Topics'][0]['Title'] = 'Module  15\u00a0Overview '
        plan = build_module_plan(toc)[-1]
        self.assertEqual(plan.title, module['Title'])
        self.assertEqual(plan.overview_title, module['Topics'][0]['Title'])

    def test_normalized_duplicate_overviews_are_still_rejected(self):
        toc = fixture()
        toc['Modules'][0]['Topics'].append({'TopicId': 99999, 'Title': 'Module  15 Overview'})
        with self.assertRaisesRegex(ValueError, 'expected one'):
            build_module_plan(toc)

    def test_normalized_duplicate_modules_are_still_rejected(self):
        toc = fixture()
        toc['Modules'].append(dict(toc['Modules'][0], Title='Module  15 : Another title'))
        with self.assertRaisesRegex(ValueError, 'Duplicate top-level'):
            build_module_plan(toc)

    def test_nonmodule_titles_do_not_match_number_prefixes(self):
        toc = fixture()
        toc['Modules'][0]['Title'] = 'Module 150: Title'
        with self.assertRaisesRegex(ValueError, r'Missing top-level modules \[15\]'):
            build_module_plan(toc)

    def test_finds_overview_in_submodule(self):
        toc = fixture()
        module = toc["Modules"][0]
        module["Modules"] = [{"Topics": module.pop("Topics"), "Modules": []}]
        self.assertEqual(build_module_plan(toc)[-1].overview_title, "Module 15 Overview")

    def test_resume_ignores_already_removed_earlier_overviews(self):
        toc = fixture()
        toc['Modules'][-1]['Topics'] = []
        plans = build_module_plan(toc, 2, 15)
        self.assertEqual([p.number for p in plans], list(range(2, 16)))

    def test_verified_completed_module_is_skipped_within_selected_range(self):
        toc = fixture()
        toc['Modules'][-1]['Topics'] = []
        plans = build_module_plan(toc, 1, 2, completed_ids={'717'})
        self.assertEqual([p.number for p in plans], [2])

    def test_completion_for_other_module_does_not_hide_missing_overview(self):
        toc = fixture()
        toc['Modules'][-1]['Topics'] = []
        with self.assertRaisesRegex(ValueError, 'expected one'):
            build_module_plan(toc, 1, 2, completed_ids={'734'})

    def test_invalid_range_is_rejected(self):
        with self.assertRaises(ValueError):
            build_module_plan(fixture(), 15, 1)

    def test_missing_module_stops_before_editing(self):
        toc = fixture()
        toc["Modules"].pop()
        with self.assertRaisesRegex(ValueError, "Missing top-level"):
            build_module_plan(toc)

    def test_duplicate_module_is_rejected(self):
        toc = fixture()
        toc["Modules"].append(toc["Modules"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate top-level"):
            build_module_plan(toc)

    def test_missing_or_ambiguous_overview_is_rejected(self):
        for topics in ([], [{"TopicId": 1, "Title": "Module 15 Overview"}] * 2):
            toc = fixture()
            toc["Modules"][0]["Topics"] = topics
            with self.assertRaisesRegex(ValueError, "expected one"):
                build_module_plan(toc)


if __name__ == "__main__":
    unittest.main()
