import datetime as dt
import json
import re
import unittest

import build_market_pages as bmp
import build_track as bt

HEAD = (bmp.ROOT / "index.html").read_text(encoding="utf-8")
SNAPSHOT = json.loads((bmp.ROOT / "next" / "snapshot.json").read_text(encoding="utf-8"))
VOTING = [layer["id"] for layer in SNAPSHOT["layers"] if layer.get("votes") is True]
VOTES = {layer["id"]: layer.get("votes") is True for layer in SNAPSHOT["layers"]}
BULL, BEAR, NONE = (1, 1, 1, 1, 0), (-1, -1, -1, -1, 0), (1, 1, -1, 0, 0)
START = dt.date(2026, 11, 2)  # a Monday


def weekday(n):
    """The n-th weekday from START."""
    return START + dt.timedelta(days=n + 2 * (n // 5))


def market(signals):
    return {"cells": {layer: {"signal": signal} for layer, signal in zip(VOTING, signals)}}


def archive(**markets):
    """Days oldest first, one entry of signals per day and market, plus the unfinished day the journal drops."""
    length = len(next(iter(markets.values())))
    days = [
        (weekday(n), {ticker: market(signals[n]) for ticker, signals in markets.items()}, VOTES)
        for n in range(length)
    ]
    return days + [(weekday(length), {ticker: market(BULL) for ticker in markets}, VOTES)]


def episodes(days, tickers=("NG",)):
    return bt.find_episodes(bt.finished(days), tickers, lambda votes: VOTING)


def sessions(*changes, start=1):
    return {weekday(start + n).isoformat(): change for n, change in enumerate(changes)}


def traded(*changes, start=1):
    """Sessions after a start day on which the market traded too."""
    return {weekday(start - 1).isoformat(): 0.0, **sessions(*changes, start=start)}


class EpisodeTest(unittest.TestCase):
    def test_consecutive_days_are_one_episode_from_the_first_day(self):
        found = episodes(archive(NG=[NONE, BULL, BULL, BULL, NONE]))
        self.assertEqual([(e["start"], e["dir"], e["held"], e["live"]) for e in found], [(weekday(1), "bull", 3, False)])

    def test_a_break_or_a_change_of_side_opens_a_new_episode(self):
        found = episodes(archive(NG=[BULL, NONE, BULL, BEAR, BEAR]))
        self.assertEqual(
            [(e["start"], e["dir"], e["held"]) for e in found],
            [(weekday(0), "bull", 1), (weekday(2), "bull", 1), (weekday(3), "bear", 2)],
        )
        self.assertTrue(found[-1]["live"])

    def test_the_unfinished_last_day_opens_no_episode(self):
        self.assertEqual(episodes(archive(NG=[NONE, NONE])), [])

    def test_the_stored_consensus_wins_over_the_cells(self):
        days = archive(NG=[BULL])
        days[0][1]["NG"]["consensus"] = {"bull": 3, "bear": 0, "lead": 3, "total": 5, "dir": "bull", "aligned": False}
        self.assertEqual(episodes(days), [])


class OutcomeTest(unittest.TestCase):
    def episode(self, side="bull"):
        return {"start": weekday(0), "ticker": "NG", "dir": side}

    def test_one_day_is_the_next_session_and_ignores_the_start_day(self):
        moves = {weekday(0).isoformat(): 9.0, **sessions(0.39, -2.0)}
        self.assertEqual(bt.outcome(self.episode(), moves, 1), ("done", 0.39))
        self.assertEqual(bt.outcome(self.episode("bear"), moves, 1), ("done", -0.39))

    def test_five_days_compound(self):
        moves = {weekday(0).isoformat(): 0.0, **sessions(1.0, 1.0, -2.0, 0.5, 3.0, 50.0)}
        expected = round((1.01 * 1.01 * 0.98 * 1.005 * 1.03 - 1) * 100, 2)
        self.assertEqual(bt.outcome(self.episode(), moves, 5), ("done", expected))
        self.assertEqual(bt.outcome(self.episode("bear"), moves, 5), ("done", -expected))

    def test_waits_until_the_window_is_full(self):
        self.assertEqual(bt.outcome(self.episode(), traded(1.0, 1.0, 1.0), 5), ("wait", 3))
        self.assertEqual(bt.outcome(self.episode(), {}, 1), ("wait", 0))

    def test_a_session_without_a_change_voids_the_result(self):
        self.assertEqual(bt.outcome(self.episode(), traded(1.0, None, 1.0, 1.0, 1.0), 5), ("void", None))
        self.assertEqual(bt.outcome(self.episode(), traded(1.0, None), 1), ("done", 1.0))

    def test_sessions_follow_the_market_calendar_not_the_archive(self):
        # A holiday: the market has no session on the next weekday
        moves = {weekday(0).isoformat(): 0.0, weekday(2).isoformat(): -0.5}
        self.assertEqual(bt.outcome(self.episode(), moves, 1), ("done", -0.5))

    def test_a_signal_on_a_market_holiday_counts_from_the_next_close(self):
        # No session on the start day: the first later change began before the signal and is skipped
        moves = sessions(7.0, 0.4)
        self.assertEqual(bt.outcome(self.episode(), moves, 1), ("done", 0.4))
        self.assertEqual(bt.outcome(self.episode(), sessions(7.0), 1), ("wait", 0))


class SummaryTest(unittest.TestCase):
    def test_no_rate_below_the_threshold(self):
        stats = bt.summary([("done", 1.0)] * 20 + [("done", -1.0)] * 9 + [("wait", 2), ("void", None)])
        self.assertEqual(stats, {"done": 29, "hits": 20, "wait": 1})

    def test_rate_interval_and_mean_from_the_threshold(self):
        stats = bt.summary([("done", 2.0)] * 18 + [("done", -1.0)] * 12)
        self.assertEqual((stats["rate"], stats["low"], stats["high"], stats["mean"]), (60, 42, 75, 0.8))

    def test_a_flat_result_is_not_a_hit(self):
        self.assertEqual(bt.summary([("done", 0.0)])["hits"], 0)

    def test_interval_has_a_width_at_the_extremes_and_stays_in_range(self):
        hit, miss = bt.summary([("done", 1.0)] * 30), bt.summary([("done", -1.0)] * 30)
        self.assertEqual((hit["low"], hit["high"]), (89, 100))
        self.assertEqual((miss["low"], miss["high"]), (0, 11))

    def test_interval_narrows_with_more_episodes(self):
        widths = []
        for n in (15, 25, 50):
            stats = bt.summary([("done", 1.0), ("done", -1.0)] * n)
            widths.append(stats["high"] - stats["low"])
        self.assertEqual(widths, sorted(widths, reverse=True))
        self.assertEqual(widths[-1], 20)


class PagesTest(unittest.TestCase):
    def build(self, days, moves, pending=None):
        return bt.build(SNAPSHOT, days, {"unit": "percent", "cells": moves, "pending": pending or {}}, HEAD)

    def test_ng_results_wait_for_the_first_and_fifth_closes(self):
        days = archive(NG=[BULL, NONE])
        moves = {"NG": traded(-0.78)}
        pages = self.build(days, moves, {"NG": [weekday(1).isoformat()]})
        self.assertIn("ждём · 0 из 1", pages["track/index.html"])
        self.assertIn("pending · 0 of 1", pages["en/track/index.html"])
        self.assertNotIn("0,78%", pages["track/index.html"])
        moves = {"NG": traded(1.14, 8.94, -0.08, -0.81, -1.47)}
        ru = self.build(days, moves, {"NG": [weekday(5).isoformat()]})["track/index.html"]
        self.assertIn("+1,14%", ru)
        self.assertIn("ждём · 4 из 5", ru)
        self.assertNotIn("+7,60%", ru)
        moves["NG"][weekday(5).isoformat()] = -2.21
        self.assertIn("+6,79%", self.build(days, moves)["track/index.html"])

    def test_held_session_is_not_replaced_by_a_later_one(self):
        moves = {"unit": "percent", "cells": {"NG": traded(-0.78), "CL": traded(1, 2, 3, 4, 5, 6)}}
        episode = episodes(archive(NG=[BULL]))[0]
        self.assertEqual(bt.outcome(episode, bt.journal_moves(moves)["NG"], 1), ("wait", 0))
        moves["pending"] = {"CL": [weekday(2).isoformat()]}
        result = bt.outcome(episode, bt.journal_moves(moves)["CL"], 5)
        self.assertEqual(result, ("wait", 1))
        self.assertEqual(bt.summary([result]), {"done": 0, "hits": 0, "wait": 1})

    def test_journal_lists_episodes_and_hides_the_rate(self):
        pages = self.build(archive(NG=[NONE, BULL, BULL, NONE]), {"NG": traded(0.39, -1.0, start=2)})
        ru, en = pages["track/index.html"], pages["en/track/index.html"]
        self.assertIn("+0,39%", ru)
        self.assertIn("+0.39%", en)
        self.assertIn("ждём · 2 из 5", ru)
        self.assertIn("pending · 2 of 5", en)
        self.assertIn(f'href="/track/{weekday(1).isoformat()}/"', ru)
        self.assertNotRegex(ru, r"\d+% <small>")
        self.assertIn('class="tk-wait"', ru)
        self.assertEqual(set(pages), {
            f"{base}{day}index.html"
            for base in ("track/", "en/track/")
            for day in ("", *(f"{weekday(n).isoformat()}/" for n in range(4)))
        })

    def test_journal_note_explains_sessions_and_contract_rolls(self):
        pages = self.build(archive(NG=[BULL, NONE]), {"NG": sessions(1.5)})
        self.assertRegex(pages["track/index.html"], r'<p class="mh-note">[^<]*1 и 5 торговых сессий рынка; '
                         r'праздники пропускаем\.[^<]*по самому торгуемому контракту без скачка при его смене'
                         r'[^<]*от непрерывного графика\.')
        self.assertRegex(pages["en/track/index.html"], r'<p class="mh-note">[^<]*1 and 5 trading sessions '
                         r'[^<]*skipping holidays\.[^<]*most traded contract and exclude roll gaps'
                         r'[^<]*from a continuous futures chart\.')

    def test_rate_appears_with_thirty_results(self):
        # 30 one-day episodes of one market, every second day; each next session goes with the signal
        signals = [BULL if n % 2 == 0 else NONE for n in range(70)]
        moves = {"NG": {weekday(n).isoformat(): 1.0 for n in range(80)}}
        ru = self.build(archive(NG=signals), moves)["track/index.html"]
        self.assertIn('100% <small>90–100%</small>', ru)
        self.assertNotIn('class="tk-wait"', ru)
        self.assertIn("средний ход в сторону сигнала", ru)

    def test_history_is_never_cut_off(self):
        length = bmp.MAX_DAYS + 40
        pages = self.build(archive(NG=[BULL] * 3 + [NONE] * (length - 3)), {})
        self.assertIn(f"track/{weekday(0).isoformat()}/index.html", pages)
        self.assertIn(f'href="/track/{weekday(0).isoformat()}/"', pages["track/index.html"])
        self.assertIn(f'<span class="tk-num">{length}</span>', pages["track/index.html"])

    def test_day_page_shows_the_matrix_of_that_day_and_is_not_indexed(self):
        pages = self.build(archive(NG=[BULL, NONE], CL=[NONE, BEAR]), {})
        page = pages[f"track/{weekday(0).isoformat()}/index.html"]
        self.assertIn('<meta content="noindex, follow" name="robots"/>', page)
        self.assertEqual(len(re.findall(r'class="cmx-row is-aligned"', page)), 1)
        self.assertIn('href="/markets/ng/">NG</a>', page)
        self.assertIn('rel="next"', page)
        self.assertNotIn('rel="prev"', page)

    def test_no_private_values_reach_the_journal(self):
        pages = self.build(archive(NG=[BULL, NONE]), {"NG": sessions(1.5)})
        for path in ("track/index.html", "en/track/index.html"):
            body = pages[path].split("<main", 1)[1]
            self.assertNotRegex(body, r"(?i)strike|gamma|max pain|open interest|settle")

    def test_an_archive_with_one_day_has_no_finished_day(self):
        with self.assertRaises(ValueError):
            self.build(archive(NG=[])[:1], {})


if __name__ == "__main__":
    unittest.main()
