"""Daily Deribit derivatives snapshot. Native units per currency pair."""
import csv
import json
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

URL = "https://www.deribit.com/api/v2/public/get_trade_volumes?extended=true"
FILE = Path(__file__).resolve().parent / "data" / "deribit.csv"


def fetch():
    for delay in (0, 5, 20):
        time.sleep(delay)
        try:
            with urlopen(Request(URL, headers={"Accept": "application/json"}),
                         timeout=30) as response:
                return json.load(response, parse_float=Decimal)
        except (OSError, ValueError):
            if delay == 20:
                raise


def volume(item, key):
    value = Decimal(str(item[key]))
    if not value.is_finite() or value < 0:
        raise ValueError(f"Invalid {key} for {item['currency']}")
    return value


def snapshots(payload, now):
    items = payload.get("result")
    if payload.get("error") or not isinstance(items, list) or not items:
        raise ValueError(f"Invalid Deribit response: {payload.get('error')}")
    rows = []
    for item in items:
        row = dict(date_ist=now.date().isoformat(), time_ist=now.strftime("%H:%M:%S"),
                   exchange="Deribit", currency=item["currency"],
                   currency_pair=item.get("currency_pair") or item["currency"])
        for period, suffix in (("24h", ""), ("7d", "_7d"), ("30d", "_30d")):
            for kind in ("futures", "calls", "puts"):
                row[f"{kind}_{period}"] = volume(item, kind + "_volume" + suffix)
            row[f"options_{period}"] = row[f"calls_{period}"] + row[f"puts_{period}"]
        if not any(row[f"{k}_{p}"] for k in ("options", "futures")
                   for p in ("24h", "7d", "30d")):
            continue
        row["put_call_ratio_24h"] = (round(row["puts_24h"] / row["calls_24h"], 8)
                                     if row["calls_24h"] else "")
        for kind in ("futures", "options"):
            for days in (7, 30):
                avg = row[f"{kind}_{days}d"] / days
                row[f"{kind}_adv_{days}d"] = round(avg, 10)
                if days == 7:
                    row[f"{kind}_vs_adv_7d"] = round(row[kind+"_24h"] / avg - 1, 8) if avg else ""
        rows.append(row)
    if not rows:
        raise ValueError("No active derivatives returned")
    return rows


def save(rows, path=FILE):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or not path.stat().st_size
    if not new:
        with path.open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != list(rows[0]):
                raise ValueError("Unexpected CSV header")
            if any(r["date_ist"] == rows[0]["date_ist"] for r in reader):
                return 0
    with path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerows(rows)
    return len(rows)


if __name__ == "__main__":
    rows = snapshots(fetch(), datetime.now(ZoneInfo("Asia/Kolkata")))
    print(f"Saved {save(rows)} rows for {rows[0]['date_ist']} (0 if already recorded)")
