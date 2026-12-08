"""Self-contained HTML report with inline SVG charts (no external requests)."""
from datetime import date, timedelta
from html import escape
import math


PALETTE = ['#2f6fdf', '#e07b22', '#2a9d6e', '#9b59b6', '#c0392b', '#16a2b8', '#8d6e63']
MONTHS = ['led', 'úno', 'bře', 'dub', 'kvě', 'čvn', 'čvc', 'srp', 'zář', 'říj', 'lis', 'pro']


def num(v, decimals=0):
    if v is None:
        return '–'
    s = f'{v:,.{decimals}f}'
    return s.replace(',', ' ').replace('.', ',')


def plural(n, one, few, many):
    return one if n == 1 else few if 2 <= n <= 4 else many


def d(v):
    return f'{v.day}. {v.month}. {v.year}' if v else '–'


def nice_axis(v, ticks=4):
    """Axis maximum and step so that every tick is a round number."""
    if v <= 0:
        return 1, 0.25
    raw = v / ticks
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    return step * ticks, step


def supplier_colors(result):
    names = []
    for inv in result['invoices']:
        if inv.get('supplier') not in names:
            names.append(inv.get('supplier'))
    return {n: PALETTE[i % len(PALETTE)] for i, n in enumerate(names)}


def timeline_svg(result, colors):
    L = result['labels']
    segs = result['segments']
    d0, d1 = result['span']
    d1 = d1 + timedelta(days=1)
    total = (d1 - d0).days
    W, left, right, top = 960, 56, 16, 14
    lane_h, gap_between, plot_h, bottom = 22, 18, 220, 34
    H = top + lane_h + gap_between + plot_h + bottom
    pw = W - left - right
    x = lambda day: left + (day - d0).days / total * pw
    vmax, step = nice_axis(max((s['kwh_per_day'] or 0) for s in segs) * 1.05)
    py = top + lane_h + gap_between
    y = lambda v: py + plot_h - v / vmax * plot_h

    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Pokrytí fakturami a průměrná denní spotřeba">',
           '<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
           '<line x1="0" y1="0" x2="0" y2="6" class="hatch"/></pattern></defs>']
    # y grid
    for i in range(5):
        v = step * i
        out.append(f'<line x1="{left}" x2="{W - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                   f'<text x="{left - 6}" y="{y(v) + 4:.1f}" class="tick" text-anchor="end">{num(v, 0 if step >= 1 and step == int(step) else 1)}</text>')
    out.append(f'<text x="{left - 6}" y="{py - 6}" class="tick" text-anchor="end">{L["u"]}/den</text>')
    # x ticks: years, plus months for short spans
    for year in range(d0.year, d1.year + 1):
        jan = date(year, 1, 1)
        if d0 <= jan <= d1:
            out.append(f'<line x1="{x(jan):.1f}" x2="{x(jan):.1f}" y1="{top}" y2="{py + plot_h}" class="year"/>')
        label_day = max(jan, d0)
        if (min(date(year + 1, 1, 1), d1) - label_day).days > 25:
            out.append(f'<text x="{x(label_day) + 4:.1f}" y="{py + plot_h + 18}" class="tick">{year}</text>')
    if total < 3 * 366:
        m = date(d0.year, d0.month, 1)
        while m < d1:
            if m > d0 and m.month != 1:
                out.append(f'<line x1="{x(m):.1f}" x2="{x(m):.1f}" y1="{py + plot_h}" y2="{py + plot_h + 4}" class="axis"/>')
            m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)

    for s in segs:
        x0, x1 = x(s['start']), x(s['end'] + timedelta(days=1))
        w = max(x1 - x0, 1)
        if s['kind'] == 'billed':
            c = colors.get(s['supplier'], '#888')
            est = s['reading_type'] == 'estimate'
            tip = (f'{escape(str(s["supplier"]))} · {escape(s["label"])}\n{d(s["start"])} – {d(s["end"])} ({s["days"]} dní)\n'
                   f'{num(s["kwh"])} {L["u"]} · {num(s["kwh_per_day"], L["dp"])} {L["u"]}/den' + ('\nodečet: odhad' if est else ''))
            out.append(f'<rect x="{x0:.1f}" y="{top}" width="{w:.1f}" height="{lane_h}" fill="{c}"><title>{tip}</title></rect>')
            out.append(f'<rect x="{x0:.1f}" y="{y(s["kwh_per_day"]):.1f}" width="{w:.1f}" height="{py + plot_h - y(s["kwh_per_day"]):.1f}" '
                       f'fill="{c}" fill-opacity="{0.35 if est else 0.8}"' + (' stroke="' + c + '" stroke-dasharray="4 3"' if est else '') +
                       f'><title>{tip}</title></rect>')
        else:
            tip = f'Chybí faktura: {d(s["start"])} – {d(s["end"])} ({s["days"]} dní)\n{s.get("note", "")}'
            out.append(f'<rect x="{x0:.1f}" y="{top}" width="{w:.1f}" height="{lane_h}" class="gaplane"><title>{tip}</title></rect>')
            if s['kwh_per_day'] is not None:
                tip += f'\n≈ {num(s["kwh"])} {L["u"]} ({num(s["kwh_per_day"], L["dp"])} {L["u"]}/den)'
                cls = 'gapest' if s.get('method') == 'meter' else 'gapseason'
                out.append(f'<rect x="{x0:.1f}" y="{y(s["kwh_per_day"]):.1f}" width="{w:.1f}" height="{py + plot_h - y(s["kwh_per_day"]):.1f}" '
                           f'fill="url(#hatch)" class="{cls}"><title>{tip}</title></rect>')
            else:
                out.append(f'<rect x="{x0:.1f}" y="{py}" width="{w:.1f}" height="{plot_h}" class="gapunknown"><title>{tip}</title></rect>')
    out.append(f'<line x1="{left}" x2="{W - right}" y1="{py + plot_h}" y2="{py + plot_h}" class="axis"/>')
    out.append('</svg>')
    return ''.join(out)


def yearly_svg(result):
    L = result['labels']
    years = result['yearly']
    W, left, right, top, plot_h, bottom = 960, 56, 16, 24, 200, 48
    H = top + plot_h + bottom
    vmax, step = nice_axis(max(y['billed_kwh'] + y['estimated_kwh'] for y in years.values()) / L['k'] * 1.1)
    band = (W - left - right) / len(years)
    bw = min(band * 0.6, 70)
    yv = lambda v: top + plot_h - v / vmax * plot_h
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Spotřeba po letech">',
           '<defs><pattern id="hatch2" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
           '<line x1="0" y1="0" x2="0" y2="6" class="hatch"/></pattern></defs>']
    for i in range(5):
        v = step * i
        out.append(f'<line x1="{left}" x2="{W - right}" y1="{yv(v):.1f}" y2="{yv(v):.1f}" class="grid"/>'
                   f'<text x="{left - 6}" y="{yv(v) + 4:.1f}" class="tick" text-anchor="end">{num(v, 0 if step >= 1 and step == int(step) else 1)}</text>')
    out.append(f'<text x="{left - 6}" y="{top - 10}" class="tick" text-anchor="end">{L["U"]}</text>')
    for i, (year, yd) in enumerate(years.items()):
        cx = left + band * i + band / 2
        billed, est = yd['billed_kwh'] / L['k'], yd['estimated_kwh'] / L['k']
        known_days = yd['billed_days'] + yd['estimated_days']
        complete = known_days >= yd['days_in_year']
        tip = (f'{year}: fakturováno {num(billed, 2)} {L["U"]} ({yd["billed_days"]} dní)'
               + (f'\nodhad {num(est, 2)} {L["U"]} ({yd["estimated_days"]} dní)' if est else '')
               + (f'\nneznámo {yd["unknown_days"]} dní' if yd['unknown_days'] else '')
               + ('' if complete else f'\nrok pokryt jen z {known_days / yd["days_in_year"]:.0%}'))
        out.append(f'<rect x="{cx - bw / 2:.1f}" y="{yv(billed):.1f}" width="{bw:.1f}" height="{top + plot_h - yv(billed):.1f}" class="bar"><title>{tip}</title></rect>')
        if est:
            out.append(f'<rect x="{cx - bw / 2:.1f}" y="{yv(billed + est):.1f}" width="{bw:.1f}" height="{yv(billed) - yv(billed + est):.1f}" '
                       f'fill="url(#hatch2)" class="gapest"><title>{tip}</title></rect>')
        if known_days:
            out.append(f'<text x="{cx:.1f}" y="{yv(billed + est) - 5:.1f}" class="val" text-anchor="middle">{num(billed + est, 1)}</text>')
        else:
            out.append(f'<text x="{cx:.1f}" y="{top + plot_h - 6}" class="note" text-anchor="middle">bez dat</text>')
        out.append(f'<text x="{cx:.1f}" y="{top + plot_h + 18}" class="tick" text-anchor="middle">{year}</text>')
        if known_days and not complete:
            out.append(f'<text x="{cx:.1f}" y="{top + plot_h + 34}" class="note" text-anchor="middle">{known_days / yd["days_in_year"]:.0%} roku</text>')
    out.append(f'<line x1="{left}" x2="{W - right}" y1="{top + plot_h}" y2="{top + plot_h}" class="axis"/></svg>')
    return ''.join(out)


CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1b;--muted:#6b6a66;--line:#e4e1da;--card:#fff;--accent:#2f6fdf;--warn:#b3261e;--warnbg:#fbe9e7;--est:#8a8780}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--fg:#ecebe7;--muted:#a3a19b;--line:#33322f;--card:#1f1f1d;--accent:#6c9cf0;--warn:#f28b82;--warnbg:#3a1f1d;--est:#8f8c85}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1000px;margin:0 auto;padding:28px 16px 60px}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:36px 0 10px}
.sub{color:var(--muted);margin:0 0 20px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}.card b{display:block;font-size:22px}.card span{color:var(--muted);font-size:13px}
.gap{background:var(--warnbg);border-left:4px solid var(--warn);border-radius:6px;padding:10px 14px;margin:8px 0}.gap b{color:var(--warn)}
.ok{border-left:4px solid #2a9d6e;padding:10px 14px;background:var(--card);border-radius:6px}
svg{width:100%;height:auto;display:block;background:var(--card);border:1px solid var(--line);border-radius:10px;margin-top:8px}
.grid{stroke:var(--line)}.axis{stroke:var(--muted)}.year{stroke:var(--line);stroke-dasharray:2 3}.tick{fill:var(--muted);font-size:11px}
.val{fill:var(--fg);font-size:12px;font-weight:600}.note{fill:var(--warn);font-size:11px}.bar{fill:var(--accent)}
.hatch{stroke:var(--est);stroke-width:2}.gapest{stroke:var(--est);stroke-dasharray:4 3}.gapseason{stroke:var(--warn);stroke-dasharray:2 3;fill-opacity:.6}.gaplane{fill:var(--warn)}.gapunknown{fill:var(--warn);fill-opacity:.12}
.legend{display:flex;flex-wrap:wrap;gap:14px;color:var(--muted);font-size:13px;margin-top:8px}.legend i{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:5px;vertical-align:-1px}
.tablewrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;background:var(--card)}th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:12px}td.n{text-align:right;white-space:nowrap}.w{color:var(--warn);font-size:12px}
.method{color:var(--muted);font-size:13px}
"""


def place_html(result):
    L, places = result['labels'], result['places']
    if not places:
        return ''
    def describe(g):
        return ' · '.join(x for x in (escape(g['address'] or 'adresa nenalezena'), f'{L["place_id"]} {escape(g["id"])}' if g['id'] else '') if x)
    if len(places) == 1:
        return f'<p class="sub">Odběrné místo: {describe(places[0])}</p>'
    items = ''.join(f'<li>{describe(g)} · {g["count"]} {plural(g["count"], "faktura", "faktury", "faktur")}, {d(date.fromisoformat(g["start"][:10]))} – {d(date.fromisoformat(g["end"][:10]))}</li>'
                    for g in places)
    return (f'<div class="gap"><b>Faktury patří k {len(places)} odběrným místům.</b> Grafy a součty je sčítají do jedné řady, '
            f'takže spotřebu nejde brát za jedno místo. Faktury mimo hlavní místo jsou v tabulce označené.<ul>{items}</ul></div>')


def render(result, skipped, errors, model_id):
    L = result['labels']
    colors = supplier_colors(result)
    d0, d1 = result['span']
    billed_kwh = sum(s['kwh'] for s in result['segments'] if s['kind'] == 'billed')
    parts = [f'<!DOCTYPE html><html lang="cs"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
             f'<title>{L["title"]}</title><style>{CSS}</style></head><body><main>',
             f'<h1>{L["title"]}</h1>',
             f'<p class="sub">Analýza z {len(result["invoices"])} {plural(len(result["invoices"]), "faktury", "faktur", "faktur")} · {d(d0)} – {d(d1)}</p>',
             place_html(result),
             '<div class="cards">',
             f'<div class="card"><b>{result["coverage"]:.0%}</b><span>období pokryto fakturami</span></div>',
             f'<div class="card"><b>{len(result["gaps"])}</b><span>{plural(len(result["gaps"]), "chybějící období", "chybějící období", "chybějících období")}</span></div>',
             f'<div class="card"><b>{num(billed_kwh / L["k"], 1)} {L["U"]}</b><span>fakturováno celkem</span></div>',
             f'<div class="card"><b>{len(colors)}</b><span>{plural(len(colors), "dodavatel", "dodavatelé", "dodavatelů")}</span></div></div>']

    parts.append('<h2>Chybějící faktury</h2>')
    if not result['gaps'] and not result['discontinuities']:
        parts.append('<div class="ok">Faktury na sebe navazují, žádné období nechybí.</div>')
    for g in result['gaps']:
        text = f'<b>{d(g["start"])} – {d(g["end"])}</b> ({g["days"]} dní) bez faktury. '
        if g['method'] == 'meter':
            amount = f'{num(g["m3"])} {L["unit"]}' + ('' if L['unit'] == L['U'] else f' ≈ {num(g["kwh_est"] / L["k"], 1)} {L["U"]}')
            text += f'Podle {L["meter_gen"]} se spotřebovalo <b>{amount}</b> ({num(g["kwh_est"] / g["days"], L["dp"])} {L["u"]}/den).'
        else:
            if g['meter_changed']:
                text += (f'Mezitím se vyměnil {L["meter"]}: starý{" " + escape(str(g["old_meter"])) if g["old_meter"] else ""} končí na {num(g["meter_from"])} {L["unit"]}, '
                         f'nový {escape(str(g["new_meter"] or ""))} má {d(g["next_start"])} stav {num(g["meter_to"])} {L["unit"]}. Bez stavů z výměny nejde spotřebu přesně spočítat. ')
            if g['method'] == 'partial':
                text += (f'Ruční odečty pokrývají {num(g["kwh_meter"] / L["k"], 1)} {L["U"]}, zbytek odhadnut na {num(g["kwh_seasonal"] / L["k"], 1)} {L["U"]}; '
                         f'celkem <b>≈ {num(g["kwh_est"] / L["k"], 1)} {L["U"]}</b>.')
            elif g['method'] == 'seasonal':
                text += (f'Odhad podle průměru stejných měsíců v ostatních letech: <b>≈ {num(g["kwh_est"] / L["k"], 1)} {L["U"]}</b>. '
                         f'Přesné číslo dají stavy {L["meter_gen"]}, viz „Ruční odečty“ níže.')
            elif g['method'] == 'average':
                text += (f'Odhad podle průměrné denní spotřeby ze všech faktur: <b>≈ {num(g["kwh_est"] / L["k"], 1)} {L["U"]}</b>. '
                         f'Přesné číslo dají stavy {L["meter_gen"]}, viz „Ruční odečty“ níže.')
            else:
                text += 'Spotřeba v tomto období je neznámá.'
        parts.append(f'<div class="gap">{text}</div>')
    for c in result['discontinuities']:
        parts.append(f'<div class="gap"><b>{d(c["date"])}</b>: období navazují, ale stav {L["meter_gen"]} skočil z {num(c["from"])} na {num(c["to"])} {L["unit"]} '
                     f'({num(c["delta"])} {L["unit"]}). Výměna {L["meter_gen"]}, nebo chyba ve faktuře?</div>')
    for o in result['overlaps']:
        parts.append(f'<div class="gap">Faktury {escape(o["older"]["label"])} a {escape(o["newer"]["label"])} se překrývají o {o["days"]} dní, '
                     f'použita novější ({escape(o["newer"]["label"])}).</div>')

    parts.append('<h2>Průměrná denní spotřeba po obdobích</h2>')
    parts.append(timeline_svg(result, colors))
    legend = ''.join(f'<span><i style="background:{c}"></i>{escape(str(n))}</span>' for n, c in colors.items())
    parts.append(f'<div class="legend">{legend}<span><i style="background:var(--warn)"></i>chybí faktura</span>'
                 f'<span><i style="border:1px dashed var(--est)"></i>odhad z {L["meter_gen"]} / odhad distributora</span>'
                 '<span><i style="border:1px dotted var(--warn)"></i>odhad (průměr stejných měsíců / průměrná denní spotřeba)</span></div>')

    parts.append('<h2>Spotřeba po letech</h2>')
    parts.append(yearly_svg(result))

    parts.append('<h2>Faktury</h2><div class="tablewrap"><table><tr><th>Dodavatel</th><th>Faktura</th><th>Období</th>'
                 f'<th>{L["u"]}</th><th>Kč s DPH</th><th>Kč/{L["u"]}</th><th>Soubor</th></tr>')
    price = {p['source']: p['czk_per_kwh'] for p in result['prices']}
    for inv in sorted(result['invoices'], key=lambda i: str(i.get('billing_start'))):
        warns = ''.join(f'<div class="w">⚠ {escape(w)}</div>' for w in inv.get('warnings', []))
        if inv.get('place_other'):
            pl = inv.get('place') or {}
            warns = f'<div class="w">⚠ jiné odběrné místo: {escape(pl.get("address") or pl.get("id") or "?")}</div>' + warns
        parts.append(f'<tr><td><i style="display:inline-block;width:10px;height:10px;border-radius:2px;background:{colors.get(inv.get("supplier"))}"></i> '
                     f'{escape(str(inv.get("supplier")))}</td><td>{escape(inv.get("invoice_number") or "–")}</td>'
                     f'<td>{escape(str(inv.get("billing_start")))} – {escape(str(inv.get("billing_end")))}{warns}</td>'
                     f'<td class="n">{num(inv.get("total_kwh"))}</td><td class="n">{num(inv.get("total_cost_czk"))}</td>'
                     f'<td class="n">{num(price.get(inv["source"]), 2)}</td><td>{escape(inv["source_name"])}</td></tr>')
    parts.append('</table></div>')
    if skipped or errors or result['duplicates']:
        parts.append('<h2>Přeskočené soubory</h2><ul>')
        parts += [f'<li>{escape(s)}: není faktura {L["for"]}</li>' for s in skipped]
        parts += [f'<li>{escape(s)}: duplicitní faktura</li>' for s in result['duplicates']]
        parts += [f'<li>{escape(s)}: chyba – {escape(e)}</li>' for s, e in errors]
        parts.append('</ul>')
    example = L['example']
    parts.append(f'<h2>Ruční odečty</h2><p class="method">Když se v době bez faktury měnil {L["meter"]}, zapište stavy z výměny '
                 f'({L["portal"]} → historie odečtů, nebo protokol o výměně) do souboru <code>odecty.csv</code> ve složce s fakturami:<br>'
                 f'<code>{example}</code><br>'
                 'Spotřebu přes výměnu pak nástroj spočítá přesně místo odhadu.'
                 + (f' Použito {len(result["manual_readings"])} ručních odečtů.' if result.get('manual_readings') else '') + '</p>')
    conversion = (', převedený na kWh průměrem koeficientů sousedních faktur' if L['folder'] == 'plyn' else '')
    reads = (f'Fakturu čte přímo {escape(model_id)}' if 'Claude API' in model_id else
             f'PDF převádí na text s tabulkami knihovna pdfplumber, údaje z něj vytahuje model {escape(model_id)}'
             + ('' if 'API' in model_id else ' (MLX, na tomto Macu)'))
    parts.append(f'<h2>Jak to počítá</h2><p class="method">{reads} a aritmetiku každé faktury kontroluje skript ({L["check"]}). '
                 f'Mezera je každý den, který nepokrývá žádná faktura. Když stav {L["meter_gen"]} na konci jedné faktury a na začátku další známe, '
                 f'spotřeba v mezeře je jejich rozdíl{conversion}. Jinak ji nástroj odhadne podle průměru stejných měsíců v ostatních letech, '
                 'a když měsíční data chybí, podle průměrné denní spotřeby. Roční součty rozkládají '
                 'každé období rovnoměrně do dnů, takže dlouhé zúčtovací období přesahující přes Nový rok rozdělí sezónu jen přibližně.</p>')
    parts.append('</main></body></html>')
    return ''.join(parts)
