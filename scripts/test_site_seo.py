"""Checks of what search engines and AI crawlers read: head tags, sitemap.xml and the /next/ redirects."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://investrolog.pro"
MARKETS = ("ng", "cl", "gc", "si", "cc", "kc")
# Russian address of every page that search engines should index; the English one is /en + it.
INDEXED = ("/", "/about/", "/methodology/", "/track/", "/radar/", "/radar/ng-storage/",
           "/radar/metals/", *(f"/markets/{m}/" for m in MARKETS))
# Russian-only indexed utility pages (no /en mirror).
INDEXED_RU_ONLY = ("/ng-moex/",)
MOVED = ("/", "/methodology/", "/privacy/", *(f"/markets/{m}/" for m in MARKETS))


def read(address):
    return (ROOT / address.strip("/") / "index.html").read_text(encoding="utf-8")


def head(address):
    return read(address).split("</head>", 1)[0]


def structured(address, kind):
    """The only JSON-LD block of the given type in the head of a page."""
    blocks = [json.loads(block) for block in
              re.findall(r'<script type="application/ld\+json">(.*?)</script>', head(address), re.S)]
    found = [block for block in blocks if block["@type"] == kind]
    assert len(found) == 1, (address, kind, len(found))
    return found[0]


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

    def test_ru_only_head_tags(self):
        for address in INDEXED_RU_ONLY:
            with self.subTest(address=address):
                html = head(address)
                self.assertNotIn("noindex", html)
                self.assertEqual(html.count('rel="canonical"'), 1)
                self.assertIn(f'<link href="{SITE}{address}" rel="canonical"/>', html)
                self.assertRegex(html, r"<title>[^<]{10,}</title>")
                self.assertRegex(html, r'<meta content="[^"]{50,}" name="description"/>')
                items = structured(address, "BreadcrumbList")["itemListElement"]
                self.assertEqual([item["position"] for item in items], [1, 2])
                self.assertEqual(items[0]["item"], f"{SITE}/")
                self.assertEqual(items[-1]["item"], SITE + address)

    def test_home_keeps_social_and_structured_data(self):
        for address in ("/", "/en/"):
            html = head(address)
            for marker in ('property="og:title"', 'property="og:description"', 'property="og:image"',
                           'name="twitter:card"', 'application/ld+json', '"@type": "Person"'):
                self.assertIn(marker, html, address)
            self.assertIn("cloudflareinsights", read(address))

    def test_every_page_has_a_link_preview_matching_its_head(self):
        def meta(html, key):
            found = re.findall(rf'<meta content="([^"]*)" (?:property|name)="{re.escape(key)}"/>', html)
            self.assertEqual(len(found), 1, key)
            return found[0]

        days = sorted(path.name for path in (ROOT / "track").iterdir() if path.is_dir())
        self.assertTrue(days)
        for ru in (*INDEXED, *(f"/track/{day}/" for day in days)):
            for prefix in ("", "/en"):
                address = prefix + ru
                with self.subTest(address=address):
                    html = head(address)
                    title = re.search(r"<title>(.*?)</title>", html).group(1)
                    image = f'{SITE}/{"og-en" if prefix else "og"}.jpg'
                    self.assertTrue((ROOT / image.rsplit("/", 1)[1]).is_file())
                    self.assertEqual(meta(html, "og:url"), SITE + address)
                    self.assertEqual(meta(html, "og:image"), image)
                    self.assertEqual(meta(html, "twitter:image"), image)
                    self.assertEqual(meta(html, "twitter:card"), "summary_large_image")
                    self.assertEqual(meta(html, "og:locale"), "en_US" if prefix else "ru_RU")
                    if ru not in ("/", "/about/"):
                        self.assertEqual(meta(html, "og:title"), title)
                        self.assertEqual(meta(html, "twitter:title"), title)
                        self.assertEqual(meta(html, "og:description"), meta(html, "description"))
                        self.assertEqual(meta(html, "twitter:description"), meta(html, "description"))

    def test_home_names_the_project_and_its_author(self):
        for address in ("/", "/en/"):
            person, site = structured(address, "Person"), structured(address, "WebSite")
            self.assertEqual(site["url"], SITE + "/")
            self.assertEqual(site["name"], "InvestroLog × DataMatrix")
            self.assertEqual(site["author"], {"@id": person["@id"]})
            self.assertGreater(len(site["description"]), 50)
        self.assertNotRegex(structured("/en/", "WebSite")["description"], "[а-яё]")

    def test_breadcrumbs_lead_from_the_home_page_to_the_page(self):
        for ru in INDEXED[1:]:
            for prefix in ("", "/en"):
                address = prefix + ru
                with self.subTest(address=address):
                    items = structured(address, "BreadcrumbList")["itemListElement"]
                    self.assertEqual([item["position"] for item in items], list(range(1, len(items) + 1)))
                    self.assertEqual(items[0]["item"], f"{SITE}{prefix}/")
                    self.assertEqual(items[-1]["item"], SITE + address)
                    self.assertTrue(all(item["name"].strip() for item in items))
                    if prefix:
                        self.assertNotRegex(" ".join(item["name"] for item in items), "[а-яё]")

    def test_dated_journal_breadcrumbs_pass_through_the_journal(self):
        days = sorted(path.name for path in (ROOT / "track").iterdir() if path.is_dir())
        self.assertTrue(days)
        for prefix in ("", "/en"):
            for day in days:
                address = f"{prefix}/track/{day}/"
                with self.subTest(address=address):
                    items = structured(address, "BreadcrumbList")["itemListElement"]
                    self.assertEqual([item["position"] for item in items], [1, 2, 3])
                    self.assertEqual([item["item"] for item in items],
                                     [f"{SITE}{prefix}/", f"{SITE}{prefix}/track/", SITE + address])
                    journal = structured(f"{prefix}/track/", "BreadcrumbList")["itemListElement"][-1]
                    self.assertEqual(items[1]["name"], journal["name"])
                    self.assertTrue(items[2]["name"].strip())
                    if prefix:
                        self.assertNotRegex(" ".join(item["name"] for item in items), "[а-яё]")

    def test_no_page_links_to_the_old_addresses(self):
        for path in ROOT.rglob("*.html"):
            relative = path.relative_to(ROOT).as_posix()
            if relative.startswith(("next/", ".git/")):
                continue
            self.assertNotRegex(path.read_text(encoding="utf-8"), r'(href|src)="/next/', relative)

    def test_privacy_is_not_indexed_but_followed(self):
        for address in ("/privacy/", "/en/privacy/"):
            self.assertIn('<meta content="noindex, follow" name="robots"/>', head(address))


    def test_private_section_is_hidden_from_search_and_sends_no_referrer(self):
        for address in ("/terminal/", "/en/terminal/", "/terminal/options/", "/en/terminal/options/"):
            self.assertIn('<meta content="noindex, nofollow" name="robots"/>', head(address))
            self.assertIn('<meta content="no-referrer" name="referrer"/>', head(address))


class CheckoutPageTest(unittest.TestCase):
    def test_checkout_displays_local_payment_marks_with_accessible_names(self):
        for address, sbp, mir in (
            ("/terminal/", "Система быстрых платежей (СБП)", "Мир"),
            ("/en/terminal/", "Faster Payments System (SBP)", "Mir"),
        ):
            with self.subTest(address=address):
                form = re.search(r'<form [^>]*data-checkout-form[^>]*>(.*?)</form>', read(address), re.S)[1]
                logos = re.search(r'<div class="tm-pay-logos">(.*?)</div>', form, re.S)[1]
                for name, label in (("sbp", sbp), ("mir", mir), ("visa", "Visa"), ("mastercard", "Mastercard")):
                    asset = f"/terminal/payment-logos/{name}.svg"
                    self.assertIn(f'<img src="{asset}" alt="{label}"/>', logos)
                    self.assertTrue((ROOT / asset.lstrip("/")).is_file())


class SitemapTest(unittest.TestCase):
    def test_lists_exactly_the_indexed_pages(self):
        xml = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        expected = sorted(
            [SITE + prefix + ru for ru in INDEXED for prefix in ("", "/en")]
            + [SITE + ru for ru in INDEXED_RU_ONLY]
        )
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
