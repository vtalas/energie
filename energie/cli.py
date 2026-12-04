"""python -m energie <invoice files or folders> — gas, electricity and water consumption from invoices (PDF or photos)."""
import argparse
import os
import sys
from collections import defaultdict
from pathlib import Path

from .claude import MODELS as CLAUDE_MODELS
from .documents import is_document
from .pipeline import COMMODITIES, DEFAULT_DOCLING, DEFAULT_MODEL, FOLDERS, Engine, sha_of


def collect(paths):
    files = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.rglob('*') if is_document(f))
        elif is_document(p):
            files.append(p)
        else:
            print(f'skipping {p}: not a PDF, image or folder', file=sys.stderr)
    return files


def readings_for(commodity, paths, explicit, single):
    if explicit:
        return [Path(explicit)]
    found = []
    for p in map(Path, paths):
        for f in (p / 'odecty.csv', p / FOLDERS[commodity] / 'odecty.csv'):
            if f.is_file() and (single or f.parent.name == FOLDERS[commodity]):
                found.append(f)
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(prog='energie', description=__doc__)
    ap.add_argument('paths', nargs='+', help='invoices (PDF, JPEG, PNG, HEIC…) or folders with them (a library root works too)')
    ap.add_argument('--out', default='out', help='output folder; with several commodities one subfolder each')
    ap.add_argument('--cache', default='cache', help='cache folder for Markdown and extracted JSON')
    ap.add_argument('--docling', default=DEFAULT_DOCLING, help='docling-serve URL, local or hosted')
    ap.add_argument('--docling-key', default=os.environ.get('ENERGIE_DOCLING_KEY'), help='docling API key (env ENERGIE_DOCLING_KEY)')
    ap.add_argument('--docling-auth', choices=['x-api-key', 'bearer'], default='x-api-key', help='how the docling key is sent')
    ap.add_argument('--model', default=DEFAULT_MODEL, help='model: MLX model id, or the model name of --llm-url')
    ap.add_argument('--llm-url', default=os.environ.get('ENERGIE_LLM_URL'), help='OpenAI-compatible API base URL instead of local MLX (env ENERGIE_LLM_URL)')
    ap.add_argument('--llm-key', default=os.environ.get('ENERGIE_LLM_KEY'), help='API key for --llm-url (env ENERGIE_LLM_KEY)')
    ap.add_argument('--claude', nargs='?', const='claude-opus-5-5', choices=list(CLAUDE_MODELS), metavar='MODEL',
                    help='Claude reads the files instead of docling and the local model (default model claude-opus-5-5); '
                         'key from ANTHROPIC_API_KEY or `ant auth login`')
    ap.add_argument('--komodita', choices=COMMODITIES, help='skip detection, treat every PDF as this commodity')
    ap.add_argument('--readings', help='CSV with manual meter readings (datum;plynomer|elektromer|vodomer;stav_m3|stav_kwh)')
    ap.add_argument('--refresh', action='store_true', help='ignore the extraction cache')
    args = ap.parse_args(argv)

    engine = Engine(args.cache, args.docling, args.model, log=lambda m: print(m, file=sys.stderr),
                    docling_key=args.docling_key, docling_auth=args.docling_auth, llm_url=args.llm_url, llm_key=args.llm_key,
                    claude_model=args.claude)
    groups, unknown = defaultdict(list), []
    files = collect(args.paths)
    for i, f in enumerate(files, 1):
        try:
            commodity = args.komodita or engine.commodity(f)
        except Exception as err:
            print(f'[{i}/{len(files)}] {f.name}: error {err}', file=sys.stderr)
            continue
        print(f'[{i}/{len(files)}] {f.name}: {commodity or "nerozpoznáno"}', flush=True)
        (groups[commodity] if commodity else unknown).append(f)
        if args.refresh and commodity:
            engine.invoice(f, commodity, refresh=True)

    out_root, single = Path(args.out), len(groups) == 1
    status = 1
    for commodity, pdfs in groups.items():
        # The same PDF twice (a copy outside the year folders) is one invoice.
        unique = list({sha_of(f): f for f in pdfs}.values())
        out = out_root if single else out_root / FOLDERS[commodity]
        result = engine.build(commodity, unique, out, readings_for(commodity, args.paths, args.readings, single))
        if not result:
            print(f'\n{commodity}: no invoices', file=sys.stderr)
            continue
        status = 0
        L = result['labels']
        print(f'\n{L["title"]}: {len(result["invoices"])} invoices, {result["span"][0]} – {result["span"][1]}, covered {result["coverage"]:.0%}')
        for g in result['gaps']:
            est = f', {g["method"]} estimate ≈ {g["kwh_est"] / L["k"]:.1f} {L["U"]}' if g['kwh_est'] is not None else ', unknown'
            swap = ' [meter replaced]' if g['meter_changed'] else ''
            print(f'GAP {g["start"]} – {g["end"]} ({g["days"]} days){swap}{est}')
        for c in result['discontinuities']:
            print(f'METER JUMP {c["date"]}: {c["from"]} -> {c["to"]} {L["unit"]}')
        print(f'report: {(out / "report.html").resolve()}')
    for f in unknown:
        print(f'not recognised: {f}', file=sys.stderr)
    return status
