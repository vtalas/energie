"""Shared core of the CLI and the app: invoice file -> commodity -> invoice data -> library -> report.

Local mode: docling turns the PDF or photo into Markdown with tables, a local model reads that.
Claude mode: Claude reads the file itself; docling is not used."""
import csv
import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import analyze as an
from .convert import convert_pdf
from .claude import Claude
from .documents import is_document
from .llm import make_llm
from .extract import (PLACE_VERSION, SPECS, cache_suffix, check_invoice_number, classify, detect_commodity, extract,
                      place_address, place_id, profile)
from .report import render

DEFAULT_MODEL = 'mlx-community/Qwen3-4B-Instruct-2507-4bit'
DEFAULT_DOCLING = 'http://127.0.0.1:5002'
COMMODITIES = list(an.LABELS)
FOLDERS = {c: an.LABELS[c]['folder'] for c in COMMODITIES}


def sha_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


class Engine:
    def __init__(self, cache, docling=DEFAULT_DOCLING, model=DEFAULT_MODEL, log=print,
                 docling_key=None, docling_auth='x-api-key', llm_url=None, llm_key=None, claude_model=None, claude_key=None):
        """claude_model set: Claude reads the files and docling and the local model are not used."""
        self.cache = Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.docling, self.log = docling, log
        self.model = claude_model or model
        self.slug = self.model.split('/')[-1].replace(':', '-')
        self.docling_key, self.docling_auth = docling_key, docling_auth
        self.llm = Claude(claude_model, claude_key) if claude_model else make_llm(model, llm_url, llm_key)
        self.direct = getattr(self.llm, 'reads_files', False)
        self.on_step = None  # called with 'converting' / 'reading' when work is not cached

    def markdown(self, pdf, sha=None):
        sha = sha or sha_of(pdf)
        path = self.cache / f'{sha}.md'
        if not path.exists():
            if self.on_step:
                self.on_step('converting')
            path.write_text(convert_pdf(pdf, self.docling, api_key=self.docling_key, auth=self.docling_auth), encoding='utf-8')
        return path.read_text(encoding='utf-8')

    def commodity(self, pdf, sha=None):
        """Detected commodity, cached; the language model decides only when the keywords do not."""
        sha = sha or sha_of(pdf)
        path = self.cache / f'{sha}.commodity.json'
        if path.exists():
            return json.loads(path.read_text())['commodity']
        if self.direct:
            return self.profile(pdf, sha)['commodity']
        md = self.markdown(pdf, sha)
        found = detect_commodity(md) or classify(md, self.llm)
        path.write_text(json.dumps({'commodity': found}))
        return found

    def profile(self, pdf, sha):
        """Claude mode: commodity and supply point in one request, written to the same caches as in local mode."""
        p = profile(self.llm, pdf)
        (self.cache / f'{sha}.commodity.json').write_text(json.dumps({'commodity': p['commodity']}))
        (self.cache / f'{sha}.place.v{PLACE_VERSION}.json').write_text(json.dumps(p['place'], ensure_ascii=False), encoding='utf-8')
        return p

    def place(self, md, sha, commodity, pdf=None):
        """Supply point of an invoice: identifier from the text, address from the model. Cached."""
        path = self.cache / f'{sha}.place.v{PLACE_VERSION}.json'
        if path.exists():
            return json.loads(path.read_text(encoding='utf-8'))
        if self.direct:
            if self.on_step:
                self.on_step('place')
            return self.profile(pdf, sha)['place']
        if self.on_step:
            self.on_step('place')
        place = {'id': place_id(md, commodity), 'address': place_address(md, self.llm)}
        path.write_text(json.dumps(place, ensure_ascii=False), encoding='utf-8')
        return place

    def invoice(self, pdf, commodity, sha=None, refresh=False):
        """Extracted, checked invoice data, or None when the document is not a bill for this commodity."""
        sha = sha or sha_of(pdf)
        md = None if self.direct else self.markdown(pdf, sha)
        path = self.cache / f'{sha}.{self.slug}.{cache_suffix(commodity)}.json'
        if path.exists() and not refresh:
            data = json.loads(path.read_text(encoding='utf-8'))
        else:
            if self.on_step:
                self.on_step('reading')
            data = extract(md, self.llm, commodity=commodity, document=pdf if self.direct else None)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        # Caches from before 'is_invoice' existed carry only the per-commodity flag.
        if not (data['is_invoice'] if 'is_invoice' in data else data.get(SPECS[commodity][2])):
            return None
        L = an.LABELS[commodity]
        if md is not None:  # guards the small local model against a customer or contract number
            data = check_invoice_number(data, md)
        data['place'] = self.place(md, sha, commodity, pdf)
        data.update(source=str(pdf), source_name=Path(pdf).name, sha=sha)
        an.fix_billing_period(data, L)
        an.fix_total(data, L)
        data['warnings'] = an.validate(data, L)
        return data

    def build(self, commodity, pdfs, out, readings=(), on_file=None):
        """Analyse PDFs of one commodity, write report.html, obdobi.csv, roky.csv to `out`. Returns the result or None."""
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        L = an.LABELS[commodity]
        invoices, skipped, errors = [], [], []
        for i, pdf in enumerate(pdfs, 1):
            if on_file:
                on_file(i, len(pdfs), pdf)
            try:
                data = self.invoice(pdf, commodity)
            except Exception as err:  # one bad file must not stop the rest
                errors.append((Path(pdf).name, str(err)))
                self.log(f'    error: {err}')
                continue
            if data is None:
                skipped.append(Path(pdf).name)
                continue
            for w in data['warnings']:
                self.log(f'    ⚠ {Path(pdf).name}: {w}')
            invoices.append(data)
        if not invoices:
            return None
        if self.on_step:
            self.on_step('render')
        manual = [r for f in readings for r in an.parse_readings(f)]
        result = an.analyze(invoices, manual, commodity)
        result['manual_readings'] = manual
        (out / 'report.html').write_text(render(result, skipped, errors, self.model + (' (Claude API)' if self.direct else ' (vzdálené API)' if self.llm.remote else '')), encoding='utf-8')
        with open(out / 'obdobi.csv', 'w', newline='', encoding='utf-8') as fh:
            w = csv.writer(fh)
            w.writerow(['typ', 'od', 'do', 'dni', L['u'], f'{L["u"]}_den', 'stav_rozdil', 'dodavatel', 'faktura', 'odecet'])
            for s in result['segments']:
                w.writerow([s['kind'], s['start'], s['end'], s['days'], s.get('kwh'), s.get('kwh_per_day'), s.get('m3'),
                            s.get('supplier'), s.get('invoice_number'), s.get('reading_type')])
        with open(out / 'roky.csv', 'w', newline='', encoding='utf-8') as fh:
            w = csv.writer(fh)
            w.writerow(['rok', f'fakturovano_{L["u"]}', f'odhad_{L["u"]}', 'dni_fakturovano', 'dni_odhad', 'dni_nezname'])
            for year, y in result['yearly'].items():
                w.writerow([year, round(y['billed_kwh'], 2), round(y['estimated_kwh'], 2), y['billed_days'], y['estimated_days'], y['unknown_days']])
        summary = summarize(result, commodity)
        (out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        return result


def summarize(result, commodity):
    L = result['labels']
    years = result['yearly']
    complete = {y: v for y, v in years.items() if v['billed_days'] + v['estimated_days'] >= v['days_in_year']}
    last = max(complete) if complete else None
    return {
        'commodity': commodity, 'title': L['title'], 'invoices': len(result['invoices']),
        'start': str(result['span'][0]), 'end': str(result['span'][1]), 'coverage': result['coverage'],
        'gaps': [{'start': str(g['start']), 'end': str(g['end']), 'days': g['days']} for g in result['gaps']],
        'last_full_year': last, 'last_full_year_total': round((years[last]['billed_kwh'] + years[last]['estimated_kwh']) / L['k'], 2) if last else None,
        'unit': L['U'], 'built': datetime.now().isoformat(timespec='seconds'),
        'place': result['places'][0] if result['places'] else None, 'places': len(result['places']),
    }


class Library:
    """Folder with <commodity folder>/<year>/<invoice>.pdf|.jpg|… and optional <commodity folder>/odecty.csv."""

    def __init__(self, root):
        self.root = Path(root)

    def pdfs(self, commodity):
        folder = self.root / FOLDERS[commodity]
        return sorted(f for f in folder.rglob('*') if is_document(f)) if folder.is_dir() else []

    def readings(self, commodity):
        f = self.root / FOLDERS[commodity] / 'odecty.csv'
        return [f] if f.is_file() else []

    def is_filed(self, path):
        """True for <commodity folder>/<year>/<file>, the place the app files invoices into."""
        parts = Path(path).relative_to(self.root).parts
        return (len(parts) == 3 and parts[0] in FOLDERS.values()
                and (parts[1].isdigit() and len(parts[1]) == 4 or parts[1] == 'bez-data'))

    def find_sha(self, sha):
        """A library PDF with this content, preferring one already filed into a year folder."""
        matches = [f for f in self.root.rglob('*') if is_document(f) and sha_of(f) == sha]
        return min(matches, key=lambda f: (not self.is_filed(f), str(f))) if matches else None

    def place(self, src, commodity, year, name):
        """Copy into <folder>/<year>/; an existing different file with the same name gets a numeric suffix."""
        folder = self.root / FOLDERS[commodity] / str(year or 'bez-data')
        folder.mkdir(parents=True, exist_ok=True)
        name = re.sub(r'[/:\\]', '_', name) or 'faktura.pdf'
        dest, n = folder / name, 2
        while dest.exists():
            dest = folder / f'{Path(name).stem} ({n}){Path(name).suffix}'
            n += 1
        shutil.copy2(src, dest)
        return dest
