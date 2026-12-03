"""Invoices -> continuous consumption timeline, gaps and yearly totals."""
import re
from collections import defaultdict
from datetime import date, timedelta

ONE_DAY = timedelta(days=1)
METER_TOLERANCE_M3 = 0.5

# Internal field names come from gas: for electricity and water the *_m3 fields hold the meter register (kWh, m³)
# and the "kwh" fields hold the consumption in the commodity's unit `u`; conversion factors are 1.
# u = consumption unit, U = unit for totals, k = U / u, dp = decimals for per-day values.
LABELS = {
    'plyn': {'name': 'Plyn', 'folder': 'plyn', 'title': 'Spotřeba plynu', 'meter': 'plynoměr', 'meter_gen': 'plynoměru',
             'unit': 'm³', 'u': 'kWh', 'U': 'MWh', 'k': 1000, 'dp': 1, 'for': 'za plyn', 'price_range': (0.5, 20),
             'portal': 'portál distributora GasNet', 'example': 'datum;plynomer;stav_m3<br>15.6.2021;12345678;19012<br>15.6.2021;87654321;0',
             'check': 'stavy plynoměru, m³ × koeficient × spalné teplo = kWh', 'place_id': 'EIC'},
    'elektrina': {'name': 'Elektřina', 'folder': 'el', 'title': 'Spotřeba elektřiny', 'meter': 'elektroměr', 'meter_gen': 'elektroměru',
                  'unit': 'kWh', 'u': 'kWh', 'U': 'MWh', 'k': 1000, 'dp': 1, 'for': 'za elektřinu', 'price_range': (0.5, 20),
                  'portal': 'portál distributora (ČEZ Distribuce, EG.D, PRE)',
                  'example': 'datum;elektromer;stav_kwh<br>15.6.2023;11223344;30123<br>15.6.2023;5566778899;0',
                  'check': 'konečný − počáteční stav elektroměru = kWh, tarify VT a NT sečtené', 'place_id': 'EAN'},
    'voda': {'name': 'Voda', 'folder': 'voda', 'title': 'Spotřeba vody', 'meter': 'vodoměr', 'meter_gen': 'vodoměru',
             'unit': 'm³', 'u': 'm³', 'U': 'm³', 'k': 1, 'dp': 2, 'for': 'za vodu', 'price_range': (20, 400),
             'portal': 'zákaznický portál vodárny', 'example': 'datum;vodomer;stav_m3<br>15.6.2024;99887766;505',
             'check': 'konečný − počáteční stav vodoměru = m³', 'place_id': 'číslo odběru'},
}
GAS = LABELS['plyn']


def to_date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def close(a, b, rel=0.01, abs_=1.0):
    return abs(a - b) <= max(abs_, rel * max(abs(a), abs(b)))


def fix_billing_period(inv, L=GAS):
    """When the summary period is missing or reversed, take it from the meter rows, which the model reads more reliably."""
    starts = [to_date(r.get('start')) for r in inv.get('readings') or []]
    ends = [to_date(r.get('end')) for r in inv.get('readings') or []]
    if not starts or None in starts or None in ends:
        return inv
    start, end = to_date(inv.get('billing_start')), to_date(inv.get('billing_end'))
    if not start or not end or start > end:
        inv['billing_start'], inv['billing_end'] = min(starts).isoformat(), max(ends).isoformat()
        inv.setdefault('fixes', []).append(f'Období faktury dopočítáno z řádků stavů {L["meter_gen"]}.')
    return inv


def fix_total(inv, L=None):
    """A total off by exactly 1000× is an MWh/kWh slip of the model; the rows are read more reliably."""
    rows = [r.get('kwh') for r in inv.get('readings') or []]
    total = inv.get('total_kwh')
    if rows and total and None not in rows:
        summed = sum(rows)
        if summed and any(close(total, summed * k, rel=0.01, abs_=0) for k in (1000, 0.001)):
            inv['total_kwh'] = summed
            inv.setdefault('fixes', []).append('Celková spotřeba opravena podle součtu řádků (záměna MWh a kWh).')
    # A unit price above the plausible range that fits it divided by 100 is a dropped decimal comma ("298,00" read as 29800).
    low, high = (L or GAS)['price_range']
    cost, kwh = inv.get('total_cost_czk'), inv.get('total_kwh')
    if cost and kwh and cost / kwh > high and low <= cost / 100 / kwh <= high:
        inv['total_cost_czk'] = cost / 100
        inv.setdefault('fixes', []).append('Cena opravena: ztracená desetinná čárka.')
    return inv


def validate(inv, L=GAS):
    """Arithmetic checks on what the model extracted. Returns warnings in Czech."""
    warnings = []
    readings = inv.get('readings') or []
    if not readings:
        warnings.append(f'Faktura nemá tabulku stavů {L["meter_gen"]}, použito jen celkové období a kWh.')
    for r in readings:
        label = f'{r.get("start")} – {r.get("end")}'
        s, e, v = r.get('meter_start_m3'), r.get('meter_end_m3'), r.get('volume_m3')
        if None not in (s, e, v) and not close(e - s, v, abs_=0.5, rel=0):
            warnings.append(f'{label}: konečný − počáteční stav ({e} − {s}) ≠ rozdíl {v} {L["unit"]}.')
        coef, cv, kwh = r.get('volume_coef'), r.get('calorific_value'), r.get('kwh')
        if L is GAS and None not in (v, coef, cv, kwh) and not close(v * coef * cv, kwh):
            warnings.append(f'{label}: {v} m³ × {coef} × {cv} = {v * coef * cv:.2f} kWh, faktura uvádí {kwh}.')
        if to_date(r.get('start')) and to_date(r.get('end')) and to_date(r['start']) > to_date(r['end']):
            warnings.append(f'{label}: začátek je po konci.')
    total = inv.get('total_kwh')
    if readings and total and all(r.get('kwh') is not None for r in readings):
        summed = sum(r['kwh'] for r in readings)
        if not close(summed, total):
            warnings.append(f'Součet řádků {summed:.2f} kWh ≠ celková spotřeba {total} kWh.')
    return warnings


def _periods(inv):
    readings = inv.get('readings') or []
    if not readings:
        readings = [{'start': inv.get('billing_start'), 'end': inv.get('billing_end'), 'kwh': inv.get('total_kwh')}]
    out = []
    for r in readings:
        start, end = to_date(r.get('start')), to_date(r.get('end'))
        if not start or not end or r.get('kwh') is None:
            continue
        out.append({
            'start': start, 'end': end, 'kwh': r['kwh'], 'm3': r.get('volume_m3'),
            'meter': r.get('meter_number'), 'meter_start': r.get('meter_start_m3'), 'meter_end': r.get('meter_end_m3'),
            'reading_type': r.get('reading_type') or 'unknown',
            'supplier': inv.get('supplier'), 'invoice_number': inv.get('invoice_number'),
            'issue_date': to_date(inv.get('issue_date')) or date.min, 'source': inv['source'],
            'label': inv.get('invoice_number') or inv['source_name'],
        })
    return out


def _kwh_per_m3(p):
    if p.get('m3'):
        return p['kwh'] / p['m3']
    return None


def seasonal_profile(periods):
    """Average kWh per day for each calendar month, from billed rows of at most 45 days (monthly detail)."""
    acc = defaultdict(lambda: [0.0, 0])
    for p in periods:
        days = (p['end'] - p['start']).days + 1
        if days > 45:
            continue
        day = p['start']
        while day <= p['end']:
            acc[day.month][0] += p['kwh'] / days
            acc[day.month][1] += 1
            day += ONE_DAY
    return {month: total / count for month, (total, count) in acc.items()}


def _month_chunks(start, end):
    while start <= end:
        next_month = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        chunk_end = min(end, next_month - ONE_DAY)
        yield start, chunk_end
        start = chunk_end + ONE_DAY


def _seasonal_segments(start, end, profile, avg_per_day, L=GAS):
    if start > end:
        return []
    chunks = list(_month_chunks(start, end))
    if any(s.month not in profile for s, _ in chunks):
        days = (end - start).days + 1
        if avg_per_day:
            return [{'kind': 'gap', 'method': 'average', 'start': start, 'end': end, 'days': days, 'kwh': avg_per_day * days,
                     'note': 'Odhad podle průměrné denní spotřeby ze všech faktur.'}]
        return [{'kind': 'gap', 'method': 'unknown', 'start': start, 'end': end, 'days': days, 'kwh': None,
                 'note': f'Spotřeba neznámá, chybí stavy {L["meter_gen"]} i data pro odhad.'}]
    out = []
    for s, e in chunks:
        days = (e - s).days + 1
        out.append({'kind': 'gap', 'method': 'seasonal', 'start': s, 'end': e, 'days': days, 'kwh': profile[s.month] * days,
                    'note': 'Odhad podle průměru stejného měsíce v ostatních letech.'})
    return out


def fill_gap(prev, nxt, start, end, manual, profile, avg_per_day=None, L=GAS):
    """Split a gap into what the meters measured and what has to be estimated from the seasonal profile.

    A reading dated D is the meter state at the end of day D, like the end reading of an invoice.
    """
    delta = None
    if prev['meter_end'] is not None and nxt['meter_start'] is not None:
        delta = nxt['meter_start'] - prev['meter_end']
    meter_changed = bool(prev['meter'] and nxt['meter'] and prev['meter'] != nxt['meter']) or (delta is not None and delta < -METER_TOLERANCE_M3)
    factor_prev = _kwh_per_m3(prev) or _kwh_per_m3(nxt)
    factor_next = _kwh_per_m3(nxt) or _kwh_per_m3(prev)
    segs = []

    def measured(s, e, m3, factor, note):
        segs.append({'kind': 'gap', 'method': 'meter', 'start': s, 'end': e, 'days': (e - s).days + 1, 'm3': m3,
                     'kwh': m3 * factor if factor else None, 'note': note})

    if not meter_changed and delta is not None and delta >= 0:
        measured(start, end, delta, (factor_prev + factor_next) / 2 if factor_prev else None,
                 f'Podle {L["meter_gen"]} {prev["meter_end"]:g} → {nxt["meter_start"]:g} {L["unit"]}.')
    else:
        window = [r for r in manual if start - ONE_DAY <= r['date'] <= end]
        new_meter = nxt['meter']
        old = [r for r in window if r['meter'] != new_meter] if meter_changed else []
        new = [r for r in window if r['meter'] == new_meter] if meter_changed and new_meter else []
        middle_start, middle_end = start, end
        if old and prev['meter_end'] is not None:
            last = max(old, key=lambda r: r['date'])
            if last['date'] >= start:
                measured(start, last['date'], last['m3'] - prev['meter_end'], factor_prev,
                         f'Starý {L["meter"]}: {prev["meter_end"]:g} → {last["m3"]:g} {L["unit"]} (ruční odečet {last["date"]}).')
            middle_start = last['date'] + ONE_DAY
        if new and nxt['meter_start'] is not None:
            first = min(new, key=lambda r: r['date'])
            if first['date'] < end:
                measured(first['date'] + ONE_DAY, end, nxt['meter_start'] - first['m3'], factor_next,
                         f'Nový {L["meter"]} {new_meter}: {first["m3"]:g} → {nxt["meter_start"]:g} {L["unit"]} (ruční odečet {first["date"]}).')
            middle_end = first['date']
        segs += _seasonal_segments(middle_start, middle_end, profile, avg_per_day, L)
        segs.sort(key=lambda s: s['start'])

    methods = {s['method'] for s in segs}
    known = [s['kwh'] for s in segs if s['kwh'] is not None]
    gap = {
        'start': start, 'end': end, 'days': (end - start).days + 1, 'meter_changed': meter_changed,
        'meter_from': prev['meter_end'], 'meter_to': nxt['meter_start'], 'old_meter': prev['meter'], 'new_meter': nxt['meter'],
        'next_start': nxt['start'],
        'method': 'meter' if methods == {'meter'} else 'unknown' if 'unknown' in methods else 'seasonal' if methods == {'seasonal'}
                  else 'average' if methods == {'average'} else 'partial',
        'm3': sum(s['m3'] for s in segs if s['method'] == 'meter') if 'meter' in methods else None,
        'kwh_meter': sum(s['kwh'] or 0 for s in segs if s['method'] == 'meter'),
        'kwh_seasonal': sum(s['kwh'] for s in segs if s['method'] in ('seasonal', 'average')),
        'kwh_est': sum(known) if known and 'unknown' not in methods else None,
    }
    return gap, segs


def parse_readings(path):
    """Manual meter readings, e.g. from the distributor portal: CSV with datum, plynomer, stav_m3."""
    import csv
    rows = []
    with open(path, encoding='utf-8-sig') as fh:
        sample = fh.read(2048)
        fh.seek(0)
        for r in csv.DictReader(fh, delimiter=';' if sample.count(';') > sample.count(',') else ','):
            raw = (r.get('datum') or '').strip()
            day = to_date(raw)
            if not day and raw:
                d_, m_, y_ = [int(x) for x in raw.replace(' ', '').split('.')[:3]]
                day = date(y_, m_, d_)
            m3 = float((r.get('stav_m3') or r.get('stav_kwh') or r.get('stav') or '').replace(' ', '').replace(',', '.'))
            meter = r.get('plynomer') or r.get('elektromer') or r.get('vodomer') or r.get('meridlo') or ''
            rows.append({'date': day, 'meter': meter.strip() or None, 'm3': m3, 'note': r.get('poznamka')})
    return rows


def supply_points(invoices):
    """Group invoices by supply point: by identifier, and by address where a PDF lost its identifier.

    Sets inv['place_other'] on invoices outside the largest group. Returns groups, largest first.
    """
    from .extract import address_key
    groups = []
    for inv in invoices:
        place = inv.get('place') or {}
        pid, key = place.get('id'), address_key(place.get('address'))
        group = next((g for g in groups if pid and pid == g['id']), None)
        if group is None and key:
            group = next((g for g in groups if key in g['keys'] and (not pid or not g['id'])), None)
        if group is None:
            group = {'id': pid, 'address': place.get('address'), 'keys': set(), 'invoices': []}
            groups.append(group)
        group['id'] = group['id'] or pid
        group['address'] = group['address'] or place.get('address')
        if key:
            group['keys'].add(key)
        group['invoices'].append(inv)
    groups = [g for g in groups if g['id'] or g['address']] + [g for g in groups if not g['id'] and not g['address']]
    groups.sort(key=lambda g: -len(g['invoices']))
    for i, g in enumerate(groups):
        starts = [str(inv.get('billing_start')) for inv in g['invoices']]
        ends = [str(inv.get('billing_end')) for inv in g['invoices']]
        g.update(count=len(g['invoices']), start=min(starts), end=max(ends), labels=[inv.get('invoice_number') or inv['source_name'] for inv in g['invoices']])
        for inv in g['invoices']:
            inv['place_other'] = i > 0
    return [{k: v for k, v in g.items() if k not in ('keys', 'invoices')} for g in groups]


def analyze(invoices, manual_readings=None, commodity='plyn'):
    L = LABELS[commodity]
    # Same supplier spelled differently ("a.s." / "a. s.", commas) gets one name.
    canonical = {}
    for inv in invoices:
        name = inv.get('supplier') or ''
        key = re.sub(r'[\W_]+', '', name.lower())
        inv['supplier'] = canonical.setdefault(key, re.sub(r'\s+', ' ', name).strip())

    # 1. Drop duplicate files of the same invoice.
    seen, unique, duplicates = set(), [], []
    for inv in sorted(invoices, key=lambda i: str(i.get('issue_date'))):
        # Not the invoice number: some suppliers print it only in an embedded font that does not survive conversion.
        key = (inv.get('billing_start'), inv.get('billing_end'), round(inv.get('total_kwh') or 0))
        if key in seen:
            duplicates.append(inv['source'])
            continue
        seen.add(key)
        unique.append(inv)

    # A number shared by invoices for different periods is an account or contract number, not an invoice number.
    numbers = defaultdict(set)
    for inv in unique:
        numbers[inv.get('invoice_number')].add((inv.get('billing_start'), inv.get('billing_end')))
    for inv in unique:
        if inv.get('invoice_number') and len(numbers[inv['invoice_number']]) > 1:
            inv['invoice_number'] = None

    # 2. Where two invoices bill the same days (a corrective invoice), the later-issued one wins.
    periods = [p for inv in unique for p in _periods(inv)]
    overlaps, dropped = [], set()
    for i, a in enumerate(periods):
        for b in periods[i + 1:]:
            if a['source'] == b['source']:
                continue
            overlap_days = (min(a['end'], b['end']) - max(a['start'], b['start'])).days
            if overlap_days >= 1:  # sharing only the reading day is not an overlap
                older = a if a['issue_date'] <= b['issue_date'] else b
                newer = b if older is a else a
                dropped.add(id(older))
                overlaps.append({'older': older, 'newer': newer, 'days': overlap_days})
    periods = sorted((p for p in periods if id(p) not in dropped), key=lambda p: (p['start'], p['end']))

    # 3. Walk the timeline: billed periods, gaps, meter discontinuities.
    profile = seasonal_profile(periods)
    billed_total_days = sum((p['end'] - p['start']).days + 1 for p in periods)
    avg_per_day = sum(p['kwh'] for p in periods) / billed_total_days if billed_total_days else None
    segments, gaps, discontinuities = [], [], []
    prev = None
    for p in periods:
        if prev is not None:
            gap_start, gap_end = prev['end'] + ONE_DAY, p['start'] - ONE_DAY
            same_meter = not prev['meter'] or not p['meter'] or prev['meter'] == p['meter']
            meter_delta = None
            if same_meter and prev['meter_end'] is not None and p['meter_start'] is not None:
                meter_delta = p['meter_start'] - prev['meter_end']
            if gap_end >= gap_start:
                gap, gap_segments = fill_gap(prev, p, gap_start, gap_end, manual_readings or [], profile, avg_per_day, L)
                gaps.append(gap)
                segments += gap_segments
            elif meter_delta is not None and abs(meter_delta) > METER_TOLERANCE_M3:
                discontinuities.append({'date': p['start'], 'from': prev['meter_end'], 'to': p['meter_start'],
                                        'delta': meter_delta, 'prev': prev, 'next': p})
        segments.append({'kind': 'billed', **p, 'days': (p['end'] - p['start']).days + 1})
        if prev is None or p['end'] > prev['end']:
            prev = p

    for s in segments:
        s['kwh_per_day'] = s['kwh'] / s['days'] if s.get('kwh') is not None else None

    # 4. Yearly totals, spreading each segment evenly over its days.
    yearly = defaultdict(lambda: {'billed_kwh': 0.0, 'estimated_kwh': 0.0, 'billed_days': 0, 'estimated_days': 0, 'unknown_days': 0})
    for s in segments:
        per_day = s['kwh_per_day']
        day = s['start']
        while day <= s['end']:
            y = yearly[day.year]
            if s['kind'] == 'billed':
                y['billed_kwh'] += per_day
                y['billed_days'] += 1
            elif per_day is not None:
                y['estimated_kwh'] += per_day
                y['estimated_days'] += 1
            else:
                y['unknown_days'] += 1
            day += ONE_DAY
    for year, y in yearly.items():
        y['days_in_year'] = (date(year + 1, 1, 1) - date(year, 1, 1)).days

    # 5. All-in price per invoice.
    prices = []
    for inv in unique:
        if inv.get('total_cost_czk') and inv.get('total_kwh'):
            prices.append({'supplier': inv.get('supplier'), 'source': inv['source'],
                           'start': to_date(inv.get('billing_start')), 'end': to_date(inv.get('billing_end')),
                           'czk_per_kwh': inv['total_cost_czk'] / inv['total_kwh']})

    billed_days = sum(s['days'] for s in segments if s['kind'] == 'billed')
    span_days = (periods[-1]['end'] - periods[0]['start']).days + 1 if periods else 0
    return {
        'labels': L, 'invoices': unique, 'duplicates': duplicates, 'places': supply_points(unique), 'segments': segments, 'gaps': gaps,
        'discontinuities': discontinuities, 'overlaps': overlaps, 'yearly': dict(sorted(yearly.items())),
        'prices': prices, 'span': (periods[0]['start'], periods[-1]['end']) if periods else None,
        'coverage': billed_days / span_days if span_days else 0,
    }
