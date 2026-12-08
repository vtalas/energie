"""Compare ways of reading invoices on your own library: PDF converters + the local model, or Claude reading the file.

    .venv/bin/python scripts/benchmark.py <library> --methods docling pypdfium2 pymupdf4llm pdfplumber markitdown
    .venv/bin/python scripts/benchmark.py <library> --methods mistral-ocr claude-haiku-5-5 claude-sonnet-5-5 claude-opus-5-5

Converters (docling, pypdfium2 = the bare text layer, pymupdf4llm, pdfplumber, markitdown, mistral-ocr, and docling's
VLM pipeline with granite-docling-v1 / -v2-500m / -v2-2b on a local docling-serve at DOCLING_URL) turn the PDF into
Markdown and the local model reads it with the app's prompts. Claude methods send the PDF itself. The commodity of each
invoice comes from the app's cache, so every method reads the same invoices with the same prompt.

There are no hand-checked answers, so the report measures three things that need none:
  - checks: invoices whose numbers pass the app's arithmetic checks (meter end − start, rows sum to the total, …)
  - in PDF: extracted totals, prices and invoice numbers that literally appear in the PDF's text layer
  - majority: fields that agree with the value most methods found
and lists the fields the methods disagree on, for a look at the PDF.

Results stay on this Mac: ~/Library/Application Support/Energie/benchmark/ (they contain invoice data).
Extra libraries: pip install -r requirements-bench.txt. Keys: ANTHROPIC_API_KEY (or `ant auth login`), MISTRAL_API_KEY.
"""
import argparse
import base64
import glob
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from energie import analyze as an  # noqa: E402
from energie.extract import extract  # noqa: E402

HOME = Path(os.environ.get('ENERGIE_HOME', Path.home() / 'Library' / 'Application Support' / 'Energie'))
CACHE = HOME / 'cache'
LOCAL_MODEL = 'mlx-community/Qwen3-4B-Instruct-2507-4bit'
SUFFIX = {'plyn': 'v2', 'elektrina': 'el.v1', 'voda': 'voda.v1'}
FIELDS = ['billing_start', 'billing_end', 'total_kwh', 'total_cost_czk', 'invoice_number', 'readings']
# USD per million tokens (input, cache read, output), for the cost column.
PRICES = {'claude-haiku-5-5': (0.10, 0.01, 0.50), 'claude-sonnet-5-5': (2, 0.10, 10), 'claude-opus-5-5': (4, 0.20, 20)}
MISTRAL_USD_PER_PAGE = 4 / 1000


# ---- converters: PDF -> Markdown

def conv_docling(pdf, sha):
    # Markdown docling-serve made when the app still used it (until 2026-12); docling is no longer installed.
    return (CACHE / f'{sha}.md').read_text(encoding='utf-8')


def conv_pypdfium2(pdf, sha):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    return '\n\n'.join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))


def conv_pymupdf4llm(pdf, sha):
    import pymupdf4llm
    return pymupdf4llm.to_markdown(str(pdf), show_progress=False)


def conv_pdfplumber(pdf, sha):
    """The app's own local converter: tables as Markdown tables, the rest of the page as text."""
    from energie.convert import convert_pdf
    return convert_pdf(pdf)


def conv_markitdown(pdf, sha):
    from markitdown import MarkItDown
    return MarkItDown().convert(str(pdf)).text_content


def conv_mistral(pdf, sha):
    key = os.environ['MISTRAL_API_KEY']
    # Without table_format the tables come inline in each page's Markdown.
    body = json.dumps({'model': 'mistral-ocr-4-1',
                       'document': {'type': 'document_url',
                                    'document_url': 'data:application/pdf;base64,' + base64.b64encode(Path(pdf).read_bytes()).decode()}})
    req = urllib.request.Request('https://api.mistral.ai/v1/ocr', data=body.encode(),
                                 headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {key}'})
    with urllib.request.urlopen(req, timeout=300) as resp:
        result = json.load(resp)
    pages = []
    for p in result['pages']:
        md = p['markdown']
        # Tables may come apart from the page text with a placeholder like [tbl-0.md](tbl-0.md).
        for t in p.get('tables') or []:
            md = md.replace(f'[{t["id"]}]({t["id"]})', t.get('content') or '')
        pages.append(md)
    return '\n\n'.join(pages), {'pages': len(result['pages']), 'model': result.get('model')}


DOCLING_URL = os.environ.get('DOCLING_URL', 'http://127.0.0.1:5002')


def conv_granite(preset):
    """docling-serve with its VLM pipeline: one vision-language model reads each page image
    (Granite-Docling 258M = V1, Granite Docling V2 500M / 2B), instead of layout model + TableFormer + OCR."""
    def conv(pdf, sha):
        import uuid
        b = uuid.uuid4().hex
        fields = [('pipeline', 'vlm'), ('vlm_pipeline_preset', preset), ('to_formats', 'md'), ('image_export_mode', 'placeholder')]
        body = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields)
        body += (f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="invoice.pdf"\r\n'
                 f'Content-Type: application/pdf\r\n\r\n').encode() + Path(pdf).read_bytes() + f'\r\n--{b}--\r\n'.encode()
        req = urllib.request.Request(DOCLING_URL + '/v1/convert/file', data=body,
                                     headers={'Content-Type': f'multipart/form-data; boundary={b}'})
        with urllib.request.urlopen(req, timeout=1800) as resp:
            result = json.load(resp)
        if result.get('status') != 'success':
            raise RuntimeError(f'docling-serve {preset}: {result.get("status")} {result.get("errors")}')
        md = result['document']['md_content'] or ''
        keep = HOME / 'benchmark' / '_markdown' / preset
        keep.mkdir(parents=True, exist_ok=True)
        (keep / f'{sha}.md').write_text(md, encoding='utf-8')
        return md, {'docling_seconds': result.get('processing_time')}
    return conv


CONVERTERS = {'docling': conv_docling, 'pypdfium2': conv_pypdfium2, 'pymupdf4llm': conv_pymupdf4llm,
              'pdfplumber': conv_pdfplumber, 'markitdown': conv_markitdown, 'mistral-ocr': conv_mistral,
              'granite-docling-v1': conv_granite('granite_docling'),
              'granite-docling-v2-500m': conv_granite('granite_docling_v2_500m'),
              'granite-docling-v2-2b': conv_granite('granite_docling_v2_2b')}


# ---- one method on one invoice

class Recorder:
    """Wraps the Claude client to sum token usage per invoice."""

    def __init__(self, model):
        from energie.claude import Claude
        self.inner = Claude(model, os.environ.get('ANTHROPIC_API_KEY'))
        self.remote = True
        self.reads_files = True
        self.usage = Counter()
        create = self.inner.client.beta.messages.create

        def counted(**kw):
            resp = create(**kw)
            u = resp.usage
            self.usage.update({'input': u.input_tokens or 0, 'output': u.output_tokens or 0,
                               'cache_read': getattr(u, 'cache_read_input_tokens', 0) or 0,
                               'cache_write': getattr(u, 'cache_creation_input_tokens', 0) or 0})
            return resp
        self.inner.client.beta.messages.create = counted

    def chat(self, *a, **kw):
        return self.inner.chat(*a, **kw)


_local = None


def local_llm():
    global _local
    if _local is None:
        from energie.llm import LocalMLX
        _local = LocalMLX(LOCAL_MODEL)
    return _local


def run_one(method, pdf, sha, commodity):
    t = time.time()
    meta = {}
    if method.startswith('claude-'):
        llm = Recorder(method)
        data = extract('', llm, commodity=commodity, document=pdf)
        inp, cr, out = PRICES[method]
        u = llm.usage
        meta = {'usage': dict(u), 'usd': (u['input'] * inp + u['cache_read'] * cr + u['cache_write'] * inp * 1.25
                                          + u['output'] * out) / 1e6}
    else:
        if method == 'docling':
            cached = CACHE / f'{sha}.Qwen3-4B-Instruct-2507-4bit.{SUFFIX[commodity]}.json'
            if cached.exists():  # what the app itself extracted
                return json.loads(cached.read_text(encoding='utf-8')), {'seconds': None, 'from_app_cache': True}
        conv = CONVERTERS[method](pdf, sha)
        md, meta = conv if isinstance(conv, tuple) else (conv, {})
        if 'pages' in meta:
            meta['usd'] = meta['pages'] * MISTRAL_USD_PER_PAGE
        meta['convert_seconds'] = round(time.time() - t, 2)
        data = extract(md, local_llm(), commodity=commodity)
    meta['seconds'] = round(time.time() - t, 2)
    return data, meta


# ---- scoring

def value(data, field):
    if field == 'readings':
        return len(data.get('readings') or [])
    v = data.get(field)
    if isinstance(v, float):
        return round(v, 2)
    return v


def same(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 0.005
    return a == b


def in_text(v, flat):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        forms = {f'{v:.2f}'.replace('.', ','), f'{v:.1f}'.replace('.', ',')}
        if float(v).is_integer():
            forms.add(str(int(v)))
        return any(f in flat for f in forms)
    return str(v) in flat


def report(lib_files, methods, results_dir):
    import pypdfium2 as pdfium
    rows, disputes = {m: Counter() for m in methods}, []
    for pdf, sha, commodity in lib_files:
        L = an.LABELS[commodity]
        got = {}
        for m in methods:
            f = results_dir / m / f'{sha}.json'
            if f.exists():
                got[m] = json.loads(f.read_text(encoding='utf-8'))
        if len(got) < 2:
            continue
        doc = pdfium.PdfDocument(pdf)
        flat = re.sub(r'\s', '', ''.join(doc[i].get_textpage().get_text_range() for i in range(len(doc))))
        majority = {}
        for field in FIELDS:
            counts = Counter(json.dumps(value(r['data'], field)) for r in got.values())
            top, n = counts.most_common(1)[0]
            majority[field] = json.loads(top) if n > len(got) / 2 else '?'
            if len(counts) > 1:
                disputes.append((Path(pdf).name, commodity, field, {m: value(r['data'], field) for m, r in got.items()}))
        for m, r in got.items():
            c = rows[m]
            data = dict(r['data'])
            an.fix_billing_period(data, L)
            an.fix_total(data, L)
            c['invoices'] += 1
            c['checks_ok'] += not [w for w in an.validate(data, L) if 'nemá tabulku' not in w]
            for field in ('total_kwh', 'total_cost_czk', 'invoice_number'):
                hit = in_text(value(r['data'], field), flat)
                if hit is not None:
                    c['in_text_n'] += 1
                    c['in_text'] += hit
            for field in FIELDS:
                if majority[field] != '?':
                    c['maj_n'] += 1
                    c['maj'] += same(value(r['data'], field), majority[field])
            c['seconds'] += r['meta'].get('seconds') or 0
            c['usd'] += r['meta'].get('usd') or 0
    print(f'\n{"method":20} {"invoices":>8} {"checks":>8} {"in PDF":>8} {"majority":>9} {"s/invoice":>10} {"USD total":>10}')
    for m in methods:
        c = rows[m]
        if not c['invoices']:
            continue
        pct = lambda a, b: f'{100 * c[a] / c[b]:.0f} %' if c[b] else '–'
        print(f'{m:20} {c["invoices"]:>8} {pct("checks_ok", "invoices"):>8} {pct("in_text", "in_text_n"):>8} '
              f'{pct("maj", "maj_n"):>9} {c["seconds"] / c["invoices"]:>10.1f} {c["usd"]:>10.2f}')
    out = results_dir / 'disputes.json'
    out.write_text(json.dumps(disputes, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'\n{len(disputes)} disputed fields: {out}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('library', help='library folder (plyn/, el/, voda/ with PDFs)')
    ap.add_argument('--methods', nargs='+', default=['docling', 'pypdfium2', 'pymupdf4llm', 'pdfplumber', 'markitdown'],
                    choices=list(CONVERTERS) + list(PRICES))
    ap.add_argument('--out', default=str(HOME / 'benchmark'))
    ap.add_argument('--report-only', action='store_true', help='score the results already there, run nothing')
    ap.add_argument('--limit', type=int, help='only the first N invoices (a cheap trial for paid methods)')
    args = ap.parse_args()

    results_dir = Path(args.out)
    files, seen = [], set()
    for f in sorted(glob.glob(str(Path(args.library) / '**' / '*.pdf'), recursive=True)):
        sha = hashlib.sha256(Path(f).read_bytes()).hexdigest()[:16]
        cf = CACHE / f'{sha}.commodity.json'
        if sha in seen or not cf.exists():
            continue
        commodity = json.loads(cf.read_text())['commodity']
        if commodity:
            seen.add(sha)
            files.append((f, sha, commodity))
    files = files[:args.limit] if args.limit else files
    if not args.report_only:
        for m in args.methods:
            (results_dir / m).mkdir(parents=True, exist_ok=True)
            for i, (pdf, sha, commodity) in enumerate(files, 1):
                out = results_dir / m / f'{sha}.json'
                if out.exists():
                    continue
                try:
                    data, meta = run_one(m, pdf, sha, commodity)
                except Exception as err:  # one failure must not stop a paid run
                    print(f'{m} [{i}/{len(files)}] error: {err}', file=sys.stderr)
                    continue
                out.write_text(json.dumps({'data': data, 'meta': meta}, ensure_ascii=False), encoding='utf-8')
                print(f'{m} [{i}/{len(files)}] {meta.get("seconds")} s', flush=True)
    all_methods = [m for m in list(CONVERTERS) + list(PRICES) if (results_dir / m).is_dir()]
    report(files, all_methods, results_dir)


if __name__ == '__main__':
    main()
