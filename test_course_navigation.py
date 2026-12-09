import unittest
from unittest.mock import Mock, patch

from playwright.sync_api import Error
from course_navigation import open_home


class HomeNavigationTests(unittest.TestCase):
    def test_interrupted_home_waits_for_redirect_and_course_menu(self):
        page = Mock()
        page.goto.side_effect = Error(
            'Page.goto: Navigation is interrupted by another navigation to '
            '"https://school.example/d2l/home/7444"'
        )
        with patch('playwright.sync_api.expect') as expect:
            open_home(page, 'https://school.example')
            expect.return_value.to_be_visible.assert_called_once_with(timeout=30_000)
        pattern = page.wait_for_url.call_args.args[0]
        for url in ('https://school.example/d2l/home',
                    'https://school.example/d2l/home/7444'):
            self.assertIsNotNone(pattern.fullmatch(url))
        for url in ('https://other.example/d2l/home/7444',
                    'https://school.example/d2l/login',
                    'https://school.example/d2l/home/7444/unexpected'):
            self.assertIsNone(pattern.fullmatch(url))

    def test_unrelated_navigation_failure_is_not_swallowed(self):
        page = Mock()
        page.goto.side_effect = Error('net::ERR_CONNECTION_REFUSED')
        with self.assertRaisesRegex(Error, 'ERR_CONNECTION_REFUSED'):
            open_home(page, 'https://school.example')
        page.wait_for_url.assert_not_called()

    def test_unready_redirect_stops_before_course_selection(self):
        page = Mock()
        page.wait_for_url.side_effect = Error('Timeout waiting for home')
        with self.assertRaisesRegex(Error, 'Timeout'):
            open_home(page, 'https://school.example')
        page.get_by_role.assert_not_called()
