import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from tracker.sources import yt_fallback as yt


CHANNEL = "UCESLZhusAkFfsNsApnjF_Cg"
SHOW = "PLOU2XLYxmsIIJoHc47Lg92gfgzZPyfW7Y"
VID = "rXox_xc-ddM"
DATE = "2026-07-25T00:00:00-07:00"


def page(data, name="ytInitialData"):
    return "var " + name + " = " + json.dumps(data) + ";"


def card(vid, title="David Sacks"):
    return {"lockupViewModel": {"contentId": vid, "metadata": {
        "lockupMetadataViewModel": {"title": {"content": title}}}}}


def episode(vid, label, playlist=SHOW, endpoint_id=None):
    row = card(vid, "Release Notes")
    data = row["lockupViewModel"]
    data["rendererContext"] = {"commandContext": {"onTap": {"innertubeCommand": {
        "watchEndpoint": {"playlistId": playlist, "videoId": endpoint_id or vid}}}}}
    data["metadata"]["lockupMetadataViewModel"]["metadata"] = {
        "contentMetadataViewModel": {"metadataRows": [{"metadataParts": [{"text": {"content": label}}]}]}}
    return row


class FallbackTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(yt.config, "INTERVIEW_PEOPLE", [
            ("David Sacks", "sacks", r"\bdavid sacks\b")]))
        self.fetch = self.enterContext(patch.object(yt, "_page"))

    def test_player_keeps_exact_timestamp_and_checks_identity(self):
        iso = "2026-07-25T19:02:00+00:00"
        self.fetch.return_value = page({
            "videoDetails": {"videoId": VID, "title": "AI", "viewCount": "12345"},
            "microformat": {"playerMicroformatRenderer": {"publishDate": iso}}
        }, "ytInitialPlayerResponse")
        self.assertEqual(yt.watch_info(VID), {"published": iso, "views": 12345, "title": "AI"})
        with self.assertRaises(ValueError):
            yt.watch_info("12345678901")

    def test_watch_without_player_info_and_shorts(self):
        self.fetch.return_value = page({"videoPrimaryInfoRenderer": {
            "title": {"runs": [{"text": "David Sacks"}]},
            "dateText": {"simpleText": "Jul 25, 2026"},
            "viewCount": {"videoViewCountRenderer": {"originalViewCount": "27372"}}}})
        self.assertEqual(yt.watch_info(VID), {"published": DATE, "views": 27372, "title": "David Sacks"})
        self.fetch.return_value = page({"videoDescriptionHeaderRenderer": {
            "publishDate": {"simpleText": "Jul 25, 2026"}, "views": {"simpleText": "27,372 views"}}})
        self.assertEqual(yt.watch_info(VID)["views"], 27372)

    def test_missing_absolute_date_or_exact_count_is_not_a_measurement(self):
        for label, count in [("5 months ago", "10,123 views"), ("Jul 25, 2026", "10K views")]:
            self.fetch.return_value = page({"videoDescriptionHeaderRenderer": {
                "publishDate": {"simpleText": label}, "views": {"simpleText": count}}})
            with self.assertRaises(ValueError):
                yt.watch_info(VID)

    def test_one_detail_per_tab_before_second_match(self):
        short = {"shortsLockupViewModel": {"entityId": "shorts-shelf-item-" + VID,
                 "overlayMetadata": {"primaryText": {"content": "David Sacks on AI"}}}}
        self.fetch.side_effect = [
            page({"contents": [card("12345678901"), card("12345678902")]}),
            page({"contents": [short]})]
        with patch.object(yt, "watch_info", return_value={"views": 27000, "published": DATE}) as watch:
            out = yt.channel_entries(CHANNEL)
        self.assertEqual(watch.call_count, 2)
        self.assertEqual([x["vid"] for x in out], ["12345678901", VID])
        self.assertEqual(out[-1]["title"], "David Sacks on AI")

    def test_no_matches_is_not_a_failure_but_bad_layout_is(self):
        self.fetch.side_effect = ["", page({"contents": [card(VID, "Not an interview")]}), "", page({})]
        self.assertEqual(yt.channel_entries(CHANNEL), [])
        with self.assertRaises(ValueError):
            yt.channel_entries(CHANNEL)

    def test_duplicate_and_detail_failure(self):
        self.fetch.return_value = page({"contents": [card(VID), card(VID)]})
        with patch.object(yt, "watch_info", side_effect=TimeoutError) as watch:
            with self.assertRaises(TimeoutError):
                yt.channel_entries(CHANNEL)
        watch.assert_called_once_with(VID)

    def test_rate_limit_stops_requests(self):
        self.fetch.side_effect = HTTPError("test", 429, "rate limited", {}, None)
        with self.assertRaises(HTTPError):
            yt.channel_entries(CHANNEL)
        self.fetch.assert_called_once()

    def test_playlist_checks_membership_and_ranks_before_fetching(self):
        self.fetch.return_value = page({"contents": [
            episode("12345678901", "2w ago"), episode("12345678902", "1h ago", playlist="other"),
            episode("12345678903", "1h ago", endpoint_id=VID), episode("12345678904", "5d ago"),
            episode("12345678905", "2 days ago"), episode(VID, "3h ago"), episode(VID, "3h ago")]})
        with patch.object(yt, "watch_info", return_value={"views": 234, "published": DATE}) as watch:
            result = yt.playlist_entries(SHOW)
        self.assertEqual(watch.call_count, 2)
        self.assertEqual([row["vid"] for row in result], [VID, "12345678905"])
        self.assertEqual(result[0]["published"], DATE)
        self.assertEqual(result[0]["title"], "Release Notes")

    def test_playlist_old_episodes_need_no_watch_pages(self):
        self.fetch.return_value = page({"contents": [
            episode(VID, "6d ago"), episode("12345678901", "1mo ago")]})
        self.assertEqual(yt.playlist_entries(SHOW), [])
        self.fetch.assert_called_once()

    def test_playlist_ignores_stray_video_and_rejects_wrong_page(self):
        self.fetch.return_value = page({"contents": [card(VID), episode(VID, "1d ago", "other")]})
        with self.assertRaises(ValueError):
            yt.playlist_entries(SHOW)
        self.fetch.assert_called_once()

    def test_playlist_never_fakes_date_at_boundary(self):
        self.fetch.side_effect = [page({"contents": [episode(VID, "5d ago")]}), ""]
        with self.assertRaises(ValueError):
            yt.playlist_entries(SHOW)
        self.assertEqual(self.fetch.call_count, 2)
