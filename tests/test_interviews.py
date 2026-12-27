import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.error import HTTPError

from tracker import config
from tracker.sources import interviews, yt_fallback

CHANNEL = "UCESLZhusAkFfsNsApnjF_Cg"
VID = "rXox_xc-ddM"


def entry(days=0, views=12000, title="David Sacks: Open Source AI", vid=VID):
    date = datetime.now(timezone.utc) - timedelta(days=days, minutes=1)
    return {"vid": vid, "title": title, "views": views, "published": date.isoformat()}


class InterviewsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(config, "INTERVIEW_CHANNELS", [("All-In Podcast", CHANNEL)]))
        self.enterContext(patch.object(config, "INTERVIEW_SHOWS", []))
        self.get = self.enterContext(patch.object(interviews, "_get"))
        self.enterContext(patch.object(interviews.time, "sleep"))

    def test_xml_and_invalid_body(self):
        xml = """<feed xmlns="urn:atom" xmlns:yt="urn:yt" xmlns:m="urn:media">
          <entry><yt:videoId>rXox_xc-ddM</yt:videoId><title>A &amp; B</title>
          <published>2026-07-25T00:00:00Z</published>
          <m:group><m:statistics views="29000" /></m:group></entry></feed>"""
        item, = interviews._parse(xml)
        self.assertEqual((item["vid"], item["views"], item["title"]), (VID, 29000, "A & B"))
        with self.assertRaises(ValueError):
            interviews._parse("<html>sorry</html>")
        with self.assertRaises(ValueError):
            interviews._parse("<feed></feed>")

    def test_primary_503_gets_uploads_and_long_only_deduped(self):
        error = HTTPError("test", 503, "busy", {}, None)
        self.get.side_effect = [error, [entry()], [entry(), entry(vid="second-1234")]]
        result = interviews.collect({})
        self.assertEqual(set(result), {"_watch", "yt:" + VID, "yt:second-1234"})
        self.assertEqual(self.get.call_args_list[1].args[0], "playlist_id=UULF" + CHANNEL[2:])
        self.assertEqual(self.get.call_args_list[2].args[0], "playlist_id=UU" + CHANNEL[2:])

    def test_long_survives_other_failures_and_retry_recovers(self):
        self.get.side_effect = [TimeoutError, [entry()], TimeoutError, TimeoutError]
        self.assertIn("yt:" + VID, interviews.collect({}))
        self.get.side_effect = [TimeoutError, TimeoutError, TimeoutError, [entry()]]
        self.assertIn("yt:" + VID, interviews.collect({}))

    def test_page_recovery_and_total_failure(self):
        self.get.side_effect = TimeoutError
        with patch.object(yt_fallback, "channel_entries", side_effect=[[entry()], ValueError]):
            self.assertIn("yt:" + VID, interviews.collect({}))
            with self.assertRaises(RuntimeError):
                interviews.collect({})

    def test_rate_limit(self):
        self.get.side_effect = HTTPError("test", 429, "slow down", {}, None)
        with self.assertRaises(RuntimeError):
            interviews.collect({})
        self.get.assert_called_once()

    def test_new_people_and_thresholds(self):
        for title in ("David Sacks", "Hugging Face CEO on the future", "Fei-Fei Li",
                      "梁文锋", "Mira Murati", "Yann LeCun", "Daniela Amodei"):
            self.get.return_value = [entry(4, 10000, title)]
            item = interviews.collect({})["yt:" + VID]
            self.assertNotIn("Dario", item["title"])
        for row in [entry(5), entry(views=9999), entry(views=None), entry(title="Goldman Sachs"),
                    entry(title="Three sacks of rice"), entry(days=-1)]:
            self.get.return_value = [row]
            self.assertNotIn("yt:" + VID, interviews.collect({}))

    def test_old_never_enters_clipper(self):
        self.get.return_value = [entry(155, 27372)]
        result = interviews.collect({})
        self.assertEqual(set(result), {"_watch"})
        self.assertEqual(result["_watch"]["samples"][VID]["views"], 27372)

    def test_show_playlist_keeps_exception_to_title_and_views(self):
        with patch.object(config, "INTERVIEW_SHOWS", [("Release Notes", "plist", "google", "guest")]):
            self.get.side_effect = [[entry(8)], TimeoutError, TimeoutError]
            with patch.object(yt_fallback, "playlist_entries", return_value=[entry(1, 2, "Episode")]):
                self.assertEqual(interviews.collect({})["yt:" + VID]["who"], "guest")
