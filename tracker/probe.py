"""One-off probe run from GitHub Actions (mode=probe) to see what a site returns
from a runner. Prints status, size and model-looking snippets. Sends nothing."""
import re
import sys
import urllib.request

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/140.0 Safari/537.36")

URLS = [
    "https://lmarena.ai/",
    "https://lmarena.ai/?mode=direct",
    "https://lmarena.ai/leaderboard",
    "https://lmarena.ai/code",
    "https://lmarena.ai/api/models",
    "https://lmarena.ai/api/v1/models",
    "https://lmarena.ai/leaderboard/text",
    "https://lmarena.ai/leaderboard/webdev",
]

PATTERNS = [r'\\?"publicName\\?":\\?"([^"\\]+)', r'\\?"organization\\?":\\?"([^"\\]+)',
            r'\\?"provider\\?":\\?"([^"\\]+)', r'checkpoint[^"]{0,40}', r'\\?"id\\?":\\?"([0-9a-f-]{36})']


def main(urls):
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA,
                                                       "Accept": "text/html,application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read().decode("utf-8", "replace")
                print("\n### %s -> %s, %d bytes" % (url, r.status, len(body)))
        except Exception as e:
            print("\n### %s -> ERROR %s" % (url, e))
            continue
        for pat in PATTERNS:
            hits = re.findall(pat, body)
            uniq = list(dict.fromkeys(hits))
            print("  %-40s %4d hits  %s" % (pat[:40], len(hits), uniq[:25]))
        scripts = re.findall(r'src="(/_next/static/[^"]+\.js)"', body)
        print("  scripts:", len(scripts), scripts[:5])
        print("  head:", re.sub(r"\s+", " ", body[:300]))


if __name__ == "__main__":
    main(sys.argv[1:] or URLS)
