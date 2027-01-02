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
        self.good = {"start": 130, "end": 190, "quote": "Test.", "why_zh": "Test", "score": 9, "ok": True, "faults": []}
        self.pick = self.enterContext(patch.object(clipper, "choose", return_value=(self.good, [self.good])))
        out = root / "clip.mp4"
        out.write_bytes(b"fixture")
        self.cut = self.enterContext(patch.object(clipper, "cut", return_value=out))
        self.send = self.enterContext(patch.object(notify, "telegram_video", return_value=True))
        self.note = self.enterContext(patch.object(notify, "telegram_text", return_value=True))

    def test_failure_to_send_is_not_success(self):
        self.send.return_value = False
        self.assertFalse(clipper.clip("url", private=True))
        self.assertEqual(self.cut.call_args.args[2:4], (130, 190))
        self.assertTrue(self.send.call_args.kwargs["private"])

    def test_nothing_good_enough_is_told_not_hidden_and_no_video_goes_out(self):
        weak = dict(self.good, ok=False, score=5, faults=["不够精彩"])
        self.pick.return_value = (None, [weak])
        self.assertEqual(clipper.clip("https://youtu.be/x"), "noted")
        self.cut.assert_not_called()
        self.send.assert_not_called()
        text = self.note.call_args.args[0]
        for part in ("没有一段过关", "不够精彩", "2:10-3:10", "t=130s", "clip-url.cmd"):
            self.assertIn(part, text)
        self.note.return_value = False   # the note did not arrive: not done yet
        self.assertFalse(clipper.clip("https://youtu.be/x"))

    def test_runner_up_is_listed_for_the_owner_but_not_for_groups(self):
        other = dict(self.good, start=400, end=450, score=8, quote="Another one.")
        self.pick.return_value = (self.good, [self.good, other])
        self.assertTrue(clipper.clip("https://youtu.be/x"))
        _, mine, groups = self.send.call_args.args
        self.assertIn("Another one.", mine)
        self.assertNotIn("Another one.", groups)
        self.assertNotIn("分", groups)

    def test_caption_429_uses_local_speech_and_a_busy_model_never_sends_a_random_cut(self):
        self.subs.side_effect = OSError("429")
        self.assertTrue(clipper.clip("url"))
        self.speech.assert_called_once()
        self.assertIs(self.cut.call_args.args[-1], self.words)
        self.cut.reset_mock()
        self.pick.side_effect = clipper.Busy("busy")
        with self.assertRaises(clipper.Busy):
            clipper.clip("url")
        self.cut.assert_not_called()

    def test_no_transcript_is_not_cut_blindly(self):
        self.subs.return_value = []
        self.speech.return_value = []
        with self.assertRaises(clipper.Busy):
            clipper.clip("url")
        self.cut.assert_not_called()

    def test_a_short_video_is_judged_whole(self):
        self.info["duration"] = 75
        self.assertTrue(clipper.clip("url"))
        whole = self.pick.call_args.args[4][0]
        self.assertEqual((whole["start"], whole["end"]), (0, 75))
        self.info["duration"] = 90
        self.assertTrue(clipper.clip("url"))
        self.assertEqual(len(self.pick.call_args.args), 4)

    def test_owner_can_force_a_part(self):
        self.assertTrue(clipper.clip("url", span=(300.0, 340.0)))
        self.pick.assert_not_called()
        a, b = self.cut.call_args.args[2:4]
        self.assertAlmostEqual(a, 300, delta=3)
        self.assertAlmostEqual(b, 340, delta=5)
        self.assertEqual(clipper.parse_args(["https://youtu.be/x 11:21-12:10"]), ("https://youtu.be/x", (681.0, 730.0)))
        self.assertEqual(clipper.parse_args(["https://youtu.be/x"]), ("https://youtu.be/x", None))
        self.assertEqual(clipper.parse_args(["u", "1:02:03", "-", "1:03:00"])[1], (3723.0, 3780.0))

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
