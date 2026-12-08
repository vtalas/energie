# Energie

Desktopová aplikace na spotřebu plynu, elektřiny a vody z faktur. Přetáhnete do ní faktury v PDF (v režimu Claude i fotky v JPEG, PNG nebo HEIC z iPhonu a skeny) a ona:

1. pozná, jestli jde o plyn, elektřinu nebo vodu (a smlouvy či zálohové listy odmítne),
2. vytáhne z faktury období, stavy měřidla, spotřebu a cenu,
3. zařadí soubor do knihovny `<komodita>/<rok>/` a pozná duplicity,
4. přepočítá report: spotřeba po obdobích a letech, cena za jednotku, chybějící období a odhad spotřeby v nich.

Faktury může číst jedno ze dvou:

- **Tento Mac** (výchozí): z PDF se vytáhne text s tabulkami a malý jazykový model z něj vyčte údaje. Žádná faktura ani číslo z ní neodchází ven. Chce Apple Silicon a asi 3 GB na disku. Čte jen PDF s textovou vrstvou, tedy faktury stažené z portálu dodavatele nebo poslané e-mailem, ne fotky a skeny.
- **Claude** (Anthropic): faktura se pošle do Claude API, které čte PDF, fotky i skeny přímo a přesněji než lokální model. Instalace má kolem 130 MB a běží na jakémkoli Macu s macOS 14, potřebuje ale API klíč a za čtení se platí. S výchozím modelem Haiku 5.5 vyjde celý archiv desítek faktur na pár korun.

Přepíná se v **Nastavení**. Rozdíly a proč to tak je: [Jak se faktury čtou a proč takhle](#jak-se-faktury-čtou-a-proč-takhle) a [Technologie a proč takové nároky](#technologie-a-proč-takové-nároky).

## Instalace

**Instalátor na dvojklik:**

1. Stáhněte [Energie-instalator.zip](https://github.com/vtalas/energie/releases/latest/download/Energie-instalator.zip) a rozbalte ho, pokud ho Safari nerozbalil sám.
2. Dvakrát klikněte na **Instalovat Energie.command**. Otevře se Terminál, popíše, co bude dělat, a počká na Enter.
3. Poprvé macOS soubor zablokuje hláškou, že nemůže ověřit vývojáře. Instalátor není podepsaný certifikátem Apple Developer ID, který stojí 99 USD ročně. Otevřete **Nastavení systému → Soukromí a zabezpečení**, sjeďte dolů k hlášce o „Instalovat Energie.command“ a klikněte na **Otevřít přesto**. Potom na soubor klikněte znovu.

**Nebo jedním příkazem v Terminálu**, bez kroku s Nastavením:

```bash
curl -fsSL https://raw.githubusercontent.com/vtalas/energie/main/install.sh | zsh
```

Obě cesty spouštějí stejný skript [`install.sh`](install.sh). Poprvé trvá 5 až 10 minut, na konci se otevře aplikace Energie.

### Co instalátor dělá na pozadí

Nic se neinstaluje systémově, heslo správce není potřeba a všechno jde do `~/Library/Application Support/Energie/app`.

1. **Kontrola Macu:** Apple Silicon, macOS 14 nebo novější, aspoň 8 GB paměti a 5 GB volného místa. Když něco chybí, skončí s vysvětlením a nic nestáhne.
2. **Python:** stáhne [uv](https://docs.astral.sh/uv/) od Astral (jeden soubor, do `…/Energie/bin`). Přes uv pak stáhne Python 3.12. Python, který už na Macu je, nepoužívá ani nemění.
3. **Aplikace:** stáhne zdrojový kód z tohoto repozitáře (větev `main`, archiv z GitHubu).
4. **Knihovny:** vytvoří Python prostředí a nainstaluje do něj balíčky z PyPI: `requirements.txt` (aplikace: FastAPI, pywebview, klient Claude API, pdfplumber pro čtení PDF) a `requirements-local.txt` (MLX pro lokální model). S `--claude` jen první z nich.
5. **Jazykový model** (ne s `--claude`): stáhne z Hugging Face `mlx-community/Qwen3-4B-Instruct-2507-4bit` (asi 2,3 GB) do běžné cache `~/.cache/huggingface`.
6. **Aplikace v Docku:** vytvoří `~/Applications/Energie.app`, malý spouštěč nainstalovaného Pythonu s ikonou, a otevře ji.

V lokálním režimu po instalaci aplikace internet nepotřebuje. Faktury, převedený text ani výsledky Mac neopouštějí: převod i model běží lokálně a server aplikace poslouchá jen na `127.0.0.1`.

### Požadavky

Plně lokální varianta (výchozí):

- Mac s Apple Silicon (M1 a novější).
- macOS 14 Sonoma nebo novější.
- Paměť: aspoň 8 GB, doporučeno 16 GB.
- Místo na disku: instalace zabere asi 3 GB, z toho jazykový model 2,3 GB. Instalátor chce 5 GB volných kvůli rezervě.
- Internet jen pro instalaci. Pak všechno běží offline a faktury Mac neopouštějí.

Proč zrovna tohle, vysvětluje sekce [Technologie a proč takové nároky](#technologie-a-proč-takové-nároky). Na slabším Macu nebo na Macu s Intelem jde faktury nechat číst [Claude](#claude-místo-lokálního-čtení). Pak stačí macOS 14 a 2 GB volného místa:

```bash
curl -fsSL https://raw.githubusercontent.com/vtalas/energie/main/install.sh | zsh -s -- --claude
```

Taková instalace vynechá lokální model a aplikace se po spuštění rovnou zeptá na API klíč. (`--remote` je starší název téhož.)

### Aktualizace a odinstalace

- **Aktualizace:** spusťte instalátor znovu (dvojklik nebo příkaz). Stáhne nový kód a doinstaluje, co chybí. Nastavení, cache i knihovna faktur zůstanou. Instalace z doby před prosincem 2026 měly navíc docling (asi 2,6 GB), aktualizace ho smaže.
- **Odinstalace:** `~/Library/Application\ Support/Energie/app/scripts/uninstall.sh`. Odstraní aplikaci a její Python prostředí, s `--all` i nastavení, cache a reporty. Knihovna s fakturami zůstane vždy.

## Spuštění

- `Energie.app` ze Spotlightu nebo ze složky `~/Applications`.
- Bez aplikace: `.venv/bin/python -m energie.app`, případně s `--browser` v prohlížeči na `http://127.0.0.1:8765`.

## Vývoj

```bash
git clone https://github.com/vtalas/energie && cd energie
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-local.txt
.venv/bin/python -m energie.app --browser
scripts/make_app.sh                        # ~/Applications/Energie.app z tohoto checkoutu
ENERGIE_SOURCE=$PWD zsh install.sh         # vyzkoušet instalátor na lokálním commitu
```

Jazykový model (`mlx-community/Qwen3-4B-Instruct-2507-4bit`, asi 2,3 GB) se stáhne z Hugging Face při prvním použití.

## Knihovna

Knihovna je obyčejná složka, kterou jde procházet i ve Finderu. Při prvním spuštění se aplikace zeptá, kde má být: nabídne `~/Energie`, nebo si vyberete jinou. Aplikace čte jen tuhle složku, a to až při importu nebo po kliknutí na **Přepočítat**, nikdy při startu. Složky jako Dokumenty, Plocha nebo Dropbox macOS chrání a u každé aplikace se na přístup zeptá, proto výchozí `~/Energie` leží mimo ně. Faktury z jiné složky (třeba z Dropboxu) se do knihovny dostanou přetažením, klidně celé složky najednou.

```
energie/
├── plyn/2024/…pdf      plyn/odecty.csv
├── el/2024/…pdf|jpg    el/odecty.csv
└── voda/2024/…heic     voda/odecty.csv
```

- Rok složky je rok začátku zúčtovacího období.
- Soubor, který už v knihovně je (stejný obsah), se znovu nezkopíruje.
- Soubory přidané ručně ve Finderu se načtou po kliknutí na **Přepočítat**.
- Složku knihovny jde změnit tlačítkem **Změnit** v hlavičce.

Nastavení, cache a reporty jsou v `~/Library/Application Support/Energie/` (`config.json`, `cache/`, `reports/<komodita>/`). V `config.json` jde změnit, kdo faktury čte (`reader`: `local` nebo `claude`, `claude_model`), a lokální model (`model`).

## Ruční odečty

Když se v době, za kterou chybí faktura, měnilo měřidlo, nejde spotřebu z faktur spočítat a aplikace ji odhadne. Přesné číslo dá soubor `odecty.csv` ve složce komodity se stavy z portálu distributora nebo z protokolu o výměně:

```
datum;plynomer;stav_m3;poznamka
15.6.2021;12345678;19012;demontáž
15.6.2021;87654321;0;montáž
```

Pro elektřinu jsou sloupce `datum;elektromer;stav_kwh`, pro vodu `datum;vodomer;stav_m3`.

## Jak se faktury čtou a proč takhle

Lokální model potřebuje dostat fakturu jako text a tabulky jako tabulky. Z PDF je vytáhne [pdfplumber](https://github.com/jsvine/pdfplumber): přečte textovou vrstvu PDF, podle čar a zarovnání složí tabulky a zbytek stránky nechá jako text. Nepotřebuje žádný model, má pár MB a faktura trvá pod sekundu. Fotka nebo sken textovou vrstvu nemá, takže je lokálně přečíst nejde a aplikace poradí přepnout na Claude.

Do prosince 2026 tu tuhle práci dělal [docling](https://github.com/docling-project/docling) od IBM Research (layout model, TableFormer na tabulky, OCR na skeny), přes docling-serve ve vlastním prostředí o 2,6 GB. Na fakturách ale vyšel hůř než pdfplumber, a tak z aplikace zmizel.

### Srovnání převodníků a Claude

Měřeno na 40 skutečných fakturách (plyn, elektřina, voda; 153 stran, všechny s textovou vrstvou) skriptem [`scripts/benchmark.py`](scripts/benchmark.py). HTML report se všemi chybami vytvoří [`scripts/benchmark_report.py`](scripts/benchmark_report.py) (`--anonymize` pro verzi bez názvů souborů a částek). Převodníky dávají Markdown, který čte stejný lokální model se stejným zadáním. Claude dostává samotné PDF. Ručně ověřené hodnoty nemáme, za referenci slouží Claude Opus 5.5: se Sonnetem 5.5 se shodl ve všech polích, všechny jeho údaje prošly aritmetickou kontrolou a všechna jeho čísla v PDF opravdu stojí. „Věcně správně“ znamená shodu s referencí v období, čísle faktury a počtu řádků odečtů a v celkové spotřebě a ceně s tolerancí 0,5 % (useknuté haléře nebo desetiny kWh se nepočítají jako chyba).

- **Claude Sonnet 5.5:** 40/40 faktur věcně správně, 3 s na fakturu, 0,03 USD na fakturu.
- **Claude Haiku 5.5:** 39/40, 4 s, 0,002 USD.
- **Claude Opus 5.5 (reference):** 5 s, 0,07 USD.
- **Mistral OCR 4.1 + lokální model:** 35/40, 15 s, 0,015 USD (OCR).
- **pdfplumber + lokální model:** 33/40, 10 s, zdarma. Tohle používá aplikace.
- **MarkItDown + lokální model:** 33/40, 10 s, zdarma.
- **PyMuPDF4LLM + lokální model:** 31/40, 11 s, zdarma.
- **docling + lokální model:** 27/40, 10 s + převod, zdarma.
- **docling s Granite Docling V2 2B + lokální model:** 26/40, kolem 100 s na fakturu. Granite Docling je vizuálně-jazykový model, který čte obraz stránky místo textové vrstvy.
- **holý text z PDF + lokální model:** 17/40, 8 s, zdarma.
- **docling s Granite Docling V2 500M + lokální model:** 15/40, kolem 30 s.
- **docling s Granite-Docling V1 258M + lokální model:** 1/39 (jedna faktura nedala platný výstup), kolem 45 s. V tabulkách přehazuje sloupce a vynechává text.

Co z toho plyne:

- Lokální model potřebuje dostat tabulky jako tabulky. Z holého textu nenajde u vodních faktur číslo faktury a plete si částky. Na to stačí lehké knihovny bez AI, docling si tu nevede lépe. Jeho typická chyba byla jiné číslo místo čísla faktury.
- Číst stránku jako obrázek (Granite Docling) se u PDF s textovou vrstvou nevyplatí: model text, který v PDF přesně je, přepisuje znovu, přidá chyby a trvá řádově déle.
- Chyby lokálního modelu jsou hlavně záměny částek (celková cena za jiný řádek faktury) a řádu (61 000 kWh místo 61). Aritmetická kontrola z nich chytí jen část.
- Claude čte PDF přímo a spolehlivě. Haiku za pár haléřů na fakturu dopadl skoro stejně jako Opus, a proto je výchozí.
- Docling má smysl u skenů bez textové vrstvy, vzorců a složitých tabulek. Na naskenovaném českém návodu přečetl jeho OCR text skoro bez chyby, kde pdfplumber nevrátí nic. Faktury z portálů dodavatelů ale textovou vrstvu mají, a na fotky a skeny je tu Claude.

## Technologie a proč takové nároky

V lokálním režimu projde každá faktura pěti kroky. Neuronovou síť potřebuje jen jeden z nich, a ten určuje nároky:

1. **PDF → text: [pdfplumber](https://github.com/jsvine/pdfplumber)**, viz [Jak se faktury čtou a proč takhle](#jak-se-faktury-čtou-a-proč-takhle). Výsledkem je Markdown se zachovanými tabulkami. Čte textovou vrstvu PDF, bez modelu, za zlomek sekundy.
2. **Rozpoznání komodity:** podle typických slov (EIC a plynoměr, EAN a elektroměr, vodné a stočné). Jazykový model rozhoduje, jen když slova nestačí.
3. **Text → data: jazykový model [Qwen3-4B-Instruct](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)** (Alibaba, licence Apache 2.0) ve [4bitové verzi pro MLX](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit). Pro každou komoditu má vlastní zadání a vrací JSON: období, stavy měřidla, spotřebu, cenu a adresu odběrného místa. Model má 4 miliardy parametrů. Ve 4 bitech zabírá 2,3 GB a s textem faktury (až 12 tisíc tokenů) potřebuje kolem 3 GB paměti. Proto aspoň 8 GB paměti: model a macOS se musí vejít najednou.
4. **Kontrola:** obyčejný Python. Model jen čte, nic nepočítá. Skript ověří aritmetiku každé faktury (konečný − počáteční stav, m³ × koeficient × spalné teplo = kWh u plynu, součet řádků) a opraví typické chyby modelu (záměna MWh a kWh, ztracená desetinná čárka v ceně).
5. **Analýza a report:** obyčejný Python, deterministicky.
   - mezery v pokrytí fakturami,
   - spotřeba v mezeře podle rozdílu stavů měřidla, pokud je měřidlo stejné,
   - odhad podle stejných měsíců v ostatních letech nebo podle průměrné denní spotřeby, pokud se měřidlo měnilo,
   - skoky stavu měřidla, překrývající se a duplicitní faktury,
   - kontrola odběrného místa,
   - roční součty a cena za kWh nebo m³.

   Report je jedna HTML stránka s grafy v SVG, bez externích požadavků.

**Proč Apple Silicon:** model běží přes [MLX](https://github.com/ml-explore/mlx), framework od Applu pro grafický čip Apple Silicon. Procesor a grafika tam sdílejí jednu paměť, takže 2,3GB model nemusí nikam kopírovat. Na Macu s M5 Pro trvá jedna faktura zhruba 10 s (převod pod sekundu, čtení 5 až 10 s). Intel Macy MLX nemají a samotný procesor by byl řádově pomalejší. Pro ně je [Claude](#claude-místo-lokálního-čtení).

**Proč lokálně:** faktury jsou osobní údaje: jméno, adresa, čísla odběrných míst, spotřeba. Lokálně je nikdo jiný nevidí a nic to nestojí. Malý model na tak úzkou úlohu stačí, protože text má jasnou strukturu a čísla hlídá aritmetická kontrola.

**Cache:** převod i čtení se ukládají podle hashe PDF. Přepočet celé knihovny proto trvá jednotky sekund a model pracuje jen s novými fakturami.

**Aplikace:** server FastAPI, který poslouchá jen na `127.0.0.1` a chrání se tokenem proti požadavkům z jiných webů. K němu jedna HTML stránka v nativním okně macOS přes [pywebview](https://pywebview.flowrl.com/) (WebKit). Electron by k Pythonu přidal Node a vlastní Chromium (~150 MB) a Python by stejně musel běžet vedle. Stejná stránka jde otevřít i v prohlížeči, takže by ji šlo zabalit do Electronu bez přepisování.

**Instalace:** [uv](https://docs.astral.sh/uv/) stáhne Python i balíčky do jednoho prostředí aplikace.

## Claude místo lokálního čtení

V **Nastavení → Kdo čte faktury → Claude** jde každá faktura (PDF, fotka nebo sken) do [Claude API](https://platform.claude.com/docs/en/build-with-claude/pdf-support). Lokální model se nespouští.

- **Klíč:** založte si účet na [console.anthropic.com](https://console.anthropic.com), nabijte kredit a vytvořte API klíč. Vloží se do Nastavení. Když pole zůstane prázdné, použije se proměnná `ANTHROPIC_API_KEY` nebo přihlášení přes `ant auth login`.
- **Model:** výchozí je Claude Haiku 5.5: ve [srovnání](#srovnání-převodníků-a-claude) přečetl 39 ze 40 faktur věcně správně za 0,002 USD na fakturu. Sonnet 5.5 a Opus 5.5 přečetly všech 40, stojí ale zhruba 16× a 35× víc. Na fakturu jdou dva požadavky: typ faktury s odběrným místem a pak data. Soubor se mezi nimi drží v cache API, takže se podruhé platí jen desetina. Stránka PDF je zhruba 3 až 5 tisíc vstupních tokenů.
- **Data:** Anthropic data poslaná přes API ve výchozím stavu [nepoužívá k trénování](https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training) a [maže je do 30 dnů](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data). Odchází ale celá faktura se jménem, adresou a čísly odběrných míst, a Nastavení to napíše, než režim zapnete.
- **Cache:** výsledky se ukládají podle hashe souboru a modelu, takže přepočet knihovny Claude znovu neplatí.

Fotky se před odesláním zmenší na 2 400 px a HEIC nebo TIFF se převedou na JPEG vestavěným `sips` z macOS.

## Jiný model přes API

Lokální model jde nahradit jakýmkoli API kompatibilním s OpenAI (`…/v1/chat/completions`): OpenAI, OpenRouter, nebo Ollama či LM Studio na jiném počítači v síti (`http://pocitac:11434/v1`). Nastavuje se v **Nastavení** u volby **Tento Mac**. Vyzkoušené je to s `mlx_lm.server`, kde výsledky sedí s lokálním během. Jiné modely by měly fungovat také, zadání chce jen JSON, ale ověřené nejsou. PDF se dál převádí na text lokálně.

**Co odejde z Macu:** text faktury, tedy jméno, adresa, čísla odběrných míst, spotřeba a ceny. Aplikace to v Nastavení napíše, než to zapnete. Klíč se ukládá do `~/Library/Application Support/Energie/config.json` s právy jen pro vás.

S modelem venku aplikace nepotřebuje Apple Silicon ani model na disku, stačí jí instalace `--claude` (kolem 130 MB). Pro většinu lidí je ale jednodušší rovnou [Claude](#claude-místo-lokálního-čtení): umí i fotky a skeny.

## Příkazová řádka

```bash
.venv/bin/python -m energie ~/…/energie --out out-all     # celá knihovna, komodita se rozpozná u každého PDF
.venv/bin/python -m energie ~/…/energie/el --out out-el    # jen elektřina
.venv/bin/python -m energie <PDF…> --komodita voda         # bez rozpoznávání
.venv/bin/python -m energie <PDF nebo fotky…> --claude     # čte Claude Haiku 5.5 (klíč z ANTHROPIC_API_KEY)
.venv/bin/python -m energie <…> --claude claude-opus-5-5   # jiný model Claude
```

Jiný model přes API z příkazové řádky:

```bash
.venv/bin/python -m energie <PDF…> --llm-url https://api.openai.com/v1 --model gpt-4.1-mini --llm-key …
```

Klíč jde předat i přes proměnnou `ENERGIE_LLM_KEY`.

Výstupem je `report.html` (offline, bez externích požadavků), `obdobi.csv` a `roky.csv`; s více komoditami v podsložkách `plyn/`, `el/`, `voda/`. `--refresh` vynutí novou extrakci.

## Známá omezení

- Lokálně jdou číst jen PDF s textovou vrstvou. Fotky a skeny čte Claude.
- Tabulku bez vnitřních čar (třeba odečty ve starších fakturách 3E) slije pdfplumber do jedné buňky a lokální model pak plete stavy měřidla s jeho číslem. Celková spotřeba a cena se čtou zvlášť, chybné řádky ohlásí aritmetická kontrola v reportu. Přesně je přečte Claude. Tady byl docling s TableFormerem lepší.
- Roční součty rozkládají každé období rovnoměrně do dnů. Dlouhé zúčtovací období přes Nový rok tak rozdělí topnou sezónu jen přibližně.
- Malý model občas zamění typ odečtu (odhad vs. odečet distributorem). Čísla hlídá aritmetická kontrola, typ odečtu ne.
- Některá PDF (ČEZ) mají číslo faktury jen v zakódovaném fontu. Faktury se proto párují podle období a spotřeby, ne podle čísla.
- `Energie.app` spouští Python ze složky, ze které vznikla. Po přesunutí checkoutu je potřeba znovu `scripts/make_app.sh`.
