"""Build daily rolling 24h snapshots. Run from repository root with Python 3.12."""
import csv
from collections import defaultdict
from datetime import date, time, timedelta
from decimal import Decimal as D
from pathlib import Path

DATA = Path(__file__).resolve().parent / 'data'
HEADER = 'date_ist exchange futures_usd options_usd total_usd futures_share options_share time_ist window conversion_method options_basis coverage_status coverage_ratio rows_used rows_expected comparison_status'.split()
VENUES = ['Delta India', 'Deribit', 'BitDelta India']
METHODS = ['exchange_reported_usd','snapshot_index_estimate','internal_usd']
BASES = ['unverified','underlying_notional_estimate','unverified']


def amount(s):
    x = D(s)
    if not x.is_finite() or x < 0:
        raise ValueError(f'Invalid volume: {s}')
    return x


def read(folder, name, keys):
    path = folder / (name + '.csv')
    rows = defaultdict(dict)
    if not path.exists():
        return rows
    with path.open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            day = date.fromisoformat(r['date_ist'])
            t = time.fromisoformat(r['time_ist'])
            key = tuple(r[k] for k in keys)
            if t.tzinfo or key in rows[day] or not all(key):
                raise ValueError(f'{name} duplicate or invalid row {day} {key}')
            rows[day][key] = r
    return rows


def build(folder=DATA):
    keys = ['currency','currency_pair']
    delta = read(folder,'delta_india',[])
    internal = read(folder,'bitdelta_india',[])
    raw = read(folder,'deribit',keys)
    usd = read(folder,'deribit_usd',keys)
    dates = set(delta) | set(internal) | set(raw) | set(usd)
    if not dates:
        raise ValueError('No source rows found. Existing output left intact.')
    results = []
    day = min(dates)
    end = max(dates)
    while day <= end:
        for i, exchange in enumerate(VENUES):
            rows = [delta,raw,internal][i][day]
            stamps = {r['time_ist'] for r in rows.values()}
            if len(stamps)>1:
                raise ValueError(f'Multiple snapshots for {exchange} {day}')
            stamp = next(iter(stamps),'')
            basis = BASES[i]
            n = len(rows)
            used = 0
            status = 'missing'
            futures = options = D(0)
            if i == 1:
                prices = usd[day]
                for k,r in rows.items():
                    p = prices.get(k)
                    if not p or p['status']!='priced' or p['time_ist']!=stamp:
                        continue
                    idx = amount(p['index_usd'])
                    if not idx:
                        raise ValueError('Zero index price')
                    f,o = [amount(p[k+'_24h_est_usd']) for k in ('futures','options')]
                    if any(abs(amount(r[k+'_24h'])*idx-v)>D('0.005') for k,v in
                           [('futures',f),('options',o)]):
                        raise ValueError(f'Stale normalisation {day} {k}')
                    used += 1
                    futures += f
                    options += o
                if set(prices)-set(rows):
                    status = 'source_mismatch'
                elif n:
                    status = 'complete' if used == n else 'partial'
            elif n:
                r = rows[()]
                futures = amount(r['futures_24h_usd'])
                options = amount(r['options_24h_usd'])
                used = 1
                status = 'complete'
                if i == 0:
                    total = amount(r['total_24h_usd'])
                    if abs(total-futures-options)>D('0.02'):
                        status = 'total_mismatch'
                else:
                    basis = r['options_basis']
                    if basis not in ('premium','underlying_notional','unverified','no_options'):
                        raise ValueError('Check BitDelta options_basis')
                    if basis=='no_options' and options:
                        raise ValueError('Nonzero options with no_options')
            metrics = ['']*5
            comparison = 'incomplete'
            if status=='complete':
                metrics[:2] = [format(x,'.2f') for x in (futures,options)]
                if basis=='premium' or (i==2 and basis=='unverified'):
                    comparison = 'do_not_combine'
                else:
                    if i!=0:
                        total = futures + options
                    metrics[2] = format(total,'.2f')
                    if total:
                        metrics[3:] = [round(x/total,8) for x in (futures,options)]
                    comparison = ['verify_options_basis','estimated','internal'][i]
            results.append([day,exchange,*metrics,stamp,'rolling_24h',METHODS[i],basis,
                            status,round(D(used)/n,8) if n else '',used,n,comparison])
        day += timedelta(days=1)
    dest = folder/'master.csv'
    tmp = dest.with_suffix('.tmp')
    with tmp.open('w',newline='',encoding='utf-8') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow(HEADER)
        writer.writerows(results)
    tmp.replace(dest)
    print(f'Wrote {len(results)} rows through {end}')
    for row in results[-3:]:
        print(row[1],row[11],row[-1])


if __name__ == '__main__':
    build()
