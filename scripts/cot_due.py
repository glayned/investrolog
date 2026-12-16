"""Use the existing matrix syncs to catch CFTC releases without polling the API."""

import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from update_cot import INDEX_PATH, embedded_report_date
from update_matrix_cot import LAYER_PATH


def due(now, index=INDEX_PATH, layer=LAYER_PATH):
    local = now.astimezone(ZoneInfo("America/New_York"))
    # CFTC publishes at 15:30 ET. The timer runs at :45, :05 and :25 when layers change.
    if local.weekday() not in (2, 4) or not time(15, 40) <= local.time() < time(16, 40):
        return False
    # Monday's snapshot may move back to Friday on a US holiday.
    earliest = local.date() - timedelta(days=5 if local.weekday() == 2 else 3)
    try:
        strip_date = embedded_report_date(index.read_text(encoding="utf-8"))
        layer_date = date.fromisoformat(json.loads(layer.read_text(encoding="utf-8"))["report_date"])
    except (OSError, ValueError, KeyError, TypeError):
        return True
    return not strip_date or min(strip_date, layer_date) < earliest


if __name__ == "__main__":
    print("due=" + str(due(datetime.now(timezone.utc))).lower())
