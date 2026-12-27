#!/usr/bin/env python3
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

import site_header
import sync_shell


class SyncShellTests(unittest.TestCase):
    def test_header_params_for_routes(self):
        home_ru = sync_shell.header_params_for("index.html")
        self.assertEqual(home_ru["lang"], "ru")
        self.assertEqual(home_ru["active"], "home")
        self.assertTrue(home_ru["home_intro"])
        self.assertIn("data-sb-theme", site_header.render_header(**home_ru))

        home_en = sync_shell.header_params_for("en/index.html")
        self.assertEqual(home_en["lang"], "en")
        self.assertEqual(home_en["ru_href"], "/")
        self.assertEqual(home_en["en_href"], "/en/")

        moex = sync_shell.header_params_for("ng-moex/index.html")
        self.assertEqual(moex["active"], "markets")
        self.assertEqual(moex["ru_href"], "/ng-moex/")
        self.assertEqual(moex["en_href"], "/en/")
        self.assertEqual(moex["current_path"], "/ng-moex/")

        method_en = sync_shell.header_params_for("en/methodology/index.html")
        self.assertEqual(method_en["lang"], "en")
        self.assertEqual(method_en["active"], "methodology")
        self.assertEqual(method_en["ru_href"], "/methodology/")
        self.assertEqual(method_en["en_href"], "/en/methodology/")

        offer_ru = sync_shell.header_params_for("offer/index.html")
        self.assertEqual(offer_ru["active"], "")
        self.assertEqual(offer_ru["en_href"], "/en/offer/")

    def test_footer_link_groups(self):
        for lang, prefix in (("ru", "/"), ("en", "/en/")):
            footer = ElementTree.fromstring(site_header.render_footer(lang))
            for group, paths in (("ft-links", ("", "track/", "methodology/", "terminal/")),
                                 ("ft-legal", ("about/", "offer/", "privacy/"))):
                links = footer.findall(f'nav/div[@class="{group}"]/a')
                self.assertEqual([link.get("href") for link in links], [prefix + path for path in paths])

    def test_music_is_shared_and_lazy(self):
        for page in ("index.html", "en/index.html", "terminal/index.html", "en/markets/ng/index.html", "404.html"):
            with self.subTest(page=page):
                header = site_header.render_header(**sync_shell.header_params_for(page))
                self.assertEqual(header.count("sb-music-btn"), 1)
                self.assertEqual(header.count('id="backgroundMusic"'), 1)
                self.assertIn('preload="none" data-src="/song.mp3"', header)
                self.assertNotIn(' src="/song.mp3"', header)
                self.assertIn('class="sb-icon-btn theme-toggle"', header)

    def test_sync_and_check_in_temp_tree(self):
        versions = {"/css/styles.css": 99, "/js/nav.js": 2}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "css").mkdir()
            (root / "js").mkdir()
            (root / "css" / "styles.css").write_text("body{}", encoding="utf-8")
            (root / "js" / "nav.js").write_text("", encoding="utf-8")

            (root / "methodology").mkdir()
            page = root / "methodology" / "index.html"
            page.write_text(
                '<!doctype html><head>'
                '<link href="/css/styles.css?v=1" rel="stylesheet"/>'
                '<script defer src="/js/nav.js?v=1"></script>'
                '</head><body><header class="site-bar" data-active="old">stale</header><main/><footer>old</footer></body>',
                encoding="utf-8",
            )
            # next/ redirect stubs must be ignored
            (root / "next").mkdir()
            stub = root / "next" / "index.html"
            stub.write_text('<link href="/css/styles.css?v=1"/>', encoding="utf-8")

            self.assertEqual(sync_shell.sync_all(root, check=True, versions=versions), 1)
            self.assertEqual(sync_shell.sync_all(root, check=False, versions=versions), 0)
            self.assertEqual(sync_shell.sync_all(root, check=True, versions=versions), 0)

            synced = page.read_text(encoding="utf-8")
            self.assertIn("/css/styles.css?v=99", synced)
            self.assertIn("/js/nav.js?v=2", synced)
            self.assertIn(site_header.render_header(**sync_shell.header_params_for("methodology/index.html")), synced)
            self.assertIn(site_header.render_footer("ru"), synced)
            self.assertEqual(stub.read_text(encoding="utf-8"), '<link href="/css/styles.css?v=1"/>')

    def test_unknown_versioned_asset_fails_check(self):
        versions = {"/css/styles.css": 1}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "css").mkdir()
            (root / "css" / "styles.css").write_text("", encoding="utf-8")
            (root / "index.html").write_text('<link href="/css/unregistered.css?v=3"/>', encoding="utf-8")
            self.assertEqual(sync_shell.sync_all(root, check=True, versions=versions), 1)

    def test_missing_asset_on_disk_fails(self):
        versions = {"/css/does-not-exist.css": 1}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(sync_shell.sync_all(Path(tmp), check=True, versions=versions), 1)

    def test_missing_header_or_footer_fails_but_exempt_page_passes(self):
        versions = {"/css/styles.css": 1}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "css").mkdir()
            (root / "css" / "styles.css").write_text("", encoding="utf-8")
            (root / "terminal" / "options").mkdir(parents=True)
            (root / "terminal" / "options" / "index.html").write_text(
                '<link href="/css/styles.css?v=1"/>', encoding="utf-8"
            )
            self.assertEqual(sync_shell.sync_all(root, check=True, versions=versions), 0)

            (root / "methodology").mkdir()
            (root / "methodology" / "index.html").write_text('<link href="/css/styles.css?v=1"/>', encoding="utf-8")
            self.assertEqual(sync_shell.sync_all(root, check=True, versions=versions), 1)

    def test_reordered_header_attributes_are_detected_and_synced(self):
        versions = {"/css/styles.css": 1}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "css").mkdir()
            (root / "css" / "styles.css").write_text("", encoding="utf-8")
            (root / "methodology").mkdir()
            page = root / "methodology" / "index.html"
            page.write_text(
                '<link href="/css/styles.css?v=1"/>'
                '<header data-active="methodology" class="site-bar">old</header>'
                '<footer>old</footer>',
                encoding="utf-8",
            )
            self.assertEqual(sync_shell.sync_all(root, check=True, versions=versions), 1)
            self.assertEqual(sync_shell.sync_all(root, check=False, versions=versions), 0)
            self.assertEqual(sync_shell.sync_all(root, check=True, versions=versions), 0)


if __name__ == "__main__":
    unittest.main()
