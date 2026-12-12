"""Collect one rolling Delta India snapshot per IST date. Python 3.10+."""
import csv
import json
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

URL = "https://api.india.delta.exchange/v2/stats"
FILE = Path(__file__).resolve().parent / "data" / "delta_india.csv"
IST = ZoneInfo("Asia/Kolkata")


def fetch():
    request = Request(URL, headers={"Accept": "application/json",
                                    "User-Agent": "DeltaVolumeTracker/1.0"})
    for delay in (0, 5, 20):
        time.sleep(delay)
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response, parse_float=Decimal)
        except (OSError, ValueError):
            if delay == 20:
                raise


def amount(group, key):
    value = Decimal(str(group[key]))
    if not value.is_finite() or value < 0:
        raise ValueError(f"Invalid {key}: {value}")
    return value


def ratio(x, y, offset=0):
    return round(x / y - offset, 8) if y else ""


def snapshot(payload, now):
    if payload.get("success") is not True:
        raise ValueError("Delta reported an unsuccessful request")
    stats = payload["result"]
    groups = {"total": stats, "futures": stats["futures"], "options": stats["options"]}
    day = {k: amount(v, "total_volume" if k == "total" else "last_24h_volume")
           for k, v in groups.items()}
    week = {k: amount(v, "last_7_days_volume") for k, v in groups.items()}
    adv = {k: v / 7 for k, v in week.items()}
    row = {"date_ist": now.date().isoformat(), "time_ist": now.strftime("%H:%M:%S"),
           "exchange": "Delta Exchange India"}
    for period, values in (("24h", day), ("7d", week), ("adv_7d", adv)):
        for name, value in values.items():
            row[f"{name}_{period}_usd"] = format(value, ".2f")
    for name in ("futures", "options"):
        row[f"{name}_share"] = ratio(day[name], day["total"])
    for name in groups:
        row[f"{name}_vs_adv_7d"] = ratio(day[name], adv[name], 1)
    return row


def save(row, path=FILE):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or not path.stat().st_size
    if not new:
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != list(row):
                raise ValueError("CSV headers differ. Check the existing file.")
            if any(r["date_ist"] == row["date_ist"] for r in reader):
                return False
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(row), lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerow(row)
    return True


if __name__ == "__main__":
    row = snapshot(fetch(), datetime.now(IST))
    print("Saved" if save(row) else "Already recorded", row["date_ist"])
