"""Offline fixtures only; no X credentials or network needed."""
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from tracker.sources import x_clips

NOW = datetime(2026, 12, 27, 4, tzinfo=timezone.utc)
OLD = "2026-07-25T12:00:00Z"
NEW = "2026-12-26T20:30:00Z"
VID = "example-123"
TITLE = "Sam Altman: How Researchers Can Build Better Software Using Shared Models"
ARCHIVE = {VID: {"published": OLD, "title": TITLE, "channel": "Sample Show"}}


def post(**kw):
    return dict({"id": "42", "author_id": "10", "text": "AI video", "created_at": NEW,
                 "attachments": {"media_keys": ["video"]},
                 "public_metrics": {"impression_count": 50000}}, **kw)


def linked(vid=VID):
    return post(text="Watch", attachments={}, entities={"urls": [
        {"expanded_url": "https://youtu.be/%s?si=test" % vid}]})


class XClipsTest(unittest.TestCase):
    def setUp(self):
        mock = patch.object(x_clips, "http_get")
        self.get = mock.start()
        self.addCleanup(mock.stop)

    def fetch(self, *posts, refs=(), archive=ARCHIVE):
        data = {"data": posts, "includes": {"users": [{"id": "10", "username": "author"}],
                "media": [{"media_key": "video", "type": "video"},
                          {"media_key": "photo", "type": "photo"}], "tweets": refs},
                "meta": {"next_token": "ignored"}}
        self.get.return_value = json.dumps(data).encode()
        return x_clips.fetch("dummy", ["author"], NOW, archive)

    def test_disabled_and_errors(self):
        for token, accounts in [("", ["author"]), ("dummy", []), ("dummy", ["bad query"])]:
            self.assertEqual(x_clips.fetch(token, accounts, NOW, {}), [])
        self.get.assert_not_called()
        self.get.side_effect = ValueError("sensitive")
        with self.assertRaises(RuntimeError) as error:
            x_clips.fetch("dummy", ["author"], NOW, {})
        self.assertNotIn("sensitive", str(error.exception))

    def test_one_page_and_unknown_date(self):
        row, = self.fetch(post(text="Sam Altman: unreleased news"), post())
        self.get.assert_called_once()
        args, kwargs = self.get.call_args
        self.assertEqual(kwargs["retries"], 1)
        self.assertNotIn("dummy", args[0])
        query = parse_qs(urlsplit(args[0]).query)
        self.assertEqual(query["start_time"], ["2026-12-26T04:00:00Z"])
        self.assertIn("from:author", query["query"][0])
        self.assertEqual(row["url"], "https://x.com/author/status/42")
        self.assertIn("Sam Altman", row["name"])
        self.assertNotIn("unreleased news", str(row))
        self.assertIn("热门切片，原日期待核", row["detail"])
        self.assertFalse(row["old"])

    def test_filter(self):
        self.assertEqual(self.fetch(post(created_at=OLD), post(text="weather report"),
                                    post(attachments={"media_keys": ["photo"]}),
                                    post(public_metrics={"impression_count": 49999, "like_count": 999})), [])
        self.assertEqual(len(self.fetch(post(public_metrics={"like_count": 1000}))), 1)

    def test_field_compatibility_and_rate_limit(self):
        self.get.side_effect = [HTTPError("test", 400, "fields", {}, None), b'{"data": []}']
        self.assertEqual(self.fetch(), [])
        self.assertIn("post.fields", self.get.call_args.args[0])
        self.get.reset_mock()
        self.get.side_effect = HTTPError("test", 429, "limit", {}, None)
        with self.assertRaises(RuntimeError):
            self.fetch()
        self.get.assert_called_once()

    def test_youtube_id(self):
        row, = self.fetch(linked())
        self.assertEqual(row["key"], "yt:" + VID)
        self.assertTrue(row["old"])
        self.assertIn(OLD[:10], row["detail"])
        self.assertIn(VID, row["original_url"])
        self.assertEqual(self.fetch(linked(), archive={VID: {"title": TITLE, "published": NEW}}), [])
        for prefix in ["https://www.youtube.com/watch?v=", "https://m.youtube.com/shorts/"]:
            self.assertEqual(x_clips._youtube(prefix + VID), VID)
        self.assertIsNone(x_clips._youtube("https://evilyoutube.com/watch?v=" + VID))

    def test_quoted_video_not_reply_or_plain_text(self):
        quote = post(text="Wow", attachments={}, referenced_tweets=[{"type": "quoted", "id": "1"}])
        row, = self.fetch(quote, refs=[post(id="1", created_at=OLD)])
        self.assertTrue(row["old"])
        self.assertEqual(row["key"], "x:1")
        self.assertIn(OLD[:10], row["detail"])
        self.assertEqual(self.fetch(quote, refs=[post(id="1")]), [])
        self.assertEqual(self.fetch(quote, refs=[post(id="1", created_at=OLD, attachments={})]), [])
        quote["referenced_tweets"][0]["type"] = "replied_to"
        self.assertEqual(self.fetch(quote, refs=[post(id="1", created_at=OLD)]), [])

    def test_long_title_is_only_a_hint(self):
        row, = self.fetch(post(note_tweet={"text": TITLE + "!"}))
        self.assertFalse(row["old"])
        self.assertIn("疑似", row["detail"])
        self.assertIn(VID, row["original_url"])
        self.assertNotIn("original_url", self.fetch(post(text="Sam Altman: How Researchers"))[0])

    def test_exact_quote_needs_ten_words_and_same_speaker(self):
        phrase = "These researchers can easily build better software using shared models"
        record = dict(ARCHIVE[VID], phrase=phrase, published=OLD[:10])
        clip = post(text="Sam Altman: " + phrase.upper().replace("EASILY", "EASILY,"))
        row, = self.fetch(clip, archive={VID: record})
        self.assertFalse(row["old"])
        self.assertIn("疑似旧片 · 对应片段 " + OLD[:10], row["detail"])
        self.assertIn(VID, row["original_url"])
        self.assertNotIn(phrase.upper(), str(row))
        for tweet, archive in [
            (post(text="Elon Musk: " + phrase), {VID: record}),
            (post(text="Sam Altman: " + phrase.replace("better", "new")), {VID: record}),
            (clip, {VID: dict(record, phrase=phrase.split(" ", 1)[1])}),
            (clip, {VID: record, "another-123": record}),
        ]:
            self.assertNotIn("original_url", self.fetch(tweet, archive=archive)[0])


if __name__ == "__main__":
    unittest.main()
