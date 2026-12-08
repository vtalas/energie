"""PDF -> Markdown for the local model, with pdfplumber: tables as Markdown tables, the rest of the page as text.

Reads the PDF's text layer, so it needs no model and takes well under a second per invoice. On 40 real invoices it
beat docling with the same local model (33 against 27 materially correct, see README). Photos and scans have no text
layer: Claude reads those.
"""
import re
from pathlib import Path

NO_TEXT = ('{what} nemá textovou vrstvu, lokálně ji přečíst nejde. '
           'Fotky a skeny čte Claude: Nastavení → Kdo čte faktury → Claude.')
MIN_CHARS = 50  # less than this in the whole file: a scan with at most a stray header


def convert_pdf(path):
    path = Path(path)
    if path.suffix.lower() != '.pdf':
        raise RuntimeError(NO_TEXT.format(what='Fotka'))
    import pdfplumber
    out, chars = [], 0
    with pdfplumber.open(path) as doc:
        for page in doc.pages:
            tables = page.find_tables()
            rest = page
            for t in tables:
                rest = rest.outside_bbox(t.bbox)
            text = rest.extract_text() or ''
            chars += len(text.strip())
            out.append(text)
            for t in tables:
                rows = [[re.sub(r'\s+', ' ', c or '').strip() for c in row] for row in t.extract()]
                if rows:
                    chars += sum(len(c) for r in rows for c in r)
                    out.append('\n'.join(['| ' + ' | '.join(rows[0]) + ' |', '|' + '---|' * len(rows[0])]
                                         + ['| ' + ' | '.join(r) + ' |' for r in rows[1:]]))
    if chars < MIN_CHARS:
        raise RuntimeError(NO_TEXT.format(what='PDF'))
    return '\n\n'.join(out)
