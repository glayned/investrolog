import datetime as dt
import itertools
import json
import re
import tempfile
import unittest
from pathlib import Path

import build_market_pages as bmp

HEAD = (bmp.ROOT / "index.html").read_text(encoding="utf-8")
SNAPSHOT = json.loads((bmp.ROOT / "next" / "snapshot.json").read_text(encoding="utf-8"))
MATRIX_JS = (bmp.ROOT / "js" / "matrix.js").read_text(encoding="utf-8")
VOTING = [layer["id"] for layer in SNAPSHOT["layers"] if layer.get("votes") is True]


def market(signals, level=2):
    cells = {layer: {"signal": signal, "metric": {"ru": "м", "en": "m"}} for layer, signal in zip(VOTING, signals)}
    cells["moex"] = {"level": level, "metric": "p90"}
    cells["vol"] = {"level": level, "metric": "IV p90"}
    return {"cells": cells}


VOTES = {layer["id"]: layer.get("votes") is True for layer in SNAPSHOT["layers"]}


def days(*signal_sets):
    start = dt.date(2026, 11, 27)
    return [
        (start - dt.timedelta(days=n), {"NG": market(signals)}, VOTES)
        for n, signals in enumerate(signal_sets)
    ]


class ConsensusTest(unittest.TestCase):
    def test_rule_matches_the_matrix_page(self):
        self.assertIn(f"const MIN_ALIGNED = {bmp.MIN_ALIGNED};", MATRIX_JS)
        self.assertIn("aligned: lead >= MIN_ALIGNED && Math.min(bull, bear) === 0", MATRIX_JS)

    def test_every_combination_of_five_states(self):
        for states in itertools.product(("bull", "bear", "flat", "na"), repeat=5):
            c = bmp.consensus(list(states))
            bull, bear = states.count("bull"), states.count("bear")
            self.assertEqual(c["aligned"], max(bull, bear) >= 4 and min(bull, bear) == 0, states)
            self.assertEqual(c["total"], 5 - states.count("na"))
            self.assertEqual(c["dir"], "bull" if bull > bear else "bear" if bear > bull else "flat")


class CellTest(unittest.TestCase):
    def test_voting_cell(self):
        self.assertEqual(bmp.cell_state({"signal": 1}, True), ("bull", None))
        self.assertEqual(bmp.cell_state({"signal": -1}, True), ("bear", None))
        self.assertEqual(bmp.cell_state({"signal": 0}, True), ("flat", None))

    def test_context_cell(self):
        self.assertEqual(bmp.cell_state({"level": 2}, False), ("ctx", 2))
        self.assertEqual(bmp.cell_state({"signal": 1}, False), ("na", None))

    def test_malformed_cell_is_no_data(self):
        for raw in (None, [], "bull", {}, {"signal": 2}, {"signal": "1"}, {"signal": None}):
            self.assertEqual(bmp.cell_state(raw, True), ("na", None), raw)
        for raw in (None, {}, {"level": 3}, {"level": "2"}, {"level": None}):
            self.assertEqual(bmp.cell_state(raw, False), ("na", None), raw)


class LoadDaysTest(unittest.TestCase):
    def test_newest_first_and_bad_files_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = {"schema": 1, "layers": {"cot": {"votes": True}, "vol": {"votes": False}, "x": 1}, "markets": {"NG": {}}}
            (root / "2026-11-24.json").write_text(json.dumps(good))
            (root / "2026-11-26.json").write_text(json.dumps(good))
            (root / "2026-11-25.json").write_text("{not json")
            (root / "2026-11-23.json").write_text(json.dumps({"schema": 2, "markets": {}}))
            (root / "2026-13-40.json").write_text(json.dumps(good))
            (root / "index.json").write_text(json.dumps({"days": []}))
            loaded = bmp.load_days(root)
        self.assertEqual([day.isoformat() for day, _, _ in loaded], ["2026-11-26", "2026-11-24"])
        self.assertEqual(loaded[0][2], {"cot": True, "vol": False})


class BuildTest(unittest.TestCase):
    def build(self, *signal_sets):
        return bmp.build(SNAPSHOT, days(*signal_sets), HEAD)

    def test_a_page_for_every_market_and_language(self):
        pages = self.build((1, 1, 1, 1, 0))
        tickers = [i["id"].lower() for i in SNAPSHOT["instruments"]]
        expected = {f"markets/{t}/index.html" for t in tickers}
        expected |= {f"en/markets/{t}/index.html" for t in tickers}
        self.assertEqual(set(pages), expected)
        self.assertEqual(len(pages), 12)

    def test_pages_are_open_to_search_and_load_no_script(self):
        for path, page in self.build((1, 1, 1, 1, 0)).items():
            self.assertTrue("noindex" not in page, path)
            address = "/" + path[: -len("index.html")]
            self.assertTrue(f'<link href="https://investrolog.pro{address}" rel="canonical"/>' in page, path)
            # The inline theme switch, JSON-LD breadcrumb markup, deferred Umami, and unified nav
            self.assertEqual(page.count("<script"), 4, path)
            self.assertEqual(page.count('<script type="application/ld+json">'), 1, path)
            self.assertEqual(page.count('<script defer src="/js/umami-investrolog.js"></script>'), 1, path)
            self.assertEqual(page.count('<script defer src="/js/nav.js?v=1"></script>'), 1, path)
            self.assertNotIn("<script src", page, path)

    def test_languages(self):
        pages = self.build((1, 1, 1, 1, 0))
        ru, en = pages["markets/ng/index.html"], pages["en/markets/ng/index.html"]
        self.assertIn(' lang="ru" translate="no">\n<head>', ru)
        self.assertIn(' lang="en" translate="no">\n<head>', en)
        self.assertIn("Нат газ", ru)
        self.assertIn("Nat Gas", en)
        self.assertIn('href="/#access"', ru)
        self.assertIn('href="/en/#access"', en)
        self.assertIn('href="/en/markets/ng/"', ru)
        self.assertIn('href="/markets/ng/"', en)
        self.assertNotRegex(en, "[А-Яа-яЁё]")

    def test_rows_are_newest_first_and_mark_consensus(self):
        page = self.build((1, 1, 0, -1, 0), (1, 1, 1, 1, 0), (-1, -1, -1, -1, -1))["markets/ng/index.html"]
        dates = re.findall(r'<time class="cmx-ticker" datetime="([\d-]+)"', page)
        self.assertEqual(dates, ["2026-11-27", "2026-11-26", "2026-11-25"])
        rows = re.findall(r'<div class="cmx-row([^"]*)" role="row"><span class="cmx-static', page)
        self.assertEqual(rows, ["", " is-aligned", " is-aligned"])
        self.assertIn("<span>2/5</span>", page)
        self.assertIn("<span>5/5</span>", page)

    def test_values_of_a_day_open_without_a_script(self):
        pages = self.build((1, 1, 1, 1, 0))
        ru, en = pages["markets/ng/index.html"], pages["en/markets/ng/index.html"]
        self.assertIn('<details class="mh-values"><summary>значения слоёв<span', ru)
        self.assertIn("<span><b>MOEX</b> p90</span>", ru)
        self.assertIn('<details class="mh-values"><summary>layer values<span', en)
        self.assertNotIn("mh-values", pages["markets/gc/index.html"])

    def test_market_missing_from_a_day_is_no_data(self):
        page = self.build((1, 1, 1, 1, 1))["markets/gc/index.html"]
        self.assertEqual(page.count('data-s="na" role="cell"'), len(SNAPSHOT["layers"]))
        self.assertIn("<span>0/0</span>", page)

    def test_archive_text_is_escaped(self):
        archive = days((1, 1, 1, 1, 1))
        archive[0][1]["NG"]["cells"]["cot"]["metric"] = "<b>x</b>"
        page = bmp.build(SNAPSHOT, archive, HEAD)["markets/ng/index.html"]
        self.assertNotIn("<b>x</b>", page)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", page)

    def test_empty_archive_is_an_error(self):
        with self.assertRaises(ValueError):
            bmp.build(SNAPSHOT, [], HEAD)

    def test_history_is_capped(self):
        start = dt.date(2026, 11, 27)
        archive = [(start - dt.timedelta(days=n), {"NG": market((0, 0, 0, 0, 0))}, {}) for n in range(bmp.MAX_DAYS + 5)]
        page = bmp.build(SNAPSHOT, archive, HEAD)["markets/ng/index.html"]
        self.assertEqual(page.count('<time class="cmx-ticker"'), bmp.MAX_DAYS)
        first = start - dt.timedelta(days=bmp.MAX_DAYS + 4)
        self.assertIn(f"Архив ведётся с {first.day} ", page)

    def test_archived_consensus_and_votes_outlive_a_rule_change(self):
        archive = days((1, 1, 1, 0, 0))
        archive[0][1]["NG"]["consensus"] = {"bull": 3, "bear": 0, "lead": 3, "total": 3, "dir": "bull", "aligned": True}
        archive[0] = (*archive[0][:2], {**VOTES, VOTING[3]: False, VOTING[4]: False})
        page = bmp.build(SNAPSHOT, archive, HEAD)["markets/ng/index.html"]
        self.assertIn('<div class="cmx-row is-aligned" role="row">', page)
        self.assertIn("<span>3/3</span>", page)
        self.assertEqual(page.count("<i data-s="), 3)

    def test_malformed_archived_consensus_is_recomputed(self):
        archive = days((1, 1, 1, 1, 0))
        archive[0][1]["NG"]["consensus"] = {"lead": "9", "aligned": "yes"}
        self.assertIn("<span>4/5</span>", bmp.build(SNAPSHOT, archive, HEAD)["markets/ng/index.html"])

    def test_disclosure_names_its_day(self):
        page = self.build((1, 1, 1, 1, 0))["markets/ng/index.html"]
        self.assertIn('значения слоёв<span class="mh-sr">, 27 ноября 2026</span></summary>', page)

    def test_committed_pages_are_linked_from_the_matrix(self):
        self.assertIn("markets/${instrument.id.toLowerCase()}/", MATRIX_JS)


if __name__ == "__main__":
    unittest.main()
