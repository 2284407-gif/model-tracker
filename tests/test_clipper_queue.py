"""Offline checks for the Windows interview queue and private backfills."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from tracker import clipper, notify
from tracker.sources import interviews


NOW = int(datetime(2026, 12, 27, 12, tzinfo=timezone.utc).timestamp())
DAY = 86400
A, B, C = ("yt:sample%05d" % n for n in range(1, 4))


def interview(key, age=3600):
    return {
        "published": datetime.fromtimestamp(NOW - age, timezone.utc).isoformat(),
        "org": "sacks", "title": "Interview taking off · David Sacks",
        "name": "David Sacks on AI", "detail": "12K views · All-In Podcast",
        "url": "https://www.youtube.com/watch?v=" + key[3:],
    }


class ClipperQueueTest(unittest.TestCase):
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory())) / "clipper.json"
        self.enterContext(patch.object(clipper, "STATE", str(self.state)))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(clipper, "log"))
        self.now = self.enterContext(patch.object(clipper.time, "time", return_value=NOW))
        self.collect = self.enterContext(patch.object(interviews, "collect"))
        self.clip = self.enterContext(patch.object(clipper, "clip", return_value=True))

    def check(self, entries, elapsed=0):
        self.now.return_value = NOW + elapsed
        self.collect.return_value = {"_watch": {"silent": True, "samples": {}}, **entries}
        clipper.check()
        return json.loads(self.state.read_text(encoding="utf-8"))

    def test_first_run_uses_full_five_day_window_then_deduplicates(self):
        entries = {A: interview(A, 4 * DAY + 23 * 3600),
                   B: interview(B, 5 * DAY), C: interview(C, -60)}
        state = self.check(entries)
        self.assertEqual(state[A], "sent")
        self.assertNotEqual(state.get(B), "sent")
        self.assertNotEqual(state.get(C), "sent")
        self.check(entries)
        self.clip.assert_called_once_with(entries[A]["url"], "David Sacks")

    def test_legacy_baseline_and_failed_twelve_are_not_permanent_skips(self):
        self.state.write_text(json.dumps({
            "_people": ["openai"], A: "baseline", B: "failed 12", C: "sent",
        }), encoding="utf-8")
        entries = {k: interview(k, 3 * DAY) for k in (A, B, C)}
        state = self.check(entries)
        self.assertCountEqual([c.args[0] for c in self.clip.call_args_list],
                              [entries[A]["url"], entries[B]["url"]])
        self.assertEqual([state[k] for k in entries], ["sent"] * 3)

    def test_exception_does_not_block_next_video(self):
        self.clip.side_effect = [TimeoutError("offline"), True]
        state = self.check({A: interview(A), B: interview(B)})
        self.assertNotEqual(state.get(A), "sent")
        self.assertEqual(state[B], "sent")
        self.assertEqual(self.clip.call_count, 2)

    def test_unsent_retries_off_feed_after_delay_and_only_once(self):
        self.clip.side_effect = [False, True]
        entry = interview(A)
        state = self.check({A: entry})
        self.assertNotEqual(state.get(A), "sent")
        self.check({A: entry}, elapsed=9 * 60)
        self.clip.assert_called_once()
        state = self.check({}, elapsed=11 * 60)
        self.assertEqual(state[A], "sent")
        self.assertEqual(self.clip.call_args.args[0], entry["url"])
        self.check({A: entry}, elapsed=2 * 3600)
        self.assertEqual(self.clip.call_count, 2)

    def test_expired_pending_video_is_not_retried(self):
        self.clip.return_value = False
        self.check({A: interview(A, 5 * DAY - 11 * 60)})
        state = self.check({}, elapsed=11 * 60)
        self.clip.assert_called_once()
        self.assertNotEqual(state.get(A), "sent")

    def test_twelve_failed_attempts_do_not_silently_retire_a_fresh_video(self):
        self.clip.side_effect = [False] * 12 + [True]
        entry = interview(A)
        for hour in range(12):
            state = self.check({A: entry}, elapsed=hour * 3600)
            self.assertNotEqual(state.get(A), "sent")
        self.assertEqual(self.clip.call_count, 12)
        state = self.check({A: entry}, elapsed=12 * 3600)
        self.assertEqual(self.clip.call_count, 13)
        self.assertEqual(state[A], "sent")

    def test_noted_is_final_and_a_stuck_video_is_told_once(self):
        tell = self.enterContext(patch.object(notify, "telegram_text", return_value=True))
        self.clip.side_effect = ["noted"]
        state = self.check({A: interview(A)})
        self.assertEqual(state[A], "noted")
        self.check({A: interview(A)}, elapsed=2 * 3600)
        self.clip.assert_called_once()
        self.clip.side_effect = clipper.Busy("Gemini 正忙")
        for hour in range(3, 9):
            self.check({B: interview(B)}, elapsed=hour * 3600)
        tell.assert_called_once()
        self.assertIn("Gemini 正忙", tell.call_args.args[0])
        self.assertIn("不是没有好内容", tell.call_args.args[0])


class PrivateBackfillTest(unittest.TestCase):
    def test_backfill_sends_to_owner_not_connected_group(self):
        self.enterContext(patch.dict(os.environ, {
            "TELEGRAM_BOT_TOKEN": "dummy", "TELEGRAM_CHAT_ID": "owner-chat",
        }, clear=True))
        connected = self.enterContext(patch.object(notify.groups, "connected",
                                                  return_value=["other-chat"]))
        post = self.enterContext(patch.object(
            notify, "_post", return_value=b'{"ok":true,"result":{"message_id":42}}'))
        video = Path(self.enterContext(tempfile.TemporaryDirectory())) / "clip.mp4"
        video.write_bytes(b"fixture")
        self.assertTrue(notify.telegram_video(str(video), "highlight", private=True))
        post.assert_called_once()
        url, body, _ = post.call_args.args
        self.assertTrue(url.endswith("/sendVideo"))
        self.assertIn(b"owner-chat", body)
        self.assertNotIn(b"other-chat", body)
        connected.assert_not_called()
