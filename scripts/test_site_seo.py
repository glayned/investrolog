"""Checks of what search engines and AI crawlers read: head tags, sitemap.xml and the /next/ redirects."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://investrolog.pro"
MARKETS = ("ng", "cl", "gc", "si", "cc", "kc")
# Russian address of every page that search engines should index; the English one is /en + it.
INDEXED = ("/", "/about/", "/methodology/", "/track/", *(f"/markets/{m}/" for m in MARKETS))
MOVED = ("/", "/methodology/", "/privacy/", *(f"/markets/{m}/" for m in MARKETS))


def read(address):
    return (ROOT / address.strip("/") / "index.html").read_text(encoding="utf-8")


def head(address):
    return read(address).split("</head>", 1)[0]


class IndexedPagesTest(unittest.TestCase):
    def test_head_tags(self):
        for ru in INDEXED:
            for address in (ru, "/en" + ru):
                with self.subTest(address=address):
                    html = head(address)
                    self.assertNotIn("noindex", html)
                    self.assertEqual(html.count('rel="canonical"'), 1)
                    self.assertIn(f'<link href="{SITE}{address}" rel="canonical"/>', html)
                    self.assertIn(f'<link href="{SITE}{ru}" hreflang="ru" rel="alternate"/>', html)
                    self.assertIn(f'<link href="{SITE}/en{ru}" hreflang="en" rel="alternate"/>', html)
                    self.assertIn(f'<link href="{SITE}{ru}" hreflang="x-default" rel="alternate"/>', html)
                    self.assertRegex(html, r"<title>[^<]{10,}</title>")
                    self.assertRegex(html, r'<meta content="[^"]{50,}" name="description"/>')

    def test_home_keeps_social_and_structured_data(self):
        for address in ("/", "/en/"):
            html = head(address)
            for marker in ('property="og:title"', 'property="og:description"', 'property="og:image"',
                           'name="twitter:card"', 'application/ld+json', '"@type": "Person"'):
                self.assertIn(marker, html, address)
            self.assertIn("cloudflareinsights", read(address))

    def test_no_page_links_to_the_old_addresses(self):
        for path in ROOT.rglob("*.html"):
            relative = path.relative_to(ROOT).as_posix()
            if relative.startswith(("next/", ".git/")):
                continue
            self.assertNotRegex(path.read_text(encoding="utf-8"), r'(href|src)="/next/', relative)

    def test_privacy_is_not_indexed_but_followed(self):
        for address in ("/privacy/", "/en/privacy/"):
            self.assertIn('<meta content="noindex, follow" name="robots"/>', head(address))


class SitemapTest(unittest.TestCase):
    def test_lists_exactly_the_indexed_pages(self):
        xml = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        expected = sorted(SITE + prefix + ru for ru in INDEXED for prefix in ("", "/en"))
        self.assertEqual(sorted(re.findall(r"<loc>(.*?)</loc>", xml)), expected)
        self.assertNotIn("/next/", xml)

    def test_daily_pages_carry_no_date(self):
        # The matrix and the market pages change every day; a date written once would tell crawlers they have not.
        xml = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        for entry in re.findall(r"<url>.*?</url>", xml, re.S):
            self.assertNotEqual("<changefreq>daily</changefreq>" in entry, "<lastmod>" in entry, entry)

    def test_robots_points_to_the_sitemap(self):
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        self.assertIn(f"Sitemap: {SITE}/sitemap.xml", robots)
        self.assertNotIn("Disallow", robots)


class OldAddressesTest(unittest.TestCase):
    def test_every_moved_page_redirects(self):
        for ru in MOVED:
            for new in (ru, "/en" + ru):
                with self.subTest(new=new):
                    html = read("/next" + new)
                    self.assertIn(f"location.replace('{new}'+location.search+location.hash)", html)
                    self.assertIn(f'<meta content="0; url={new}" http-equiv="refresh"/>', html)
                    self.assertIn(f'<link href="{SITE}{new}" rel="canonical"/>', html)
                    self.assertIn('<meta content="noindex" name="robots"/>', html)

    def test_next_holds_no_other_pages(self):
        pages = {p.relative_to(ROOT / "next").as_posix() for p in (ROOT / "next").rglob("*.html")}
        self.assertEqual(len(pages), 2 * len(MOVED))


if __name__ == "__main__":
    unittest.main()
