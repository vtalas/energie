# Energie

Desktopová aplikace na spotřebu plynu, elektřiny a vody z faktur. Přetáhnete do ní faktury v PDF nebo jako fotky (JPEG, PNG, HEIC z iPhonu) a ona:

1. pozná, jestli jde o plyn, elektřinu nebo vodu (a smlouvy či zálohové listy odmítne),
2. vytáhne z faktury období, stavy měřidla, spotřebu a cenu,
3. zařadí soubor do knihovny `<komodita>/<rok>/` a pozná duplicity,
4. přepočítá report: spotřeba po obdobích a letech, cena za jednotku, chybějící období a odhad spotřeby v nich.

Faktury může číst jedno ze dvou:

- **Tento Mac** (výchozí): docling a malý jazykový model běží lokálně, žádná faktura ani číslo z ní neodchází ven. Chce Apple Silicon a asi 5 GB na disku.
- **Claude** (Anthropic): faktura se pošle do Claude API, které čte PDF i fotky přímo. Instalace má kolem 130 MB a běží na jakémkoli Macu s macOS 14, potřebuje ale API klíč a za čtení se platí (celý archiv desítek faktur vychází na jednotky dolarů nebo méně).

Přepíná se v **Nastavení**. Rozdíly a proč to tak je: [K čemu je docling](#k-čemu-je-docling) a [Technologie a proč takové nároky](#technologie-a-proč-takové-nároky).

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

1. **Kontrola Macu:** Apple Silicon, macOS 14 nebo novější, aspoň 8 GB paměti a 10 GB volného místa. Když něco chybí, skončí s vysvětlením a nic nestáhne.
2. **Python:** stáhne [uv](https://docs.astral.sh/uv/) od Astral (jeden soubor, do `…/Energie/bin`). Přes uv pak stáhne Python 3.12. Python, který už na Macu je, nepoužívá ani nemění.
3. **Aplikace:** stáhne zdrojový kód z tohoto repozitáře (větev `main`, archiv z GitHubu).
4. **Knihovny:** vytvoří dvě oddělená Python prostředí a nainstaluje do nich balíčky z PyPI: `requirements.txt` (aplikace: FastAPI, pywebview, klient Claude API), `requirements-local.txt` (MLX pro lokální model) a `requirements-docling.txt` (docling-serve pro převod PDF). Dohromady asi 2,5 GB. S `--claude` jen první z nich.
5. **Jazykový model** (ne s `--claude`): stáhne z Hugging Face `mlx-community/Qwen3-4B-Instruct-2507-4bit` (asi 2,3 GB) do běžné cache `~/.cache/huggingface`. Modely pro převod PDF si docling stáhne sám při prvním importu.
6. **Aplikace v Docku:** vytvoří `~/Applications/Energie.app`, malý spouštěč nainstalovaného Pythonu s ikonou, a otevře ji.

V lokálním režimu po instalaci aplikace internet nepotřebuje. Faktury, převedený text ani výsledky Mac neopouštějí: docling-serve i model běží lokálně a server aplikace poslouchá jen na `127.0.0.1`.

### Požadavky

Plně lokální varianta (výchozí):

- Mac s Apple Silicon (M1 a novější).
- macOS 14 Sonoma nebo novější.
- Paměť: aspoň 8 GB, doporučeno 16 GB.
- Místo na disku: instalace zabere asi 5 GB (Python a knihovny 2,5 GB, jazykový model 2,3 GB; modely pro převod PDF, pár stovek MB, se stáhnou při prvním importu). Instalátor chce 10 GB volných kvůli rezervě.
- Internet jen pro instalaci a první import. Pak všechno běží offline a faktury Mac neopouštějí.

Proč zrovna tohle, vysvětluje sekce [Technologie a proč takové nároky](#technologie-a-proč-takové-nároky). Na slabším Macu nebo na Macu s Intelem jde faktury nechat číst [Claude](#claude-místo-lokálního-čtení). Pak stačí macOS 14 a 2 GB volného místa:

```bash
curl -fsSL https://raw.githubusercontent.com/vtalas/energie/main/install.sh | zsh -s -- --claude
```

Taková instalace vynechá docling i lokální model a aplikace se po spuštění rovnou zeptá na API klíč. (`--remote` je starší název téhož.)

### Aktualizace a odinstalace

- **Aktualizace:** spusťte instalátor znovu (dvojklik nebo příkaz). Stáhne nový kód a doinstaluje, co chybí. Nastavení, cache i knihovna faktur zůstanou.
- **Odinstalace:** `~/Library/Application\ Support/Energie/app/scripts/uninstall.sh`. Odstraní aplikaci a její Python prostředí, s `--all` i nastavení, cache a reporty. Knihovna s fakturami zůstane vždy.

## Spuštění

- `Energie.app` ze Spotlightu nebo ze složky `~/Applications`.
- Bez aplikace: `.venv/bin/python -m energie.app`, případně s `--browser` v prohlížeči na `http://127.0.0.1:8765`.
- V lokálním režimu převádí PDF a fotky [docling-serve](https://github.com/docling-project/docling-serve) na `http://127.0.0.1:5002`. Aplikace si ho spustí sama, když je potřeba (`scripts/start_docling.sh`). V režimu Claude se docling nespouští vůbec.

## Vývoj

```bash
git clone https://github.com/vtalas/energie && cd energie
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-local.txt
python3 -m venv .venv-docling && .venv-docling/bin/pip install -r requirements-docling.txt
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

Nastavení, cache a reporty jsou v `~/Library/Application Support/Energie/` (`config.json`, `cache/`, `reports/<komodita>/`). V `config.json` jde změnit, kdo faktury čte (`reader`: `local` nebo `claude`, `claude_model`), adresu docling-serve (`docling_url`), skript, který ho spouští (`docling_start`), a lokální model (`model`).

## Ruční odečty

Když se v době, za kterou chybí faktura, měnilo měřidlo, nejde spotřebu z faktur spočítat a aplikace ji odhadne. Přesné číslo dá soubor `odecty.csv` ve složce komodity se stavy z portálu distributora nebo z protokolu o výměně:

```
datum;plynomer;stav_m3;poznamka
15.6.2021;12345678;19012;demontáž
15.6.2021;87654321;0;montáž
```

Pro elektřinu jsou sloupce `datum;elektromer;stav_kwh`, pro vodu `datum;vodomer;stav_m3`.

## K čemu je docling

[Docling](https://github.com/docling-project/docling) je open-source knihovna, kterou založil tým AI for Knowledge v IBM Research Zurich a dnes ji spravuje nadace LF AI & Data (licence MIT). Jejím účelem je převádět dokumenty do podoby, se kterou umí pracovat jazykové modely („Get your documents ready for gen AI“). Typické použití je příprava firemních dokumentů pro vyhledávání a RAG: má hotové napojení na LangChain, LlamaIndex, Haystack a Crew AI.

- **Vstupy:** PDF, Word, PowerPoint, Excel, HTML, obrázky (PNG, JPEG, TIFF), e-maily, LaTeX, ale i zvuk a video (přepis přes Whisper).
- **Výstupy:** Markdown, HTML, JSON, nebo vlastní formát `DoclingDocument`, který drží strukturu dokumentu beze ztrát.
- **Uvnitř:** specializované modely. Model rozvržení stránky ([DocLayNet](https://arxiv.org/abs/2408.09869)) najde nadpisy, odstavce, sloupce a tabulky a určí pořadí čtení. TableFormer složí tabulku do řádků a sloupců. U skenů a fotek čte OCR. Volitelně umí celou stránku přečíst malým vizuálně-jazykovým modelem Granite-Docling.
- **Lokálně:** běží bez internetu, výslovně i pro citlivá data a uzavřené sítě. [docling-serve](https://github.com/docling-project/docling-serve) k tomu přidává HTTP API. Hotový kontejner má kolem 4,4 GB, protože obsahuje PyTorch a váhy modelů.

**V téhle aplikaci** dělá docling z PDF nebo fotky faktury Markdown s tabulkami, ze kterého pak malý lokální model čte čísla. Docling sám fakturám nerozumí, jen je připraví ke čtení.

### Srovnání: docling, knihovny bez AI, Mistral OCR a Claude

Měřeno na 40 skutečných fakturách (plyn, elektřina, voda; 156 stran, všechny s textovou vrstvou) skriptem [`scripts/benchmark.py`](scripts/benchmark.py). HTML report se všemi chybami vytvoří [`scripts/benchmark_report.py`](scripts/benchmark_report.py) (`--anonymize` pro verzi bez názvů souborů a částek). Převodníky dávají Markdown, který čte stejný lokální model se stejným zadáním. Claude dostává samotné PDF. Ručně ověřené hodnoty nemáme, za referenci slouží Claude Opus 5.5: se Sonnetem 5.5 se shodl ve všech polích, všechny jeho údaje prošly aritmetickou kontrolou a všechna jeho čísla v PDF opravdu stojí. „Věcně správně“ znamená shodu s referencí v období, čísle faktury a počtu řádků odečtů a v celkové spotřebě a ceně s tolerancí 0,5 % (useknuté haléře nebo desetiny kWh se nepočítají jako chyba).

- **Claude Sonnet 5.5:** 40/40 faktur věcně správně, 3 s na fakturu, 0,03 USD na fakturu.
- **Claude Haiku 5.5:** 39/40, 4 s, 0,002 USD.
- **Claude Opus 5.5 (reference):** 5 s, 0,07 USD.
- **Mistral OCR 4.1 + lokální model:** 35/40, 15 s, 0,015 USD (OCR).
- **pdfplumber + lokální model:** 33/40, 10 s, zdarma.
- **MarkItDown + lokální model:** 33/40, 10 s, zdarma.
- **PyMuPDF4LLM + lokální model:** 31/40, 11 s, zdarma.
- **docling + lokální model:** 27/40, 10 s + převod, zdarma.
- **holý text z PDF + lokální model:** 17/40, 8 s, zdarma.

Co z toho plyne:

- Lokální model potřebuje dostat tabulky jako tabulky. Z holého textu nenajde u vodních faktur číslo faktury a plete si částky. Na to ale stačí i lehké knihovny bez AI, docling si tu nevede lépe. Jeho typická chyba byla jiné číslo místo čísla faktury (dvě různé faktury se stejným číslem).
- Chyby lokálního modelu jsou hlavně záměny částek (celková cena za jiný řádek faktury) a řádu (61 000 kWh místo 61). Aritmetická kontrola z nich chytí jen část.
- Claude čte PDF přímo a spolehlivě. Haiku za pár haléřů na fakturu dopadl skoro stejně jako Opus.
- Docling je opravdu potřeba jen na fotky a skeny bez textové vrstvy, kde nahrazuje OCR.

**V režimu Claude** docling odpadá. Claude čte PDF i obrázky sám: vidí stránku jako obrázek i s textovou vrstvou, tabulky si přečte bez pomoci a na disku nic dalšího nepotřebuje.

## Technologie a proč takové nároky

V lokálním režimu projde každá faktura pěti kroky. Jen dva z nich potřebují neuronové sítě, a ty určují nároky:

1. **PDF nebo fotka → text: [docling](https://github.com/docling-project/docling)**, viz [K čemu je docling](#k-čemu-je-docling). Výsledkem je Markdown se zachovanými tabulkami. Běží jako samostatný server [docling-serve](https://github.com/docling-project/docling-serve) ve vlastním Python prostředí. Stojí na PyTorchi, a proto má prostředí kolem 2,5 GB a při převodu si vezme 1 až 2 GB paměti. Stránka PDF trvá 2 až 5 s, fotka s OCR kolem 20 s.
2. **Rozpoznání komodity:** podle typických slov (EIC a plynoměr, EAN a elektroměr, vodné a stočné). Jazykový model rozhoduje, jen když slova nestačí.
3. **Text → data: jazykový model [Qwen3-4B-Instruct](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)** (Alibaba, licence Apache 2.0) ve [4bitové verzi pro MLX](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit). Pro každou komoditu má vlastní zadání a vrací JSON: období, stavy měřidla, spotřebu, cenu a adresu odběrného místa. Model má 4 miliardy parametrů. Ve 4 bitech zabírá 2,3 GB a s textem faktury (až 12 tisíc tokenů) potřebuje kolem 3 GB paměti. Proto aspoň 8 GB paměti: model, docling a macOS se musí vejít najednou.
4. **Kontrola:** obyčejný Python. Model jen čte, nic nepočítá. Skript ověří aritmetiku každé faktury (konečný − počáteční stav, m³ × koeficient × spalné teplo = kWh u plynu, součet řádků) a opraví typické chyby modelu (záměna MWh a kWh, ztracená desetinná čárka v ceně).
5. **Analýza a report:** obyčejný Python, deterministicky.
   - mezery v pokrytí fakturami,
   - spotřeba v mezeře podle rozdílu stavů měřidla, pokud je měřidlo stejné,
   - odhad podle stejných měsíců v ostatních letech nebo podle průměrné denní spotřeby, pokud se měřidlo měnilo,
   - skoky stavu měřidla, překrývající se a duplicitní faktury,
   - kontrola odběrného místa,
   - roční součty a cena za kWh nebo m³.

   Report je jedna HTML stránka s grafy v SVG, bez externích požadavků.

**Proč Apple Silicon:** model běží přes [MLX](https://github.com/ml-explore/mlx), framework od Applu pro grafický čip Apple Silicon. Procesor a grafika tam sdílejí jednu paměť, takže 2,3GB model nemusí nikam kopírovat. Na Macu s M5 Pro trvá jedna faktura zhruba 10 s (převod 2 až 5 s, čtení 5 až 8 s). Intel Macy MLX nemají a samotný procesor by byl řádově pomalejší. Pro ně je [vzdálená varianta](#vzdálené-služby-místo-lokálních).

**Proč lokálně:** faktury jsou osobní údaje: jméno, adresa, čísla odběrných míst, spotřeba. Lokálně je nikdo jiný nevidí a nic to nestojí. Malý model na tak úzkou úlohu stačí, protože text má jasnou strukturu a čísla hlídá aritmetická kontrola.

**Cache:** převod i čtení se ukládají podle hashe PDF. Přepočet celé knihovny proto trvá jednotky sekund a model pracuje jen s novými fakturami.

**Aplikace:** server FastAPI, který poslouchá jen na `127.0.0.1` a chrání se tokenem proti požadavkům z jiných webů. K němu jedna HTML stránka v nativním okně macOS přes [pywebview](https://pywebview.flowrl.com/) (WebKit). Electron by k Pythonu přidal Node a vlastní Chromium (~150 MB) a Python by stejně musel běžet vedle. Stejná stránka jde otevřít i v prohlížeči, takže by ji šlo zabalit do Electronu bez přepisování.

**Instalace:** [uv](https://docs.astral.sh/uv/) stáhne Python i balíčky. Aplikace a docling mají oddělená prostředí, protože jejich závislosti (FastAPI, uvicorn) by se pohádaly o verze.

## Claude místo lokálního čtení

V **Nastavení → Kdo čte faktury → Claude** jde každá faktura (PDF nebo fotka) do [Claude API](https://platform.claude.com/docs/en/build-with-claude/pdf-support). Docling ani lokální model se nespouštějí.

- **Klíč:** založte si účet na [console.anthropic.com](https://console.anthropic.com), nabijte kredit a vytvořte API klíč. Vloží se do Nastavení. Když pole zůstane prázdné, použije se proměnná `ANTHROPIC_API_KEY` nebo přihlášení přes `ant auth login`.
- **Model:** výchozí je Claude Opus 5.5, nejpřesnější. Sonnet 5.5 stojí polovinu, Haiku 5.5 je řádově levnější. Na fakturu jdou dva požadavky: typ faktury s odběrným místem a pak data. Soubor se mezi nimi drží v cache API, takže se podruhé platí jen desetina. Stránka PDF je zhruba 3 až 5 tisíc vstupních tokenů. Faktura o třech stranách tak vyjde u Opus 5.5 zhruba na 2 Kč, u Haiku 5.5 na pár haléřů.
- **Data:** Anthropic data poslaná přes API ve výchozím stavu [nepoužívá k trénování](https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training) a [maže je do 30 dnů](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data). Odchází ale celá faktura se jménem, adresou a čísly odběrných míst, a Nastavení to napíše, než režim zapnete.
- **Cache:** výsledky se ukládají podle hashe souboru a modelu, takže přepočet knihovny Claude znovu neplatí.

Fotky se před odesláním zmenší na 2 400 px a HEIC nebo TIFF se převedou na JPEG vestavěným `sips` z macOS.

## Jiné vzdálené služby

Lokální režim jde rozdělit a poslat ven jen jeden z kroků. V **Nastavení** u volby **Tento Mac**:

- **Převod PDF (docling):**
  - [Docling for IBM watsonx](https://www.ibm.com/products/docling): oficiální [spravovaná služba](https://docling-project.github.io/docling/usage/api_server/managed/) se stejným API. Má zkušební verzi zdarma, pak se platí podle využití. Klíč se posílá jako `X-Api-Key`.
  - [RunDocling](https://rundocling.com/): docling-serve provozovaný třetí stranou, nespojenou s IBM. Zdarma 50 stran měsíčně. Klíč se posílá jako `Authorization: Bearer`. Podle jejich FAQ dokumenty mažou po 24 hodinách.
  - Vlastní server: [docling-serve v Dockeru](https://quay.io/repository/docling-project/docling-serve) s `DOCLING_SERVE_API_KEY`, třeba na domácím serveru.
- **Čtení faktur (model):** jakékoli API kompatibilní s OpenAI (`…/v1/chat/completions`): OpenAI, OpenRouter, nebo Ollama či LM Studio na jiném počítači v síti (`http://pocitac:11434/v1`). Vyzkoušené je to s `mlx_lm.server`, kde výsledky sedí s lokálním během. Jiné modely by měly fungovat také, zadání chce jen JSON, ale ověřené nejsou.

**Co odejde z Macu:** u vzdáleného doclingu celé PDF faktury, u vzdáleného modelu její text, tedy jméno, adresa, čísla odběrných míst, spotřeba a ceny. Aplikace to v Nastavení napíše, než to zapnete. Klíče se ukládají do `~/Library/Application Support/Energie/config.json` s právy jen pro vás.

S oběma kroky venku aplikace nepotřebuje Apple Silicon ani model na disku, stačí jí instalace `--claude` (kolem 130 MB). Pro většinu lidí je ale jednodušší rovnou [Claude](#claude-místo-lokálního-čtení): jeden klíč místo dvou služeb a umí i fotky.

## Příkazová řádka

```bash
.venv/bin/python -m energie ~/…/energie --out out-all     # celá knihovna, komodita se rozpozná u každého PDF
.venv/bin/python -m energie ~/…/energie/el --out out-el    # jen elektřina
.venv/bin/python -m energie <PDF…> --komodita voda         # bez rozpoznávání
.venv/bin/python -m energie <PDF nebo fotky…> --claude     # čte Claude Opus 5.5 (klíč z ANTHROPIC_API_KEY)
.venv/bin/python -m energie <…> --claude claude-haiku-5-5  # jiný model Claude
```

Jiné vzdálené služby z příkazové řádky:

```bash
.venv/bin/python -m energie <PDF…> --docling https://api.rundocling.com --docling-key … --docling-auth bearer \
  --llm-url https://api.openai.com/v1 --model gpt-4.1-mini --llm-key …
```

Klíče jdou předat i přes proměnné `ENERGIE_DOCLING_KEY` a `ENERGIE_LLM_KEY`.

Výstupem je `report.html` (offline, bez externích požadavků), `obdobi.csv` a `roky.csv`; s více komoditami v podsložkách `plyn/`, `el/`, `voda/`. `--refresh` vynutí novou extrakci.

## Známá omezení

- Roční součty rozkládají každé období rovnoměrně do dnů. Dlouhé zúčtovací období přes Nový rok tak rozdělí topnou sezónu jen přibližně.
- Malý model občas zamění typ odečtu (odhad vs. odečet distributorem). Čísla hlídá aritmetická kontrola, typ odečtu ne.
- Některá PDF (ČEZ) mají číslo faktury jen v zakódovaném fontu. Faktury se proto párují podle období a spotřeby, ne podle čísla.
- `Energie.app` spouští Python ze složky, ze které vznikla. Po přesunutí checkoutu je potřeba znovu `scripts/make_app.sh`.
