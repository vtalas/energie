"""Energie desktop app: drop invoices, they are recognised, filed into the library and the reports rebuilt.

python -m energie.app             native window (pywebview)
python -m energie.app --browser   same UI in the default browser
"""
import argparse
import importlib.util
import json
import os
import queue
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

from . import analyze as an
from . import claude
from .documents import sniff
from .pipeline import COMMODITIES, DEFAULT_DOCLING, DEFAULT_MODEL, Engine, Library, sha_of

HOME = Path(os.environ.get('ENERGIE_HOME', Path.home() / 'Library' / 'Application Support' / 'Energie'))
STATIC = Path(__file__).parent / 'static'
# Outside Documents, Desktop and cloud folders, which macOS guards with a permission prompt per app.
SUGGESTED_LIBRARY = Path.home() / 'Energie'
# Who reads invoices: 'local' (docling + local model) or 'claude'. An install without the local model starts with Claude.
HAS_LOCAL_MODEL = importlib.util.find_spec('mlx_lm') is not None
DEFAULTS = {
    'library': None,  # chosen by the user on first run
    'reader': 'local' if HAS_LOCAL_MODEL else 'claude',
    'claude_model': claude.DEFAULT_MODEL, 'claude_key': None,
    'docling_url': DEFAULT_DOCLING,
    # Run when docling-serve does not answer; empty = start it yourself.
    'docling_start': str(Path(__file__).resolve().parent.parent / 'scripts' / 'start_docling.sh'),
    'model': DEFAULT_MODEL,
    # Optional remote services. Empty = everything local. Keys are stored in config.json (mode 600).
    'docling_key': None, 'docling_auth': 'x-api-key',
    'llm_url': None, 'llm_model': None, 'llm_key': None,
}
LOCAL_DOCLING = DEFAULT_DOCLING
STEPS = {'queued': 'čeká', 'converting': 'převádím na text', 'detecting': 'rozpoznávám', 'reading': 'čtu fakturu'}


def load_config():
    path = HOME / 'config.json'
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding='utf-8')))
    return cfg


def save_config(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    path = HOME / 'config.json'
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')
    path.chmod(0o600)


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.cfg = load_config()
        self.jobs = []
        self.builds = {c: idle_build() for c in COMMODITIES}
        self.dirty = set()  # commodities whose report waits for a rebuild
        self.batch = None  # one drop / rebuild and everything that follows until the queue drains
        self.docling = 'unknown'
        self.queue = queue.Queue()
        self.token = secrets.token_urlsafe(24)

    @property
    def library(self):
        return Library(self.cfg['library']) if self.cfg.get('library') else None

    def engine(self):
        c = self.cfg
        model = (c.get('llm_model') or c['model']) if c.get('llm_url') else c['model']
        return Engine(HOME / 'cache', c['docling_url'], model, log=lambda m: print(m, file=sys.stderr),
                      docling_key=c.get('docling_key'), docling_auth=c.get('docling_auth') or 'x-api-key',
                      llm_url=c.get('llm_url'), llm_key=c.get('llm_key'),
                      claude_model=c.get('claude_model') if c.get('reader') == 'claude' else None,
                      claude_key=c.get('claude_key'))

    def job(self, job_id, **changes):
        now = time.time()
        with self.lock:
            for j in self.jobs:
                if j['id'] == job_id:
                    if 'status' in changes and changes['status'] != j['status']:
                        changes['step_started'] = now
                        if j.get('began') is None:
                            changes['began'] = now
                        if changes['status'] not in STEPS:
                            changes['finished'] = now
                    j.update(changes)
                    return j

    def open_batch(self, job_ids=()):
        with self.lock:
            if self.batch is None or self.batch['finished']:
                self.batch = {'id': uuid.uuid4().hex[:8], 'started': time.time(), 'finished': None, 'jobs': []}
            self.batch['jobs'] += list(job_ids)


def idle_build(error=None):
    return {'status': 'idle', 'i': None, 'n': None, 'file': None, 'step': None, 'started': None, 'error': error}


S = State()


def is_local(url):
    from urllib.parse import urlparse
    return (urlparse(url).hostname or '') in ('127.0.0.1', 'localhost', '::1')


def docling_ok(url):
    try:
        with urllib.request.urlopen(url.rstrip('/') + '/health', timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def needs_claude_key():
    """Claude mode with no key anywhere the SDK looks: Settings, ANTHROPIC_API_KEY, an `ant auth login` profile."""
    c = S.cfg
    return (c.get('reader') == 'claude' and not c.get('claude_key') and not os.environ.get('ANTHROPIC_API_KEY')
            and not (Path.home() / '.config' / 'anthropic').exists())


def docling_state():
    c = S.cfg
    if c.get('reader') == 'claude':
        return 'claude'
    return 'remote' if not is_local(c['docling_url']) else 'ok' if docling_ok(c['docling_url']) else 'down'


def ensure_docling():
    url, start = S.cfg['docling_url'], S.cfg.get('docling_start')
    if not is_local(url):
        S.docling = 'remote'  # hosted service: nothing to start, errors surface per request
        return
    if docling_ok(url):
        S.docling = 'ok'
        return
    if not start or not Path(start).exists():
        S.docling = 'down'
        raise RuntimeError(f'docling-serve na {url} neběží')
    S.docling = 'starting'
    started = subprocess.run(['/bin/zsh', start], capture_output=True, text=True, timeout=60, start_new_session=True)
    if started.returncode:
        S.docling = 'down'
        raise RuntimeError('Lokální docling není nainstalovaný nebo nejde spustit. V Nastavení zadejte vzdálenou službu. '
                           + (started.stderr or started.stdout).strip()[:200])
    for _ in range(120):
        time.sleep(1)
        if docling_ok(url):
            S.docling = 'ok'
            return
    S.docling = 'down'
    raise RuntimeError('docling-serve se nepodařilo spustit, viz jeho server.log')


def run_import(job, engine, dirty):
    tmp = Path(job.pop('_tmp'))
    lib = S.library
    try:
        sha = sha_of(tmp)
        existing = lib.find_sha(sha)
        if existing and lib.is_filed(existing):
            commodity = engine.commodity(existing, sha)
            if commodity:
                dirty.add(commodity)  # it may have been copied in by hand and not be in the report yet
            S.job(job['id'], status='duplicate', commodity=commodity, message=f'už je v knihovně: {existing.relative_to(lib.root)}')
            return
        # A PDF lying in the library outside a year folder (put there in Finder) is filed from where it is.
        src = existing or tmp
        if not engine.direct:  # Claude reads the file itself
            if not (HOME / 'cache' / f'{sha}.md').exists():
                S.job(job['id'], status='converting')
                ensure_docling()
            engine.markdown(src, sha)
        S.job(job['id'], status='detecting')
        commodity = engine.commodity(src, sha)
        if not commodity:
            S.job(job['id'], status='rejected', message='nerozpoznáno: není to faktura za plyn, elektřinu ani vodu')
            return
        L = an.LABELS[commodity]
        S.job(job['id'], status='reading', commodity=commodity)
        data = engine.invoice(src, commodity, sha)
        if not data:
            S.job(job['id'], status='rejected', message=f'{L["name"].lower()}, ale ne vyúčtování (smlouva, zálohy…)')
            return
        year = (data.get('billing_start') or data.get('issue_date') or '')[:4] or None
        warnings = list(data.get('warnings', []))
        other = other_place(commodity, data.get('place') or {})
        if other:
            warnings.insert(0, other)
        dest = lib.place(src, commodity, year, existing.name if existing else job['name'])
        moved = ''
        if existing:
            moved = f' (přesunuto z {existing.relative_to(lib.root)})'
            existing.unlink()
        period = f'{data.get("billing_start")} – {data.get("billing_end")}'
        S.job(job['id'], status='placed', message=f'{period} → {dest.relative_to(lib.root)}{moved}', warnings=warnings,
              place=(data.get('place') or {}).get('address'))
        dirty.add(commodity)
    finally:
        tmp.unlink(missing_ok=True)


def other_place(commodity, place):
    """Warning when an imported invoice is for another supply point than the commodity's report."""
    from .extract import address_key
    f = HOME / 'reports' / commodity / 'summary.json'
    main = json.loads(f.read_text(encoding='utf-8')).get('place') if f.exists() else None
    if not main or not place:
        return None
    if place.get('id') and main.get('id'):
        same = place['id'] == main['id']
    elif address_key(place.get('address')) and address_key(main.get('address')):
        same = address_key(place['address']) == address_key(main['address'])
    else:
        return None
    if same:
        return None
    return (f'Jiné odběrné místo než ostatní faktury: {place.get("address") or place.get("id")} '
            f'(knihovna: {main.get("address") or main.get("id")})')


def run_build(commodity, engine):
    lib = S.library
    if lib is None:
        return
    pdfs = list({sha_of(f): f for f in lib.pdfs(commodity)}.values())
    out = HOME / 'reports' / commodity
    build = S.builds[commodity] = {**idle_build(), 'status': 'building', 'n': len(pdfs), 'started': time.time()}
    try:
        if not pdfs:
            shutil.rmtree(out, ignore_errors=True)
            S.builds[commodity] = idle_build()
            return
        if not engine.direct and any(not (HOME / 'cache' / f'{sha_of(f)}.md').exists() for f in pdfs):
            build['step'] = 'docling'
            ensure_docling()
        engine.on_step = lambda step: build.update(step=step)
        result = engine.build(commodity, pdfs, out, lib.readings(commodity),
                              on_file=lambda i, n, f: build.update(i=i, file=Path(f).name, step='cache'))
        if result is None:
            shutil.rmtree(out, ignore_errors=True)
        S.builds[commodity] = idle_build()
    except Exception as err:
        S.builds[commodity] = idle_build(str(err))
    finally:
        engine.on_step = None


def worker():
    """One thread does all the heavy work: docling and the MLX model run one document at a time."""
    while True:
        kind, payload = S.queue.get()
        engine = S.engine()
        try:
            if kind == 'import':
                try:
                    run_import(payload, engine, S.dirty)
                except Exception as err:
                    S.job(payload['id'], status='error', message=str(err))
            elif kind == 'build':
                S.dirty.add(payload)
        finally:
            S.queue.task_done()
        # Rebuild reports once the queue drains, not after every dropped file.
        if S.queue.empty():
            for c in [c for c in COMMODITIES if c in S.dirty]:
                S.dirty.discard(c)
                run_build(c, engine)
            if S.queue.empty() and S.batch and not S.batch['finished']:
                S.batch['finished'] = time.time()


def queue_rebuild():
    S.open_batch()
    for c in COMMODITIES:
        S.queue.put(('build', c))


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware('http')
async def guard(request: Request, call_next):
    # Local server: refuse other hosts (DNS rebinding) and writes without the page token (other websites).
    host = (request.headers.get('host') or '').split(':')[0]
    if host not in ('127.0.0.1', 'localhost'):
        return HTMLResponse('forbidden', status_code=403)
    if request.method == 'POST' and request.headers.get('x-energie') != S.token:
        return HTMLResponse('forbidden', status_code=403)
    return await call_next(request)


@app.get('/')
def index():
    html = (STATIC / 'index.html').read_text(encoding='utf-8').replace('__TOKEN__', S.token)
    return HTMLResponse(html, headers={'Cache-Control': 'no-store'})


@app.get('/api/state')
def state():
    reports = {}
    for c in COMMODITIES:
        f = HOME / 'reports' / c / 'summary.json'
        reports[c] = json.loads(f.read_text(encoding='utf-8')) if f.exists() and S.cfg.get('library') else None
    with S.lock:
        jobs = [{k: v for k, v in j.items() if not k.startswith('_')} | {'step': STEPS.get(j['status'])} for j in S.jobs]
    lib = S.cfg.get('library')
    return {
        'library': lib, 'suggested_library': str(SUGGESTED_LIBRARY), 'needs_claude_key': needs_claude_key(), 'library_exists': bool(lib) and Path(lib).is_dir(), 'docling': S.docling, 'busy': S.queue.unfinished_tasks > 0,
        'jobs': jobs, 'builds': S.builds, 'reports': reports, 'pending_builds': sorted(S.dirty), 'batch': S.batch, 'now': time.time(),
        'labels': {c: {k: an.LABELS[c][k] for k in ('name', 'title', 'U', 'folder')} for c in COMMODITIES},
    }


@app.post('/api/import')
async def import_files(files: list[UploadFile] = File(...)):
    if S.library is None:
        raise HTTPException(409, 'Nejdřív vyberte složku knihovny.')
    inbox = HOME / 'inbox'
    inbox.mkdir(parents=True, exist_ok=True)
    added = []
    for f in files:
        job = {'id': uuid.uuid4().hex[:10], 'name': Path(f.filename or 'faktura.pdf').name, 'status': 'queued',
               'commodity': None, 'message': None, 'warnings': [], 'created': time.time(), 'began': None, 'finished': None}
        data = await f.read()
        suffix = sniff(data)
        if not suffix:
            job.update(status='rejected', message='není PDF ani obrázek')
        else:
            tmp = inbox / f'{job["id"]}{suffix}'
            tmp.write_bytes(data)
            job['_tmp'] = str(tmp)
        if job['status'] != 'queued':
            job.update(began=job['created'], finished=job['created'])
        with S.lock:
            S.jobs.insert(0, job)
        S.open_batch([job['id']])
        if job['status'] == 'queued':
            S.queue.put(('import', job))
        added.append(job['id'])
    return {'jobs': added}


def public_settings():
    c = S.cfg
    return {
        'docling_mode': 'local' if is_local(c['docling_url']) else 'remote',
        'docling_url': '' if is_local(c['docling_url']) else c['docling_url'], 'docling_auth': c.get('docling_auth') or 'x-api-key',
        'docling_key_set': bool(c.get('docling_key')),
        'llm_mode': 'remote' if c.get('llm_url') else 'local', 'llm_url': c.get('llm_url') or '',
        'llm_model': c.get('llm_model') or '', 'llm_key_set': bool(c.get('llm_key')), 'local_model': c['model'],
        'reader': c.get('reader') or 'local', 'has_local_model': HAS_LOCAL_MODEL,
        'claude_model': c.get('claude_model') or claude.DEFAULT_MODEL, 'claude_models': claude.MODELS,
        'claude_key_set': bool(c.get('claude_key')),
    }


@app.get('/api/settings')
def get_settings():
    return public_settings()


@app.post('/api/settings')
async def set_settings(request: Request):
    """Keys: an empty string clears, a missing key or null keeps the stored one."""
    b = await request.json()
    c = dict(S.cfg)
    if b.get('reader') == 'claude':
        if b.get('claude_model') not in claude.MODELS:
            raise HTTPException(400, 'Vyberte model Claude.')
        c['reader'], c['claude_model'] = 'claude', b['claude_model']
        if b.get('claude_key') is not None:
            c['claude_key'] = b['claude_key'] or None
        S.cfg = c
        save_config(c)
        S.docling = docling_state()
        return public_settings()
    if not HAS_LOCAL_MODEL and b.get('llm_mode') != 'remote':
        raise HTTPException(400, 'Lokální model není nainstalovaný. Zvolte Claude nebo vzdálené API.')
    c['reader'] = 'local'
    if b.get('docling_mode') == 'remote':
        if not (b.get('docling_url') or '').startswith(('http://', 'https://')):
            raise HTTPException(400, 'Zadejte adresu vzdáleného doclingu (https://…).')
        c['docling_url'], c['docling_auth'] = b['docling_url'].rstrip('/'), b.get('docling_auth') or 'x-api-key'
    else:
        c['docling_url'] = LOCAL_DOCLING
    if b.get('llm_mode') == 'remote':
        if not (b.get('llm_url') or '').startswith(('http://', 'https://')) or not b.get('llm_model'):
            raise HTTPException(400, 'Zadejte adresu API (https://…/v1) a název modelu.')
        c['llm_url'], c['llm_model'] = b['llm_url'].rstrip('/'), b['llm_model'].strip()
    else:
        c['llm_url'] = None
    for key in ('docling_key', 'llm_key'):
        if b.get(key) is not None:
            c[key] = b[key] or None
    S.cfg = c
    save_config(c)
    S.docling = docling_state()
    return public_settings()


@app.post('/api/rebuild')
def rebuild():
    queue_rebuild()
    return {'ok': True}


@app.post('/api/clear')
def clear():
    with S.lock:
        keep = set(S.batch['jobs']) if S.batch and not S.batch['finished'] else set()
        S.jobs = [j for j in S.jobs if j['status'] in STEPS or j['id'] in keep]
    return {'ok': True}


@app.post('/api/library')
async def set_library(request: Request):
    body = await request.json()
    path = Path(body.get('path') or '').expanduser()
    if body.get('create') and path == SUGGESTED_LIBRARY:
        path.mkdir(parents=True, exist_ok=True)
    if not str(path) or not path.is_dir():
        raise HTTPException(400, f'Složka {path} neexistuje')
    S.cfg['library'] = str(path)
    save_config(S.cfg)
    queue_rebuild()
    return {'ok': True}


@app.post('/api/reveal/{what}')
def reveal(what: str):
    if what in COMMODITIES:
        if S.library is None:
            raise HTTPException(409, 'Knihovna není vybraná.')
        target = Path(S.cfg['library']) / an.LABELS[what]['folder']
        target = target if target.exists() else Path(S.cfg['library'])
    elif what == 'reports':
        target = HOME / 'reports'
    else:
        raise HTTPException(404)
    subprocess.run(['open', str(target)], check=False)
    return {'ok': True}


@app.get('/report/{commodity}')
def report(commodity: str):
    f = HOME / 'reports' / commodity / 'report.html'
    if commodity not in COMMODITIES or not f.exists():
        raise HTTPException(404)
    return FileResponse(f, headers={'Cache-Control': 'no-store'})


class Api:
    """Exposed to the page as window.pywebview.api in the native window."""

    def pick_folder(self):
        import webview
        picked = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER, directory=S.cfg.get('library') or str(Path.home()))
        return picked[0] if picked else None


def mac_identity():
    """Menu bar name and Dock icon 'Energie' instead of 'Python'."""
    try:
        from AppKit import NSApplication, NSImage
        from Foundation import NSBundle
        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        info['CFBundleName'] = 'Energie'
        icon = NSImage.alloc().initWithContentsOfFile_(str(STATIC / 'icon.png'))
        if icon:
            NSApplication.sharedApplication().setApplicationIconImage_(icon)
    except Exception:  # cosmetic only
        pass


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def main(argv=None):
    ap = argparse.ArgumentParser(prog='energie.app', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--browser', action='store_true', help='open in the default browser instead of a native window')
    ap.add_argument('--port', type=int, default=0, help='HTTP port (default: free port; 8765 with --browser)')
    ap.add_argument('--no-open', action='store_true', help='only run the server')
    args = ap.parse_args(argv)

    HOME.mkdir(parents=True, exist_ok=True)
    port = args.port or (8765 if args.browser or args.no_open else free_port())
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning'))
    threading.Thread(target=server.run, daemon=True).start()
    threading.Thread(target=worker, daemon=True).start()
    # No library scan at startup: reports from the last run are shown as they are, rebuilds follow imports or the button.
    S.docling = docling_state()
    while not server.started:
        time.sleep(0.05)
    url = f'http://127.0.0.1:{port}/'
    print(f'Energie: {url}  (knihovna {S.cfg.get("library") or "nevybrána"}, data {HOME})', flush=True)

    if args.browser or args.no_open:
        if args.browser:
            webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0
    import webview
    mac_identity()
    webview.create_window('Energie', url, width=1240, height=920, min_size=(820, 600), js_api=Api())
    webview.start()
    server.should_exit = True
    return 0


if __name__ == '__main__':
    sys.exit(main())
