"""No real downloads, model calls, credentials or messages."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tracker import clipper, local_speech, notify, run, video


class ClipDeliveryTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(clipper, "ROOT", str(root)))
        self.enterContext(patch.object(clipper, "log"))
        fake = MagicMock()
        self.enterContext(patch.dict(sys.modules, {"yt_dlp": fake}))
        self.info = {"title": "Test", "duration": 1000}
        fake.YoutubeDL.return_value.__enter__.return_value.extract_info.return_value = self.info
        self.words = [(i, "Test.") for i in range(1000)]
        self.subs = self.enterContext(patch.object(clipper, "words_of", return_value=self.words))
        self.speech = self.enterContext(patch.object(local_speech, "words_for", return_value=self.words))
        self.pick = self.enterContext(patch.object(clipper, "choose", return_value=None))
        out = root / "clip.mp4"
        out.write_bytes(b"fixture")
        self.cut = self.enterContext(patch.object(clipper, "cut", return_value=out))
        self.send = self.enterContext(patch.object(notify, "telegram_video", return_value=True))

    def test_no_news_is_still_clipped_and_failure_is_not_success(self):
        self.pick.return_value = {"start": 130, "end": 190, "news": False, "quote": "", "why_zh": "Test"}
        self.send.return_value = False
        self.assertFalse(clipper.clip("url", private=True))
        self.assertEqual(self.cut.call_args.args[2:4], (130, 190))
        self.assertTrue(self.send.call_args.kwargs["private"])

    def test_caption_429_and_selector_failure(self):
        self.subs.side_effect = OSError("429")
        self.pick.side_effect = TimeoutError
        self.assertTrue(clipper.clip("url"))
        self.speech.assert_called_once()
        args = self.cut.call_args.args
        self.assertTrue(45 <= args[3] - args[2] <= 75)
        self.assertIs(args[-1], self.words)

    def test_no_transcript_chapter_fallback(self):
        self.subs.return_value = []
        self.speech.return_value = []
        self.info["chapters"] = [{"start_time": 330, "end_time": 600}]
        self.assertTrue(clipper.clip("url"))
        self.assertEqual(self.cut.call_args.args[2:4], (330, 390))
        self.assertIn("无可用字幕", self.send.call_args.args[1])

    def test_75_seconds_boundary(self):
        self.info["duration"] = 75
        self.assertTrue(clipper.clip("url"))
        self.assertEqual(self.cut.call_args.args[2:4], (0, 75))
        self.pick.assert_not_called()
        self.info["duration"] = 90
        self.assertTrue(clipper.clip("url"))
        self.pick.assert_called_once()
        a, b = self.cut.call_args.args[2:4]
        self.assertTrue(45 <= b - a <= 75)

    def test_live_waits_for_recording(self):
        self.info["is_live"] = True
        self.assertFalse(clipper.clip("url"))
        self.send.assert_not_called()

    def test_cloud_sends_link_not_raw_video(self):
        alert = {"source": "YouTube", "company": "Example", "headline": "interview",
                 "items": [{"name": "Interview", "url": "url"}]}
        with patch.object(run, "render_png"), patch("tracker.chinese.translate"), \
                patch.object(notify, "send") as send, patch.object(video, "send") as raw:
            run.deliver(alert, False)
            send.assert_called_once()
            raw.assert_not_called()
