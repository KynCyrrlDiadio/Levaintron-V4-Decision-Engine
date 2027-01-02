#!/usr/bin/env python3
"""Submit retry + overlay clearing in the MLP runner — fake scraper, no browser.

    python -m unittest tests.test_submit_retry
"""
import sys
import unittest
from unittest import mock

sys.path.insert(0, '.')
import tests.run_pipeline_autonomous as runner  # noqa: E402


class FakeEl:
    def __init__(self, shown=True, text=''):
        self.shown, self.text = shown, text

    def is_displayed(self):
        return self.shown


class FakeDriver:
    """`dialogs` = how many Escape presses it takes to close the open dialog (0 = none open)."""
    def __init__(self, dialogs=0, text='Something went wrong'):
        self.dialogs, self.text, self.escapes = dialogs, text, 0

    def find_elements(self, by, selector):
        if selector == 'div.loading':
            return []
        if self.dialogs > 0:
            return [FakeEl(text=self.text)]
        return []


class FakeScraper:
    """counters = pending-counter value shown after each submit attempt."""
    def __init__(self, counters, popup=(True, True, True), confirm_ok=True, dialogs=0, orders=(1, 2)):
        self.driver = FakeDriver(dialogs)
        self.counters = list(counters)
        self.popup = list(popup)
        self.confirm_ok = confirm_ok
        self.orders = list(orders)
        self.clicks = self.confirms = self.reads = 0

    def get_current_week_number(self):
        return 53, True

    def search_product(self, pid):
        return True

    def click_green_submit_button(self):
        self.clicks += 1
        shown = self.popup[self.clicks - 1]
        return {'success': True, 'popup_appeared': shown, 'orders': self.orders if shown else [],
                'message': 'No pending changes' if not shown else ''}

    def confirm_popup_submit(self):
        self.confirms += 1
        return {'success': self.confirm_ok, 'message': 'clicked', 'error': None if self.confirm_ok else 'no button'}

    def read_submit_counter(self):
        # one value per submit attempt, however often it is polled
        i = self.clicks - 1
        self.reads += 1
        return {'found': True, 'count': self.counters[i] if 0 <= i < len(self.counters) else None, 'colour': 'green'}


def escape_closes(scraper):
    """ActionChains(...).send_keys(ESC).perform() closes one dialog layer on the fake driver."""
    chain = mock.MagicMock()

    def perform():
        scraper.driver.escapes += 1
        scraper.driver.dialogs = max(0, scraper.driver.dialogs - 1)
    chain.send_keys.return_value.perform.side_effect = perform
    return mock.patch('selenium.webdriver.common.action_chains.ActionChains', return_value=chain)


class SubmitRetryTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(runner.time, 'sleep', lambda s: None)
        p.start(); self.addCleanup(p.stop)

    def test_first_attempt_goes_through(self):
        s = FakeScraper(counters=[None])
        with escape_closes(s):
            out = runner._submit_and_confirm(s, {53})
        self.assertEqual(out, {'ok': True, 'error': None})
        self.assertEqual((s.clicks, s.confirms), (1, 1))

    def test_dropped_click_is_retried_until_counter_clears(self):
        s = FakeScraper(counters=[2, None], dialogs=1)          # 2 still pending after attempt 1
        with escape_closes(s):
            out = runner._submit_and_confirm(s, {53})
        self.assertTrue(out['ok'])
        self.assertEqual((s.clicks, s.confirms), (2, 2))
        self.assertEqual(s.driver.dialogs, 0)                     # the stuck dialog was closed

    def test_second_click_finds_nothing_pending_means_first_went_through(self):
        s = FakeScraper(counters=[2, None], popup=(True, False))
        with escape_closes(s):
            out = runner._submit_and_confirm(s, {53})
        self.assertTrue(out['ok'])
        self.assertEqual((s.clicks, s.confirms), (2, 1))

    def test_counter_is_polled_before_a_submit_is_called_dropped(self):
        s = FakeScraper(counters=[2, None])
        with escape_closes(s):
            runner._submit_and_confirm(s, {53})
        self.assertGreaterEqual(s.reads, runner.SUBMIT_COUNTER_WAIT_S)   # attempt 1 waited the full window

    def test_zero_changed_orders_and_nothing_pending_is_not_a_failure(self):
        s = FakeScraper(counters=[None], orders=(), dialogs=1)     # popup opens but lists nothing
        with escape_closes(s):
            out = runner._submit_and_confirm(s, {53})
        self.assertTrue(out['ok'])
        self.assertTrue(out.get('nothing_to_submit'))
        self.assertEqual((s.clicks, s.confirms), (1, 0))           # no confirm, no retry
        self.assertEqual(s.driver.dialogs, 0)                       # the empty popup was closed

    def test_zero_parsed_orders_but_changes_pending_still_confirms(self):
        s = FakeScraper(counters=[3, None], orders=())              # popup rows not parsed, counter says 3
        s.counters = [3, 3]                                         # still pending during attempt 1's first read
        with escape_closes(s):
            runner._submit_and_confirm(s, {53})
        self.assertGreaterEqual(s.confirms, 1)

    def test_gives_up_after_three_attempts(self):
        s = FakeScraper(counters=[2, 2, 2])
        with escape_closes(s):
            out = runner._submit_and_confirm(s, {53})
        self.assertFalse(out['ok'])
        self.assertIn('still pending', out['error'])
        self.assertEqual(s.clicks, runner.SUBMIT_MAX_ATTEMPTS)

    def test_no_popup_on_first_attempt_is_reported_not_retried(self):
        s = FakeScraper(counters=[], popup=(False,))
        with escape_closes(s):
            out = runner._submit_and_confirm(s, {53})
        self.assertFalse(out['ok'])
        self.assertEqual((s.clicks, s.confirms), (1, 0))

    def test_grid_is_left_uncovered_after_a_successful_submit(self):
        s = FakeScraper(counters=[None], dialogs=2)               # success dialog + one more layer
        with escape_closes(s):
            runner._submit_and_confirm(s, {53})
        self.assertEqual(s.driver.dialogs, 0)
        self.assertGreaterEqual(s.driver.escapes, 2)


class ClearOverlayTests(unittest.TestCase):
    def test_returns_true_immediately_when_nothing_covers_the_grid(self):
        s = FakeScraper(counters=[])
        with escape_closes(s), mock.patch.object(runner.time, 'sleep', lambda x: None):
            self.assertTrue(runner._clear_overlays(s, timeout=1))
        self.assertEqual(s.driver.escapes, 0)

    def test_closes_a_leftover_dialog_and_logs_its_text(self):
        s = FakeScraper(counters=[], dialogs=1)
        with escape_closes(s), mock.patch.object(runner.time, 'sleep', lambda x: None), \
                self.assertLogs(runner.logger, level='WARNING') as logs:
            self.assertTrue(runner._clear_overlays(s, timeout=2, label='pre-repair'))
        self.assertTrue(any('Something went wrong' in line for line in logs.output))

    def test_reports_failure_when_the_dialog_will_not_close(self):
        s = FakeScraper(counters=[], dialogs=10**6)
        clock = iter(range(0, 10**6))
        with escape_closes(s), mock.patch.object(runner.time, 'sleep', lambda x: None), \
                mock.patch.object(runner.time, 'time', lambda: next(clock)):
            self.assertFalse(runner._clear_overlays(s, timeout=5))


if __name__ == '__main__':
    unittest.main(verbosity=2)
