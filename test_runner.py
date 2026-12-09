import io
import unittest
from pathlib import Path
from unittest.mock import patch

from brightspace_runner import confirm_course, normalize_base_url, read_courses


class InputTests(unittest.TestCase):
    def test_confirmation_accepts_mixed_case_and_whitespace(self):
        for answer in ('YES', 'Yes', 'yes', ' y ', '  Yes  '):
            with self.subTest(answer=answer), patch('builtins.input', return_value=answer):
                self.assertTrue(confirm_course('Practice'))

    def test_confirmation_reprompts_on_typo_instead_of_skipping(self):
        with patch('builtins.input', side_effect=['', 'yse', 'Yes']) as prompt, patch('builtins.print'):
            self.assertTrue(confirm_course('Practice'))
            self.assertEqual(prompt.call_count, 3)

    def test_explicit_no_skips(self):
        with patch('builtins.input', return_value='No'):
            self.assertFalse(confirm_course('Practice'))

    def parse_csv(self, contents):
        with patch.object(Path, "open", return_value=io.StringIO(contents)):
            return read_courses(Path("courses.csv"))

    def test_name_only_csv_with_quoted_comma(self):
        rows = self.parse_csv('course_name\n"Biology, A"\n')
        self.assertEqual(rows, [{"course_name": "Biology, A"}])

    def test_rejects_bad_csv_before_course_actions(self):
        invalid = ["name\nA\n", "course_name\n", "course_name\nA\nA\n",
                   'course_name\n" "\n', "course_name,extra\nA\n",
                   "course_name\nA,extra\n", "course_name,course_name\nA,B\n",
                   "course_name\nA\na\n"]
        for contents in invalid:
            with self.subTest(contents=contents), self.assertRaises(ValueError):
                self.parse_csv(contents)

    def test_origin_validation(self):
        self.assertEqual(normalize_base_url("https://school.example/"), "https://school.example")
        for url in ["http://school.example", "https://school.example/d2l/home/1",
                    "https://user:secret@school.example", "https://school.example?q=1"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                normalize_base_url(url)


if __name__ == "__main__":
    unittest.main()
