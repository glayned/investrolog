#!/usr/bin/env python3
"""Build the COT layer of the consensus matrix (next/layers/cot.json) from CFTC data.

A market that cannot be computed is left out of the layer and renders as
"no data" on the page, so one bad contract never blocks the others.
"""

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from update_cot import contract_history, fetch_rows, percentile_rank


LAYER_PATH = Path(__file__).resolve().parents[1] / "next" / "layers" / "cot.json"
# Same reading as cot_terminal: crowded speculative positioning is a contrarian signal.
# Keep the existing expiry for holidays and interruptions in publication.
MAX_AGE_DAYS = 21
CROWDED_SHORT_MAX = 20
CROWDED_LONG_MIN = 80
REPORTS = {
    "disaggregated": {
        "url": "https://publicreporting.cftc.gov/resource/72hh-3qpy.json",
        "long": "m_money_positions_long_all",
        "short": "m_money_positions_short_all",
        "group": {"ru": "управляющих", "en": "Managed money"},
    },
    "tff": {
        "url": "https://publicreporting.cftc.gov/resource/gpe5-46if.json",
        "long": "lev_money_positions_long",
        "short": "lev_money_positions_short",
        "group": {"ru": "хедж-фондов", "en": "Leveraged funds"},
    },
}
CONTRACTS = {
    "NG": ("023651", "disaggregated"),
    "CL": ("067651", "disaggregated"),
    "GC": ("088691", "disaggregated"),
    "SI": ("084691", "disaggregated"),
    "CC": ("073732", "disaggregated"),
    "KC": ("083731", "disaggregated"),
}


def build_cell(percentile, group):
    if percentile <= CROWDED_SHORT_MAX:
        signal = 1
        note = {
            "ru": (f"Нетто-позиция {group['ru']} у нижней границы пятилетнего диапазона: "
                   "шорты перегружены, это аргумент в пользу отскока."),
            "en": (f"{group['en']} net position is near the bottom of its five-year range: "
                   "shorts are crowded, which argues for a rebound."),
        }
    elif percentile >= CROWDED_LONG_MIN:
        signal = -1
        note = {
            "ru": (f"Нетто-позиция {group['ru']} у верхней границы пятилетнего диапазона: "
                   "лонги перегружены, это аргумент в пользу разворота вниз."),
            "en": (f"{group['en']} net position is near the top of its five-year range: "
                   "longs are crowded, which argues for a reversal down."),
        }
    else:
        signal = 0
        note = {
            "ru": f"Нетто-позиция {group['ru']} внутри пятилетнего диапазона, перекоса нет.",
            "en": f"{group['en']} net position is inside its five-year range, no skew.",
        }
    return {"signal": signal, "metric": f"p{percentile}", "note": note}


def build_layer(today):
    computed = {}
    rows = {}
    for kind, report in REPORTS.items():
        codes = [code for code, report_type in CONTRACTS.values() if report_type == kind]
        if codes:
            rows[kind] = fetch_rows(today, report["url"], codes, report["long"], report["short"])
    for symbol, (code, report_type) in CONTRACTS.items():
        report = REPORTS[report_type]
        try:
            history = contract_history(rows[report_type], code, today, report["long"], report["short"])
        except Exception as error:  # one contract must not block the rest
            print(f"{symbol}: skipped ({error})")
            continue
        percentile = percentile_rank([position for _, position in history])
        computed[symbol] = (history[0][0], build_cell(percentile, report["group"]))

    if not computed:
        raise RuntimeError("No COT contract could be computed")
    report_date = Counter(day for day, _ in computed.values()).most_common(1)[0][0]
    cells = {}
    for symbol, (day, cell) in computed.items():
        if day == report_date:
            cells[symbol] = cell
        else:
            print(f"{symbol}: skipped (report {day}, expected {report_date})")
    return {
        "schema": 1,
        "layer": "cot",
        "source": "CFTC",
        "report_date": report_date.isoformat(),
        "valid_until": (report_date + timedelta(days=MAX_AGE_DAYS)).isoformat(),
        "cells": cells,
    }


def main():
    layer = build_layer(datetime.now(timezone.utc).date())
    if LAYER_PATH.exists():
        current = json.loads(LAYER_PATH.read_text(encoding="utf-8"))
        if layer["report_date"] < current["report_date"]:
            raise ValueError("Refusing to roll the COT layer back to an older report")
        if layer["report_date"] == current["report_date"]:
            layer["cells"] = {**current["cells"], **layer["cells"]}
    payload = json.dumps(layer, ensure_ascii=False, indent=2) + "\n"
    LAYER_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not LAYER_PATH.exists() or LAYER_PATH.read_text(encoding="utf-8") != payload:
        LAYER_PATH.write_text(payload, encoding="utf-8")
    values = " · ".join(f"{symbol} {cell['metric']}" for symbol, cell in layer["cells"].items())
    print(f"COT layer {layer['report_date']}: {values}")


if __name__ == "__main__":
    main()
