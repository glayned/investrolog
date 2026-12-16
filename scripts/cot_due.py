"""Use the existing matrix syncs to catch CFTC releases without polling the API."""

import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from update_cot import INDEX_PATH, embedded_report_date
from update_matrix_cot import CONTRACTS, LAYER_PATH


def due(now, index=INDEX_PATH, layer=LAYER_PATH, *, backup=False):
    """Return independent refresh flags for the F+O strip and futures-only matrix."""
    local = now.astimezone(ZoneInfo("America/New_York"))
    # CFTC publishes at 15:30 ET. The timer runs at :45, :05 and :25 when layers change.
    if not backup and (local.weekday() not in (2, 4) or not time(15, 40) <= local.time() < time(16, 40)):
        return False, False
    # GitHub can start a backup hours late, including on the next calendar day.
    day = local.date() if local.time() >= time(15, 30) else local.date() - timedelta(days=1)
    release = max(day - timedelta(days=(day.weekday() - weekday) % 7) for weekday in (2, 4))
    # Monday's snapshot may move back to Friday on a US holiday.
    earliest = release - timedelta(days=5 if release.weekday() == 2 else 3)
    try:
        strip_date = embedded_report_date(index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        strip_date = None
    try:
        data = json.loads(layer.read_text(encoding="utf-8"))
        layer_date = date.fromisoformat(data["report_date"])
        matrix_due = layer_date < earliest or any(symbol not in data["cells"] for symbol in CONTRACTS)
    except (OSError, ValueError, KeyError, TypeError):
        matrix_due = True
    strip_due = strip_date is None or strip_date < earliest
    return strip_due, matrix_due


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--backup", action="store_true")
    args = parser.parse_args()
    strip, matrix = due(datetime.now(timezone.utc), backup=args.backup)
    print("strip=" + str(strip).lower())
    print("matrix=" + str(matrix).lower())
