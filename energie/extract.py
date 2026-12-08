"""Invoice -> structured JSON: the PDF's Markdown for a text model, or the file itself for Claude."""
import json
import re

PROMPT_VERSION = 2
MAX_CHARS = 40000

SYSTEM = """You extract data from Czech natural gas invoices (vyúčtovací faktura za zemní plyn) that were converted to Markdown.
Return ONLY one JSON object, no prose, no code fence, with exactly these keys:

{
  "is_gas_invoice": true or false,   // false for contracts (smlouva), powers of attorney (plná moc), electricity invoices, advance schedules without consumption
  "supplier": string,                // the supplier company (Dodavatel), e.g. "ČEZ Prodej, a.s."
  "invoice_number": string or null,  // číslo faktury / daňového dokladu; NOT the variabilní symbol, NOT the customer, contract or account number (číslo zákazníka, smlouvy, smluvního účtu); null if not printed
  "issue_date": "YYYY-MM-DD",        // datum vystavení
  "eic": string or null,             // EIC kód odběrného místa, e.g. "27ZG900Z0000001A"
  "billing_start": "YYYY-MM-DD",     // začátek zúčtovacího / fakturačního období
  "billing_end": "YYYY-MM-DD",       // konec zúčtovacího / fakturačního období
  "total_kwh": number,               // total delivered gas in kWh (if given in MWh, multiply by 1000)
  "total_cost_czk": number or null,  // total price for the period INCLUDING VAT, before subtracting paid advances (zálohy); not the overpayment or underpayment
  "readings": [                      // one entry per row of the meter table (Detail spotřeby / Informace o měření / Stav plynoměru)
    {
      "meter_number": string or null,  // číslo plynoměru
      "start": "YYYY-MM-DD",
      "end": "YYYY-MM-DD",
      "meter_start_m3": number,        // počáteční stav plynoměru
      "meter_end_m3": number,          // konečný stav plynoměru
      "volume_m3": number,             // rozdíl / nepřepočtená spotřeba in m3 (end minus start)
      "volume_coef": number or null,   // přepočtový / objemový koeficient
      "calorific_value": number or null, // spalné teplo in kWh/m3
      "kwh": number,                   // spotřeba v kWh for this row
      "reading_type": "distributor" | "estimate" | "self" | "price_change" | "unknown"
                                       // odečet distributorem / odhad / samoodečet (S) / změna ceny (Z)
    }
  ]
}

Rules:
- Czech numbers use a space as thousands separator and a comma as decimal mark: "9 703,21" -> 9703.21, "1,0186" -> 1.0186, "8 000 m³" -> 8000.
- Czech dates: "1. 9. 2024" or "01.09.2024" -> "2024-09-01".
- If the meter table has monthly rows, return every monthly row. Never return a "Celkem" (total) row as a reading.
- Copy numbers exactly as printed; do not compute, round or guess. Use null when a value is not in the document.
- If the document is not a gas invoice, return {"is_gas_invoice": false} and nothing else."""

EL_PROMPT_VERSION = 1
SYSTEM_EL = """You extract data from Czech electricity invoices (vyúčtování dodávky elektřiny) that were converted to Markdown.
Return ONLY one JSON object, no prose, no code fence, with exactly these keys:

{
  "is_electricity_invoice": true or false, // false for gas invoices, contracts, powers of attorney, advance schedules without consumption
  "supplier": string,                      // the supplier company (Dodavatel)
  "invoice_number": string or null,        // číslo faktury / daňového dokladu; NOT the variabilní symbol, customer, contract or account number
  "issue_date": "YYYY-MM-DD",              // datum vystavení
  "ean": string or null,                   // EAN odběrného místa, 18 digits starting 8591824
  "billing_start": "YYYY-MM-DD",           // začátek zúčtovacího / fakturačního období
  "billing_end": "YYYY-MM-DD",
  "total_kwh": number,                     // total delivered electricity in kWh (if in MWh, multiply by 1000)
  "total_cost_czk": number or null,        // total price INCLUDING VAT before subtracting paid advances; not the overpayment or underpayment
  "readings": [                            // one entry per row of the meter table (Detail spotřeby / Informace o měření / SPOTŘEBA / Stav elektroměru), per tariff
    {
      "meter_number": string or null,      // číslo elektroměru / měřidlo
      "tariff": "VT" | "NT" | "single",    // vysoký tarif (VT/T1), nízký tarif (NT/T2)
      "start": "YYYY-MM-DD",
      "end": "YYYY-MM-DD",
      "meter_start_kwh": number,           // počáteční stav
      "meter_end_kwh": number,             // konečný / koncový stav
      "kwh": number,                       // spotřeba / naměřeno for this row
      "reading_type": "distributor" | "estimate" | "self" | "price_change" | "unknown"
    }
  ]
}

Rules:
- Czech numbers use a space as thousands separator and a comma as decimal mark: "26 342,4" -> 26342.4.
- Czech dates: "1. 9. 2024" or "01.09.2024" -> "2024-09-01".
- Return every row of the meter table, including monthly rows and NT rows with zero consumption. Never return a "Celkem" (total) row.
- Copy numbers exactly as printed. Use null when a value is not in the document.
- If the document is not an electricity invoice, return {"is_electricity_invoice": false} and nothing else."""


VODA_PROMPT_VERSION = 1
SYSTEM_VODA = """You extract data from Czech water invoices (faktura za vodné a stočné) that were converted to Markdown.
Return ONLY one JSON object, no prose, no code fence, with exactly these keys:

{
  "is_water_invoice": true or false,       // false for gas or electricity invoices, contracts, advance schedules without consumption
  "supplier": string,                      // the supplier company (Dodavatel), e.g. "Vodovody a kanalizace Město, a.s."
  "invoice_number": string or null,        // číslo dokladu / faktury
  "issue_date": "YYYY-MM-DD",              // datum vystavení daňového dokladu
  "billing_start": "YYYY-MM-DD",           // first day of the measured / billed period (Od)
  "billing_end": "YYYY-MM-DD",             // last day (Do)
  "total_m3": number,                      // billed water in m3 (množství for Vodné); vodné and stočné bill the same water, never add them
  "total_cost_czk": number or null,        // total INCLUDING VAT (Celkem za doklad vč. DPH / Fakturace celkem), before subtracting advances
  "readings": [                            // one entry per row of the meter table (Hodnoty měření)
    {
      "meter_number": string or null,      // výrobní číslo vodoměru
      "start": "YYYY-MM-DD",
      "end": "YYYY-MM-DD",
      "meter_start_m3": number,            // PZ, počáteční stav
      "meter_end_m3": number,              // KZ, konečný stav
      "m3": number,                        // spotřeba
      "reading_type": "distributor" | "estimate" | "self" | "unknown"
    }
  ]
}

Rules:
- Czech numbers use a space as thousands separator and a comma as decimal mark: "1 122,00" -> 1122.0, "22,0000" -> 22.
- Czech dates: "28.5.2024" -> "2024-05-28".
- Copy numbers exactly as printed. Use null when a value is not in the document.
- If the document is not a water invoice, return {"is_water_invoice": false} and nothing else."""

# commodity -> (prompt, prompt version, flag key, total key, register start/end keys, consumption key)
SPECS = {
    'plyn': (SYSTEM, PROMPT_VERSION, 'is_gas_invoice', 'total_kwh', 'meter_start_m3', 'meter_end_m3', 'kwh'),
    'elektrina': (SYSTEM_EL, EL_PROMPT_VERSION, 'is_electricity_invoice', 'total_kwh', 'meter_start_kwh', 'meter_end_kwh', 'kwh'),
    'voda': (SYSTEM_VODA, VODA_PROMPT_VERSION, 'is_water_invoice', 'total_m3', 'meter_start_m3', 'meter_end_m3', 'm3'),
}


def cache_suffix(commodity):
    """Cache file suffix; gas keeps the name it had before other commodities existed."""
    version = SPECS[commodity][1]
    return {'plyn': f'v{version}', 'elektrina': f'el.v{version}', 'voda': f'voda.v{version}'}[commodity]


def to_internal(data, commodity):
    """Map electricity / water output onto the gas schema: registers summed per period (VT + NT), unit stays, factors 1."""
    _, _, flag, total_key, start_key, end_key, amount_key = SPECS[commodity]
    data['is_invoice'] = bool(data.get(flag))
    data['total_kwh'] = cz_number(data.get(total_key))
    data['total_cost_czk'] = cz_number(data.get('total_cost_czk'))
    merged = {}
    for r in data.get('readings') or []:
        for key in (start_key, end_key, amount_key):
            r[key] = cz_number(r.get(key))
        key = (r.get('start'), r.get('end'), r.get('meter_number'))
        m = merged.setdefault(key, {'meter_number': r.get('meter_number'), 'start': r.get('start'), 'end': r.get('end'),
                                    'meter_start_m3': 0.0, 'meter_end_m3': 0.0, 'kwh': 0.0, 'tariffs': [],
                                    'reading_type': r.get('reading_type'), 'volume_coef': 1, 'calorific_value': 1})
        m['tariffs'].append(r.get('tariff'))
        for src, dst in ((start_key, 'meter_start_m3'), (end_key, 'meter_end_m3'), (amount_key, 'kwh')):
            m[dst] = None if m[dst] is None or r.get(src) is None else m[dst] + r[src]
    for m in merged.values():
        m['volume_m3'] = m['kwh']
    data['readings'] = list(merged.values())
    return data


# Distinctive words of each commodity's invoices. Counted as distinct patterns, so a marketing line about
# electricity on a gas invoice does not outweigh the meter table.
SIGNALS = {
    'plyn': [r'zemní(ho)? plyn', r'plynoměr', r'\bEIC\b', r'27ZG', r'spalné teplo', r'(objemový|přepočtový) koeficient', r'GasNet', r'odběr plynu'],
    'elektrina': [r'elektroměr', r'\bEAN\b', r'859182', r'jistič', r'distribuční sazb', r'VT/T1|vysoký tarif|\bVT\b', r'silová elektřina', r'dodávk[ay] elektřiny'],
    'voda': [r'vodné', r'stočné', r'vodoměr', r'spotřeba vody', r'vodovod', r'kanalizac', r'pitná voda'],
}


def detect_commodity(markdown):
    """'plyn', 'elektrina', 'voda', or None when the text gives no clear answer."""
    scores = {c: sum(bool(re.search(p, markdown, re.IGNORECASE)) for p in pats) for c, pats in SIGNALS.items()}
    best = max(scores, key=scores.get)
    ranked = sorted(scores.values(), reverse=True)
    if ranked[0] >= 2 and ranked[0] > ranked[1]:
        return best
    return None


CLASSIFY = """Which utility does this Czech document bill? Answer with exactly one word:
plyn (natural gas), elektrina (electricity), voda (water and sewage), or jine (anything else: contract, power of attorney, other)."""


def classify(markdown, llm):
    """Language-model fallback for detect_commodity."""
    messages = [{'role': 'system', 'content': CLASSIFY}, {'role': 'user', 'content': markdown[:12000]}]
    answer = llm.chat(messages, max_tokens=5).strip().lower()
    for c in ('plyn', 'elektrina', 'voda'):
        if answer.startswith(c[:4]):
            return c
    return None


def parse_json(text):
    text = re.sub(r'^```(?:json)?|```$', '', text.strip(), flags=re.MULTILINE)
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end < start:
        raise ValueError('no JSON object in model output')
    return json.loads(text[start:end + 1])


def cz_number(value):
    """Accept a number the model left as Czech-formatted text ("9 703,21 kWh")."""
    if value is None or isinstance(value, (int, float)):
        return value
    cleaned = re.sub(r'[^\d,.\-]', '', str(value).replace(' ', '')).replace(',', '.')
    try:
        return float(cleaned)
    except ValueError:
        return None


def normalize(data):
    for key in ('total_kwh', 'total_cost_czk'):
        data[key] = cz_number(data.get(key))
    for r in data.get('readings') or []:
        for key in ('meter_start_m3', 'meter_end_m3', 'volume_m3', 'volume_coef', 'calorific_value', 'kwh'):
            r[key] = cz_number(r.get(key))
    return data


def extract(markdown, llm, retries=1, commodity='plyn', document=None):
    """Structured invoice data; 'is_invoice' says whether the document is a bill for that commodity.
    document: path of the file itself, for a model that reads files (Claude); markdown is then unused."""
    prompt = SPECS[commodity][0]
    if document:
        prompt = prompt.replace(' that were converted to Markdown', '')
        user = 'Extract the data from the attached invoice.'
    else:
        user = 'Invoice in Markdown:\n\n' + markdown[:MAX_CHARS]
    messages = [{'role': 'system', 'content': prompt}, {'role': 'user', 'content': user}]
    files = {'document': document} if document else {}
    last_error = None
    for _ in range(retries + 1):
        output = llm.chat(messages, max_tokens=4000, **files)
        try:
            parsed = parse_json(output)
            if commodity == 'plyn':
                parsed = normalize(parsed)
                parsed['is_invoice'] = bool(parsed.get('is_gas_invoice'))
                return parsed
            return to_internal(parsed, commodity)
        except (ValueError, json.JSONDecodeError) as err:
            last_error = err
            messages += [
                {'role': 'assistant', 'content': output},
                {'role': 'user', 'content': f'That was not valid JSON ({err}). Return only the JSON object.'},
            ]
    raise RuntimeError(f'model did not return valid JSON: {last_error}')


PLACE_VERSION = 1
PLACE_PROMPT = """From this Czech utility invoice return ONLY a JSON object {"address": string or null}:
the address of the supply point (odběrné místo, adresa odběrného místa, místo spotřeby, objekt, adresa odběru),
written as printed, e.g. "Dlouhá 540/12, 110 00 Praha".
NOT the customer's address, the mailing address (zasílací / korespondenční adresa) or the supplier's address."""

# Supply point identifiers: EIC for gas, EAN for electricity, the water company's consumption number.
PLACE_ID = {
    'plyn': re.compile(r'\b(27ZG[0-9A-Z]{12})\b'),
    'elektrina': re.compile(r'\b(8\s?5\s?9\s?1\s?8\s?2(?:\s?\d){12})\b'),
    'voda': re.compile(r'(?:Číslo odběru|č\. objektu)\s*:?\s*(\d{4,})', re.IGNORECASE),
}


def place_id(markdown, commodity):
    """Most frequent supply point identifier in the text, or None (some PDFs lose it in conversion)."""
    found = [re.sub(r'\s', '', m) for m in PLACE_ID[commodity].findall(markdown)]
    return max(set(found), key=found.count) if found else None


def place_address(markdown, llm):
    messages = [{'role': 'system', 'content': PLACE_PROMPT}, {'role': 'user', 'content': markdown[:20000]}]
    try:
        address = parse_json(llm.chat(messages, max_tokens=120)).get('address')
    except (ValueError, json.JSONDecodeError):
        return None
    return re.sub(r'\s+', ' ', address).strip(' ,') if address else None


PROFILE = """Look at the attached Czech document and return ONLY a JSON object, no prose:
{
  "commodity": "plyn" | "elektrina" | "voda" | "jine",  // what it bills: natural gas, electricity, water and sewage (vodné a stočné), or anything else (contract, power of attorney, other)
  "place_id": string or null,  // supply point identifier: EIC for gas (27ZG…), EAN for electricity (18 digits, 859182…), the water company's číslo odběru / číslo objektu
  "address": string or null    // address of the supply point (odběrné místo, adresa odběrného místa, místo spotřeby, objekt), as printed,
                               // e.g. "Dlouhá 540/12, 110 00 Praha"; NOT the customer's, mailing (zasílací / korespondenční) or supplier's address
}"""


def profile(llm, document):
    """Commodity and supply point of a file in one request, for a model that reads files (Claude)."""
    messages = [{'role': 'system', 'content': PROFILE}, {'role': 'user', 'content': 'Answer for the attached document.'}]
    data = parse_json(llm.chat(messages, max_tokens=300, document=document))
    commodity = data.get('commodity') if data.get('commodity') in SPECS else None
    address = data.get('address')
    pid = data.get('place_id')
    return {'commodity': commodity,
            'place': {'id': re.sub(r'\s', '', str(pid)) if pid else None,
                      'address': re.sub(r'\s+', ' ', address).strip(' ,') if address else None}}


def address_key(address):
    """'Dlouhá 540/12, 110 00 Praha' and 'Dlouhá 540 12, Praha' -> 'dlouha 540/12'."""
    import unicodedata
    if not address:
        return None
    plain = unicodedata.normalize('NFKD', address).encode('ascii', 'ignore').decode().lower()
    m = re.search(r'([a-z][a-z.]*(?:\s[a-z][a-z.]*)*)\s+(\d+[a-z]?)(?:\s*[/ ]\s*(\d+[a-z]?))?\b', plain)
    if not m:
        return plain.strip()
    return f'{m.group(1)} {m.group(2)}' + (f'/{m.group(3)}' if m.group(3) and len(m.group(3)) < 4 else '')


NOT_INVOICE_LABELS = re.compile(r'odběrn|smluvn|smlouv|zákazn|variabiln|s číslem|EIC', re.IGNORECASE)


def check_invoice_number(data, markdown):
    """Drop an invoice number that is not in the document or that is labelled as another identifier there."""
    number = data.get('invoice_number')
    if not number:
        return data
    contexts = [markdown[max(0, m.start() - 60):m.start()] for m in re.finditer(re.escape(str(number)), markdown)]
    if not contexts or any(NOT_INVOICE_LABELS.search(c.splitlines()[-1] if c.splitlines() else c) for c in contexts):
        data['invoice_number'] = None
    return data
