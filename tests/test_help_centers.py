import unittest
from unittest import mock

from tracker import config
from tracker.sources import help_centers as h

SITEMAP = """<?xml version="1.0"?><urlset>
<url><loc>https://help.example.com/en/articles/1-age</loc><lastmod>2026-11-20T00:00:00Z</lastmod></url>
<url><loc>https://help.example.com/en/articles/2-plans</loc></url>
<url><loc>https://help.example.com/de/articles/1-alter</loc></url>
</urlset>"""


def page(title, *paras):
    body = "".join("<p>%s</p>" % p for p in paras)
    return ("<html><head><title>%s | Example Help Center</title><script>var x='Nope.';</script></head>"
            "<body><nav><p>Home page link text.</p></nav><article><h1>%s</h1>%s</article>"
            "<footer><p>Footer text that changes 123.</p></footer></body></html>" % (title, title, body))


class HelpCentersTest(unittest.TestCase):
    def setUp(self):
        self.pages = {
            "https://help.example.com/sitemap.xml": SITEMAP,
            "https://help.example.com/en/articles/1-age": page(
                "Age checks", "You must be at least 18 years old to use it."),
            "https://help.example.com/en/articles/2-plans": page(
                "Plans", "There are three plans to pick from."),
        }
        p1 = mock.patch.object(h, "_get", side_effect=lambda u: self.pages[u])
        p2 = mock.patch.object(config, "HELP_CENTERS", [
            {"label": "Example help", "org": "example", "start": "https://help.example.com/sitemap.xml",
             "articles": r"^https://help\.example\.com/en/articles/\d"}])
        p1.start(), p2.start()
        self.addCleanup(mock.patch.stopall)

    def loud(self, cur):
        return [v for v in cur.values() if not v.get("silent")]

    def test_article_body_only(self):
        title, sents = h.read_article(page("Age checks", "One sentence here. Two sentences here."))
        self.assertEqual(title, "Age checks")
        self.assertEqual(sents, ["One sentence here.", "Two sentences here."])

    def test_first_read_is_quiet_and_added_sentence_is_reported(self):
        first = h.collect({})
        self.assertEqual(self.loud(first), [])
        self.assertEqual(len([v for v in first.values() if v.get("kind") == "article"]), 2)
        self.pages["https://help.example.com/en/articles/1-age"] = page(
            "Age checks", "You must be at least 18 years old to use it.",
            "Starting January 1, 2027, new accounts may go through an age check.")
        second = h.collect(first)
        loud = self.loud(second)
        self.assertEqual(len(loud), 1)
        self.assertEqual(loud[0]["title"], "Help article updated · Example help")
        self.assertIn("January 1, 2027", loud[0]["detail"])

    def test_footer_or_removed_text_is_not_news(self):
        first = h.collect({})
        self.pages["https://help.example.com/en/articles/2-plans"] = page("Plans").replace(
            "Footer text that changes 123", "Footer text that changes 456")
        self.assertEqual(self.loud(h.collect(first)), [])

    def test_new_article_in_sitemap(self):
        first = h.collect({})
        self.pages["https://help.example.com/sitemap.xml"] = SITEMAP.replace(
            "</urlset>", "<url><loc>https://help.example.com/en/articles/3-new</loc></url></urlset>")
        self.pages["https://help.example.com/en/articles/3-new"] = page(
            "Data sharing", "We share your email with a provider.")
        loud = self.loud(h.collect(first))
        self.assertEqual([(v["title"], v["name"]) for v in loud],
                         [("New help article · Example help", "Data sharing")])

    def test_relative_dates_are_ignored(self):
        _, sents = h.read_article(page("Notes", "Updated: 6 days ago", "Real text stays here."))
        self.assertEqual(sents, ["Real text stays here."])

    def test_walks_category_pages(self):
        self.pages.update({
            "https://help.example.com/en/": '<a href="/en/collections/1-a">A</a>',
            "https://help.example.com/en/collections/1-a":
                '<a href="/en/articles/1-age?x=1">x</a><a href="/en/collections/2-b">B</a>',
            "https://help.example.com/en/collections/2-b": '<a href="/en/articles/2-plans">y</a>',
        })
        found = h.crawl("https://help.example.com/en/", r"/en/articles/\d", r"/en/collections/\d")
        self.assertEqual(sorted(found), ["https://help.example.com/en/articles/1-age",
                                         "https://help.example.com/en/articles/2-plans"])


if __name__ == "__main__":
    unittest.main()
