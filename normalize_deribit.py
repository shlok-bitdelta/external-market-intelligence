"""Estimate underlying USD notional at historical snapshot prices. Python 3.12."""
import csv
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parent / "data"
IST = ZoneInfo("Asia/Kolkata")
API = "https://www.deribit.com/api/v2/public/get_index_chart_data"
KEY = ["date_ist", "time_ist", "currency", "currency_pair"]
FIELDS = [f"{k}_{p}" for p in ("24h","7d","30d")
          for k in ("futures","calls","puts","options")]
HEADER = KEY + ["status","price_time_utc","index_usd"] + [f+"_est_usd" for f in FIELDS]


def history(pair):
    for delay in (0, 3, 10):
        time.sleep(delay)
        try:
            with urlopen(f"{API}?index_name={pair}&range=1m", timeout=20) as response:
                body = json.load(response, parse_float=Decimal)
            if not body.get("result"):
                raise ValueError(str(body.get("error", "Empty price series")))
            return sorted((int(t), Decimal(str(p))) for t,p in body["result"]
                          if p is not None and Decimal(str(p)) > 0)
        except (OSError, ValueError):
            if delay == 10:
                raise


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(folder=DATA, fetch=history):
    raw = read(folder/"deribit.csv")
    if not raw:
        raise ValueError("Empty input CSV")
    output = folder/"deribit_usd.csv"
    key = lambda r: tuple(r[k] for k in KEY)
    saved = {key(r): r for r in read(output) if r["status"] == "priced"} if output.exists() else {}
    prices, results, seen = {}, [], set()
    failures = set()
    latest = max(r["date_ist"] for r in raw)
    for r in raw:
        if key(r) in seen:
            raise ValueError(f"Duplicate raw row: {key(r)}")
        seen.add(key(r))
        row = {k:r[k] for k in KEY}
        results.append(row)
        pair = r["currency_pair"].lower()
        if pair != r["currency"].lower()+"_usd" or not pair[:-4].isalnum():
            row["status"] = "review_units"
            continue
        if key(r) in saved:
            previous = saved[key(r)]
            stamp, price = previous["price_time_utc"], Decimal(previous["index_usd"])
        else:
            if pair not in prices:
                try:
                    prices[pair] = fetch(pair)
                except Exception as exc:
                    print(f"::warning::{pair} price lookup failed: {exc}")
                    prices[pair] = []
                    failures.add(pair)
            dt = datetime.fromisoformat(r["date_ist"]+"T"+r["time_ist"]).replace(tzinfo=IST)
            end = int(dt.timestamp()*1000)
            point = max(((t,p) for t,p in prices[pair] if end-7200000 <= t <= end), default=None)
            if not point:
                row["status"] = "lookup_failed" if pair in failures else "no_close_price"
                if r["date_ist"] == latest:
                    failures.add(pair)
                continue
            t,price = point
            stamp = datetime.fromtimestamp(t/1000, timezone.utc).isoformat()
        price = Decimal(str(price))
        if not price.is_finite() or price <= 0:
            raise ValueError("Invalid price")
        row.update(status="priced",price_time_utc=stamp,index_usd=price)
        for field in FIELDS:
            row[field+"_est_usd"] = format(Decimal(r[field])*price, ".2f")
    tmp = output.with_suffix(".tmp")
    with tmp.open("w",encoding="utf-8",newline="") as f:
        w = csv.DictWriter(f,fieldnames=HEADER,lineterminator="\n")
        w.writeheader()
        w.writerows(results)
    tmp.replace(output)
    count = sum(r["status"]=="priced" for r in results)
    print(f"Priced {count}/{len(results)} rows. Check status before aggregation.")
    if failures or not any(r["status"]=="priced" and r["date_ist"]==latest for r in results):
        raise RuntimeError(f"Check missing prices: {sorted(failures)}")


if __name__ == "__main__":
    main()
