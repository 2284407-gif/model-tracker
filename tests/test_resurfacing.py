import json
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from tracker import config, notify, resurfacing as hot
from tracker.sources import x_clips, yt_fallback


NOW = int(datetime(2026, 12, 27, tzinfo=timezone.utc).timestamp())
VID = "example-123"
ITEM = {"title": "AI interview", "channel": "Pod", "published": "2026-07-25"}


class ResurfacingTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(config, "INTERVIEW_ARCHIVE", {}))
        self.send = self.enterContext(patch.object(notify, "send", return_value=["telegram"]))
        self.time = self.enterContext(patch.object(hot.time, "time", return_value=NOW))
        self.watch = self.enterContext(patch.object(yt_fallback, "watch_info"))
        self.state = {}

    def sample(self, hours, views, **kwargs):
        self.time.return_value = NOW + int(hours * hot.HOUR)
        hot.youtube(self.state, {VID: dict(ITEM, views=views)}, **kwargs)
        self.state = json.loads(json.dumps(self.state))  # next Actions run

    def test_real_gain_link_only_and_cooldown(self):
        self.sample(0, 25000)
        self.sample(2, 34999)
        self.send.assert_not_called()
        self.sample(3, 35000)
        alert, png = self.send.call_args.args
        self.assertIsNone(png)
        self.assertTrue(alert["private"])
        caption = notify._caption(alert)
        for token in [VID, "2026-07-25", "10,000", "非新采访"]:
            self.assertIn(token, caption)
        self.sample(5, 90000)
        self.send.assert_called_once()
        self.sample(8 * 24, 95000)
        self.sample(8 * 24 + 1, 151000)
        self.assertEqual(self.send.call_count, 2)

    def test_missing_counter_reset_and_stale_readings(self):
        self.sample(0, 1000000)
        self.sample(1, 1015000)  # less than 20% and below the large-spike override
        self.sample(2, None)
        self.sample(3, 0)
        self.sample(4, 950000)
        self.sample(29, 2000000)
        self.send.assert_not_called()

    def test_send_failure_does_not_mark_as_delivered(self):
        self.send.side_effect = [[], ["telegram"]]
        self.sample(0, 25000)
        self.sample(1, 35000, quiet=True)
        self.sample(2, 38000)
        self.assertFalse(self.state["sent"])
        self.sample(3, 39000)
        self.assertIn("yt:" + VID, self.state["sent"])
        self.assertEqual(self.send.call_count, 2)

    def test_off_feed_retry_without_fabricating_data(self):
        self.watch.side_effect = [TimeoutError, dict(ITEM, views=53000)]
        self.sample(0, 27372)
        for hours in (6, 7, 12):
            self.time.return_value = NOW + hot.HOUR * hours
            hot.youtube(self.state, {})
        self.assertEqual(self.watch.call_count, 2)
        self.send.assert_called_once()

    def test_new_videos_do_not_count_toward_growth(self):
        recent = dict(ITEM, published="2026-12-23")
        self.assertIsNone(hot._growth(recent, 10000, NOW))
        self.assertIsNone(hot._growth(recent, 120000, NOW + 2 * hot.DAY))

    def test_optional_local_x_disabled_and_hourly_cap(self):
        event = {"key": "x:42", "name": "AI video", "url": "https://x.com/i/status/42",
                 "detail": "热门切片，原日期待核", "old": False}
        with tempfile.TemporaryDirectory() as folder, patch.dict(hot.os.environ, {}, clear=True), \
                patch.object(x_clips, "fetch", return_value=[event]) as fetch:
            hot.check_x(folder, {})
            fetch.assert_not_called()
            hot.os.environ.update(X_BEARER_TOKEN="dummy", X_WATCH_ACCOUNTS="@author")
            hot.check_x(folder, {})
            hot.check_x(folder, {})
            fetch.assert_called_once()
            self.time.return_value += hot.HOUR
            hot.check_x(folder, {})
            self.assertEqual(fetch.call_count, 2)
            self.send.assert_called_once()
            self.assertIn("待核", self.send.call_args.args[0]["headline"])
