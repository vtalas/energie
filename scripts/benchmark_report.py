"""HTML report from the results of scripts/benchmark.py.

    .venv/bin/python scripts/benchmark_report.py <library>               # full report, stays on this Mac
    .venv/bin/python scripts/benchmark_report.py <library> --anonymize   # shareable: no file names, invoice numbers or amounts

The reference is Claude Opus 5.5 (--reference to change). Every other method's fields are compared with it:
dates, invoice number and number of meter rows exactly, total consumption and price with a tolerance (0.5 %).
Each difference gets a type, and the report lists them all.
"""
import argparse
import glob
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from energie import analyze as an  # noqa: E402

HOME = Path.home() / 'Library' / 'Application Support' / 'Energie'
TOL = 0.005
# id -> (label, how it reads, installation)
METHODS = {
    'claude-opus-5-5': ('Claude Opus 5.5', 'Claude čte PDF', 'jen aplikace, ~130 MB'),
    'claude-sonnet-5-5': ('Claude Sonnet 5.5', 'Claude čte PDF', 'jen aplikace, ~130 MB'),
    'claude-haiku-5-5': ('Claude Haiku 5.5', 'Claude čte PDF', 'jen aplikace, ~130 MB'),
    'mistral-ocr': ('Mistral OCR 4.1', 'OCR v cloudu, čte lokální model', 'model 2,3 GB'),
    'pdfplumber': ('pdfplumber', 'knihovna bez AI, čte lokální model', 'model 2,3 GB + pár MB'),
    'markitdown': ('MarkItDown', 'knihovna bez AI, čte lokální model', 'model 2,3 GB + pár MB'),
    'pymupdf4llm': ('PyMuPDF4LLM', 'knihovna bez AI, čte lokální model', 'model 2,3 GB + ~25 MB'),
    'granite-docling-v2-2b': ('Granite Docling V2 2B', 'docling, VLM čte obraz stránky, pak lokální model', 'model 2,3 GB + docling + ~5 GB'),
    'granite-docling-v2-500m': ('Granite Docling V2 500M', 'docling, VLM čte obraz stránky, pak lokální model', 'model 2,3 GB + docling + ~1,1 GB'),
    'granite-docling-v1': ('Granite-Docling V1 258M', 'docling, VLM čte obraz stránky, pak lokální model', 'model 2,3 GB + docling + ~0,5 GB'),
    'docling': ('docling', 'modely pro layout a tabulky, čte lokální model', 'model 2,3 GB + docling 2,6 GB'),
    'pypdfium2': ('holý text z PDF', 'jen textová vrstva, čte lokální model', 'model 2,3 GB'),
}
FIELDS = {'billing_start': 'začátek období', 'billing_end': 'konec období', 'total_kwh': 'spotřeba celkem',
          'total_cost_czk': 'cena celkem', 'invoice_number': 'číslo faktury', 'readings': 'řádky odečtů'}
# Error types in the fixed categorical order of the palette (validated in both modes).
TYPES = {
    'other_value': ('jiné číslo z faktury', 'Číslo ve faktuře stojí, ale je to jiný údaj (jiný řádek, jiná částka).'),
    'magnitude': ('záměna řádu', 'Hodnota je 10×, 100× nebo 1000× jiná: MWh místo kWh, ztracená desetinná čárka.'),
    'not_in_pdf': ('číslo, které ve faktuře není', 'Zkrácené, slepené nebo vymyšlené číslo.'),
    'missing': ('chybí', 'Metoda údaj nenašla, ve faktuře přitom je.'),
    'period': ('jiné období', 'Jiné datum začátku nebo konce zúčtovacího období.'),
    'rows': ('jiný počet odečtů', 'Jiný počet řádků v tabulce stavů měřidla.'),
}
COMMODITY = {'plyn': 'plyn', 'elektrina': 'elektřina', 'voda': 'voda'}


def value(data, field):
    if field == 'readings':
        return len(data.get('readings') or [])
    v = data.get(field)
    return round(v, 2) if isinstance(v, float) else v


def number_forms(v):
    forms = {f'{v:.2f}'.replace('.', ','), f'{v:.1f}'.replace('.', ',')}
    if float(v).is_integer():
        forms.add(str(int(v)))
    return forms


def in_pdf(v, flat):
    if isinstance(v, (int, float)):
        return any(f in flat for f in number_forms(v))
    return str(v) in flat


def compare(field, v, ref, flat):
    """None when the value agrees with the reference, 'rounded' within tolerance, else an error type."""
    if field == 'readings':
        return None if v == ref else 'rows'
    if v == ref:
        return None
    if v is None:
        return 'missing'
    if field in ('billing_start', 'billing_end'):
        return 'period'
    if isinstance(v, (int, float)) and isinstance(ref, (int, float)):
        if abs(v - ref) <= TOL * max(abs(v), abs(ref), 1):
            return 'rounded'
        if v and ref:
            ratio = math.log10(abs(v / ref))
            if abs(ratio - round(ratio)) < 0.01 and round(ratio) != 0:
                return 'magnitude'
    return 'other_value' if in_pdf(v, flat) else 'not_in_pdf'


# ---- anonymised values

def show(field, v, ref, anon):
    if v is None:
        return '—'
    if not anon:
        if isinstance(v, float):
            return f'{v:,.2f}'.replace(',', ' ').replace('.', ',')
        if isinstance(v, int) and field != 'readings':
            return f'{v:,}'.replace(',', ' ')
        return escape(str(v))
    if field == 'invoice_number':
        s = str(v)
        return '•' * max(len(s) - 3, 0) + escape(s[-3:])
    if field in ('billing_start', 'billing_end'):
        try:
            days = (datetime.fromisoformat(v) - datetime.fromisoformat(ref)).days if ref else None
        except (TypeError, ValueError):
            days = None
        return 'reference' if v == ref else f'{days:+d} dní' if days is not None else '?'
    if field == 'readings':
        return str(v)
    if isinstance(v, (int, float)) and isinstance(ref, (int, float)):
        if v == ref:
            return 'reference'
        if not ref or not v:  # a zero says nothing about the household, show it as it is
            return f'{v:g}'.replace('.', ',')
        ratio = v / ref
        if ratio >= 5 or ratio <= 0.2:
            return f'×{ratio:.3g}'.replace('.', ',')
        return f'{(ratio - 1) * 100:+.1f} %'.replace('.', ',')
    return '?'


# ---- page

CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1b;--muted:#6b6a66;--line:#e4e1da;--card:#fff;--accent:#257de0;--warnbg:#fbe9e7;--warn:#b3261e;
--s1:#257de0;--s2:#f47230;--s3:#00b894;--s4:#f2a600;--s5:#ee7fac;--s6:#008a17;
--q0:#cce3fd;--q1:#9dc8f7;--q2:#6aabf1;--q3:#338ced;--q4:#2370cd;--q5:#1757ac}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--fg:#ecebe7;--muted:#a3a19b;--line:#33322f;--card:#1f1f1d;--accent:#338ced;--warnbg:#3a1f1d;--warn:#f28b82;
--s1:#338ced;--s2:#e76624;--s3:#00a888;--s4:#d28e05;--s5:#e24d8b;--s6:#0aac23}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:1060px;margin:0 auto;padding:28px 22px 60px}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:34px 0 8px}h3{font-size:15px;margin:18px 0 6px}
.sub{color:var(--muted);margin:0 0 18px}p{max-width:820px}.muted{color:var(--muted)}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:14px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}.card b{display:block;font-size:22px}.card span{color:var(--muted);font-size:13px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-top:8px}
.tablewrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;background:var(--card)}
th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{color:var(--muted);font-weight:600;font-size:12px}
td.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}tr.ref td{color:var(--muted)}
.bars{display:grid;grid-template-columns:minmax(150px,210px) 1fr;gap:6px 12px;align-items:center}
.bars .lab{font-size:14px}.bars .lab small{display:block;color:var(--muted);font-size:12px}
.track{position:relative;height:22px}.bar{position:absolute;left:0;top:3px;height:16px;border-radius:0 4px 4px 0;background:var(--accent)}
.bar.ref{background:none;border:1px dashed var(--muted)}.track .v{position:absolute;top:1px;font-size:13px;font-weight:600;padding-left:6px;white-space:nowrap}
.stack{display:flex;height:18px;gap:2px;margin:3px 0}.seg{height:100%;color:#fff;font-size:11px;font-weight:700;display:flex;align-items:center;justify-content:center;min-width:3px}
.seg:last-child{border-radius:0 4px 4px 0}.zero{color:var(--muted);font-size:13px}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;color:var(--muted);font-size:13px;margin:4px 0 12px}.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:5px;vertical-align:-1px}
td.heat{text-align:center;font-variant-numeric:tabular-nums;font-weight:600;border:2px solid var(--card)}
details{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:8px 0}summary{cursor:pointer;padding:10px 14px;font-weight:600}
details table{border-top:1px solid var(--line)}.type{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}
.no{color:var(--warn);font-weight:600}.note{background:var(--warnbg);border-left:4px solid var(--warn);border-radius:6px;padding:10px 14px;margin:10px 0}
a{color:var(--accent)}
#tip{position:fixed;pointer-events:none;background:var(--fg);color:var(--bg);font-size:13px;padding:6px 9px;border-radius:6px;max-width:320px;display:none;z-index:9}
"""
HEAT = [(100, 'q5', '#fff'), (97.5, 'q4', '#fff'), (95, 'q3', '#fff'), (90, 'q2', '#0e3d7e'), (80, 'q1', '#0e3d7e'), (0, 'q0', '#0e3d7e')]
TIP_JS = """<script>
const tip=document.getElementById('tip');
document.addEventListener('mousemove',e=>{const t=e.target.closest('[data-tip]');if(!t){tip.style.display='none';return}
tip.textContent=t.dataset.tip;tip.style.display='block';tip.style.left=Math.min(e.clientX+14,innerWidth-340)+'px';tip.style.top=(e.clientY+14)+'px'});
</script>"""


def cz(x, dp):
    return f'{x:.{dp}f}'.replace('.', ',')


def pct(a, b):
    return f'{100 * a / b:.0f} %' if b else '–'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('library')
    ap.add_argument('--results', default=str(HOME / 'benchmark'))
    ap.add_argument('--reference', default='claude-opus-5-5')
    ap.add_argument('--anonymize', action='store_true', help='no file names, invoice numbers masked, amounts as % of the reference')
    ap.add_argument('--out')
    args = ap.parse_args()
    R, anon, REF = Path(args.results), args.anonymize, args.reference

    # invoices: sha -> (file name, commodity, flattened text layer, pages)
    import pypdfium2 as pdfium
    inv = {}
    for f in sorted(glob.glob(str(Path(args.library) / '**' / '*.pdf'), recursive=True)):
        sha = hashlib.sha256(Path(f).read_bytes()).hexdigest()[:16]
        cf = HOME / 'cache' / f'{sha}.commodity.json'
        if sha in inv or not cf.exists() or not (R / REF / f'{sha}.json').exists():
            continue
        doc = pdfium.PdfDocument(f)
        flat = re.sub(r'\s', '', ''.join(doc[i].get_textpage().get_text_range() for i in range(len(doc))))
        inv[sha] = (Path(f).name, json.loads(cf.read_text())['commodity'], flat, len(doc))
    names = {}
    for c in COMMODITY:
        for i, sha in enumerate(sorted((s for s in inv if inv[s][1] == c), key=lambda s: inv[s][0]), 1):
            names[sha] = f'{COMMODITY[c]} {i:02d}' if anon else inv[sha][0]

    ref = {sha: json.loads((R / REF / f'{sha}.json').read_text())['data'] for sha in inv}
    methods = [m for m in METHODS if (R / m).is_dir()]
    stats, errors = {}, []
    for m in methods:
        s = defaultdict(int)
        s['types'] = Counter()
        s['field_ok'] = Counter()
        for sha, (name, commodity, flat, pages) in inv.items():
            f = R / m / f'{sha}.json'
            if not f.exists():
                continue
            r = json.loads(f.read_text())
            data, meta = r['data'], r['meta']
            s['n'] += 1
            s['seconds'] += meta.get('seconds') or 0
            s['usd'] += meta.get('usd') or 0
            checked = dict(data)
            L = an.LABELS[commodity]
            an.fix_billing_period(checked, L)
            an.fix_total(checked, L)
            s['checks'] += not [w for w in an.validate(checked, L) if 'nemá tabulku' not in w]
            ok = True
            for field in FIELDS:
                v, rv = value(data, field), value(ref[sha], field)
                kind = compare(field, v, rv, flat)
                if kind == 'rounded':
                    s['rounded'] += 1
                if kind in (None, 'rounded'):
                    s['field_ok'][field] += 1
                    continue
                ok = False
                s['types'][kind] += 1
                if m != REF:
                    errors.append({'method': m, 'sha': sha, 'commodity': commodity, 'field': field, 'kind': kind,
                                   'v': show(field, v, rv, anon), 'ref': show(field, rv, rv, anon),
                                   'in_pdf': None if v is None or field in ('readings', 'billing_start', 'billing_end') else in_pdf(v, flat)})
            s['correct'] += ok
        stats[m] = s

    n_inv, n_pages = len(inv), sum(i[3] for i in inv.values())
    by_c = Counter(i[1] for i in inv.values())
    total_usd = sum(s['usd'] for s in stats.values())
    order = [REF] + sorted((m for m in methods if m != REF), key=lambda m: (-stats[m]['correct'], stats[m]['usd']))
    best_local = max((m for m in methods if not m.startswith('claude') and m != 'mistral-ocr'), key=lambda m: stats[m]['correct'])
    second = 'claude-sonnet-5-5' if 'claude-sonnet-5-5' in stats else None

    P = [f'<!doctype html><html lang="cs"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         f'<title>Energie: srovnání čtení faktur</title><style>{CSS}</style></head><body><main>',
         '<h1>Srovnání čtení faktur</h1>',
         f'<p class="sub">{n_inv} skutečných faktur ({by_c["plyn"]}× plyn, {by_c["elektrina"]}× elektřina, {by_c["voda"]}× voda), '
         f'{n_pages} stran · {len(methods)} metod · {date.today().strftime("%-d. %-m. %Y")}'
         + (' · anonymizovaná verze' if anon else '') + '</p>',
         '<div class="cards">']
    for m in order[1:3]:
        P.append(f'<div class="card"><b>{stats[m]["correct"]}/{stats[m]["n"]}</b><span>{METHODS[m][0]}: faktury věcně správně</span></div>')
    P.append(f'<div class="card"><b>{stats[best_local]["correct"]}/{stats[best_local]["n"]}</b><span>nejlepší lokální: {METHODS[best_local][0]} + Qwen3-4B</span></div>')
    P.append(f'<div class="card"><b>{cz(total_usd, 2)} USD</b><span>stál celý experiment</span></div></div>')

    P.append('<h2>Jak se měřilo</h2><p>Každá metoda přečetla stejné faktury a vrátila stejný JSON: období, číslo faktury, celkovou spotřebu, '
             'celkovou cenu a tabulku odečtů. Převodníky (docling, knihovny bez AI, Mistral OCR) udělají z PDF Markdown a ten čte '
             'lokální model <b>Qwen3-4B-Instruct</b> (4 bity, MLX) se stejným zadáním jako v aplikaci. Claude dostává samotné PDF.</p>'
             f'<p>Ručně ověřené hodnoty nemáme. Za referenci slouží <b>{METHODS[REF][0]}</b>: všechny jeho faktury prošly aritmetickou '
             'kontrolou aplikace a všechna jeho čísla ve faktuře opravdu stojí'
             + (f'; nezávislý {METHODS[second][0]} se s ním věcně shodl ve {stats[second]["correct"]} ze {stats[second]["n"]} faktur' if second else '')
             + '. Faktura je <b>věcně správně</b>, když se s referencí shoduje datum začátku a konce období, číslo faktury a počet řádků '
             f'odečtů a celková spotřeba i cena se liší nejvýš o {TOL * 100:.1f} %. Useknuté haléře nebo desetiny kWh se tak nepočítají '
             'jako chyba, v tabulce jsou zvlášť jako „zaokrouhleno“.</p>')

    # chart: materially correct invoices
    P.append('<h2>Faktury věcně správně</h2><div class="panel"><div class="bars">')
    for m in order:
        s, label = stats[m], METHODS[m]
        w = 100 * s['correct'] / s['n']
        if m == REF:
            P.append(f'<div class="lab">{label[0]}<small>reference</small></div><div class="track"><div class="bar ref" style="width:100%"></div>'
                     f'<span class="v" style="left:0;padding-left:8px;color:var(--muted)">reference</span></div>')
            continue
        tip = f'{label[0]}: {s["correct"]} z {s["n"]} faktur věcně správně · {cz(s["seconds"] / s["n"], 1)} s na fakturu · {cz(s["usd"] / s["n"], 3)} USD na fakturu'
        P.append(f'<div class="lab">{label[0]}<small>{label[1]}</small></div><div class="track" data-tip="{escape(tip)}">'
                 f'<div class="bar" style="width:calc({w:.1f}% - 60px)"></div>'
                 f'<span class="v" style="left:calc({w:.1f}% - 60px)">{s["correct"]}/{s["n"]}</span></div>')
    P.append('</div></div>')

    # table
    P.append('<div class="tablewrap" style="margin-top:12px"><table><tr><th>metoda</th><th>jak čte</th><th class="n">věcně správně</th>'
             '<th class="n">pole správně</th><th class="n">zaokrouhleno</th><th class="n">projde kontrolou</th><th class="n">s / faktura</th>'
             '<th class="n">USD / faktura</th><th>instalace</th></tr>')
    for m in order:
        s, label = stats[m], METHODS[m]
        fields_ok = sum(s['field_ok'].values())
        secs = f'{s["seconds"] / s["n"]:.1f}' if s['seconds'] else 'mimo měření*'
        P.append(f'<tr class="{"ref" if m == REF else ""}"><td><b>{label[0]}</b></td><td>{label[1]}</td>'
                 f'<td class="n">{"reference" if m == REF else f"{s["correct"]}/{s["n"]}"}</td>'
                 f'<td class="n">{"–" if m == REF else pct(fields_ok, s["n"] * len(FIELDS))}</td><td class="n">{"–" if m == REF else s["rounded"]}</td>'
                 f'<td class="n">{pct(s["checks"], s["n"])}</td><td class="n">{secs.replace(".", ",")}</td>'
                 f'<td class="n">{cz(s["usd"] / s["n"], 3)}</td><td>{label[2]}</td></tr>')
    P.append('</table></div><p class="muted" style="font-size:13px">„Projde kontrolou“: aritmetická kontrola aplikace '
             '(konečný − počáteční stav, součet řádků = celkem, m³ × koeficient × spalné teplo = kWh). '
             '* docling se převáděl dřív v aplikaci, čas převodu (2–5 s na stranu) v měření není, čtení modelem trvá jako u ostatních převodníků. '
             'Cena Claude je ze skutečně účtovaných tokenů, Mistral OCR 4 USD za 1 000 stran; lokální model je zdarma.</p>')

    # chart: error types
    P.append('<h2>Jaké chyby metody dělají</h2><p>Každé pole, které se od reference liší víc než o zaokrouhlení, je jedna chyba. '
             'Počty jsou za všech ' + str(n_inv) + ' faktur.</p>')
    P.append('<div class="legend">' + ''.join(f'<span data-tip="{escape(d)}"><i style="background:var(--s{i})"></i>{t}</span>'
                                              for i, (t, d) in enumerate(TYPES.values(), 1)) + '</div><div class="panel"><div class="bars">')
    most = max(sum(stats[m]['types'].values()) for m in order[1:]) or 1
    for m in order[1:]:
        s = stats[m]
        total = sum(s['types'].values())
        segs = ''.join(f'<div class="seg" style="width:{100 * s["types"][k] / most:.2f}%;background:var(--s{i})" '
                       f'data-tip="{METHODS[m][0]}: {s["types"][k]}× {TYPES[k][0]}">{s["types"][k] if s["types"][k] * 100 / most >= 4 else ""}</div>'
                       for i, k in enumerate(TYPES, 1) if s['types'][k])
        P.append(f'<div class="lab">{METHODS[m][0]}</div><div><div class="stack">{segs or "<span class=zero>bez chyb</span>"}'
                 f'{f"<span class=zero style=padding-left:6px>{total}</span>" if total else ""}</div></div>')
    P.append('</div></div><div class="tablewrap" style="margin-top:12px"><table><tr><th>metoda</th>'
             + ''.join(f'<th class="n">{t}</th>' for t, _ in TYPES.values()) + '<th class="n">celkem</th></tr>')
    for m in order[1:]:
        s = stats[m]
        P.append(f'<tr><td>{METHODS[m][0]}</td>' + ''.join(f'<td class="n">{s["types"][k] or ""}</td>' for k in TYPES)
                 + f'<td class="n"><b>{sum(s["types"].values())}</b></td></tr>')
    P.append('</table></div>')

    # heatmap
    P.append('<h2>Přesnost podle údaje</h2><p>Podíl faktur, u kterých metoda daný údaj přečetla věcně správně.</p>'
             '<div class="tablewrap"><table><tr><th>metoda</th>' + ''.join(f'<th style="text-align:center">{t}</th>' for t in FIELDS.values()) + '</tr>')
    for m in order[1:]:
        s = stats[m]
        cells = []
        for field in FIELDS:
            p = 100 * s['field_ok'][field] / s['n']
            _, step, ink = next(h for h in HEAT if p >= h[0])
            cells.append(f'<td class="heat" style="background:var(--{step});color:{ink}" '
                         f'data-tip="{METHODS[m][0]} · {FIELDS[field]}: {s["field_ok"][field]} z {s["n"]}">{p:.0f} %</td>')
        P.append(f'<tr><td>{METHODS[m][0]}</td>{"".join(cells)}</tr>')
    P.append('</table></div>')

    # findings
    local = [m for m in order[1:] if not m.startswith('claude') and m != 'mistral-ocr']
    P.append('<h2>Co z toho plyne</h2><ul>'
             f'<li><b>Claude čte faktury spolehlivě a levně.</b> {METHODS["claude-haiku-5-5"][0]} vyšel na '
             f'{cz(stats["claude-haiku-5-5"]["usd"] / stats["claude-haiku-5-5"]["n"] * 100, 1)} centu za fakturu.</li>'
             '<li><b>Lokální model potřebuje tabulky jako tabulky.</b> Z holého textu PDF nenajde číslo faktury a plete částky. '
             'Tabulky ale dodají i lehké knihovny bez AI; docling si tu nevede lépe, jen je o 2,6 GB větší.</li>'
             '<li><b>Chyby lokálního modelu jsou hlavně záměny</b>: vezme jinou částku z faktury nebo splete řád. '
             'Aritmetická kontrola aplikace z nich chytí jen část, protože kontroluje vztahy mezi čísly, ne to, jestli jde o správný řádek.</li>'
             '<li><b>OCR v cloudu (Mistral) pomůže jen málo:</b> chyby dělá model, ne převod.</li>'
             f'<li><b>Pořadí lokálních převodníků:</b> {", ".join(f"{METHODS[m][0]} {stats[m]["correct"]}/{stats[m]["n"]}" for m in local)}.</li></ul>')
    P.append('<div class="note"><b>Omezení.</b> Reference je model, ne člověk. Tři modely Claude se mohou mýlit stejně, '
             'třeba ve výkladu, co je „cena celkem“ (s doplatkem, nebo před zaokrouhlením). Lokální metody běžely s jedním modelem '
             '(Qwen3-4B) a zadáním psaným pro docling. Výsledek platí pro tyto faktury a dodavatele.</div>')

    # catalogue
    P.append(f'<h2>Všechny chyby ({len(errors)})</h2><p>„V PDF“ říká, jestli číslo, které metoda vrátila, ve faktuře doslova stojí.'
             + (' Hodnoty jsou anonymizované: čísla faktur zkrácená, částky a spotřeba jako odchylka od reference, data jako posun ve dnech.' if anon else '')
             + '</p>')
    for m in order[1:]:
        errs = [e for e in errors if e['method'] == m]
        if not errs:
            continue
        P.append(f'<details><summary>{METHODS[m][0]} · {len(errs)} {"chyba" if len(errs) == 1 else "chyby" if len(errs) < 5 else "chyb"}</summary>'
                 '<div class="tablewrap"><table><tr><th>faktura</th><th>údaj</th><th>typ chyby</th><th class="n">metoda</th>'
                 f'<th class="n">{METHODS[REF][0]}</th><th>v PDF</th></tr>')
        for e in sorted(errs, key=lambda e: (names[e['sha']], list(FIELDS).index(e['field']))):
            i = list(TYPES).index(e['kind']) + 1
            pdf = '' if e['in_pdf'] is None else 'ano' if e['in_pdf'] else '<span class="no">ne</span>'
            P.append(f'<tr><td>{escape(names[e["sha"]])}</td><td>{FIELDS[e["field"]]}</td>'
                     f'<td><span class="type" style="background:var(--s{i})"></span>{TYPES[e["kind"]][0]}</td>'
                     f'<td class="n">{e["v"]}</td><td class="n">{e["ref"]}</td><td>{pdf}</td></tr>')
        P.append('</table></div></details>')

    P.append('<p class="muted" style="font-size:13px;margin-top:30px">Vytvořeno skriptem <code>scripts/benchmark_report.py</code> '
             'v projektu <a href="https://github.com/vtalas/energie">Energie</a>.</p></main><div id="tip"></div>' + TIP_JS + '</body></html>')
    out = Path(args.out) if args.out else R / ('report-anonym.html' if anon else 'report.html')
    out.write_text('\n'.join(P), encoding='utf-8')
    print(out)


if __name__ == '__main__':
    main()
