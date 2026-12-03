# Energie

Desktopová aplikace na spotřebu plynu, elektřiny a vody z faktur. Přetáhnete do ní PDF faktury a ona:

1. pozná, jestli jde o plyn, elektřinu nebo vodu (a smlouvy či zálohové listy odmítne),
2. vytáhne z faktury období, stavy měřidla, spotřebu a cenu,
3. zařadí PDF do knihovny `<komodita>/<rok>/` a pozná duplicity,
4. přepočítá report: spotřeba po obdobích a letech, cena za jednotku, chybějící období a odhad spotřeby v nich.

Všechno běží lokálně na Macu, žádná faktura ani číslo z ní neodchází ven.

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
4. **Knihovny:** vytvoří dvě oddělená Python prostředí a nainstaluje do nich balíčky z PyPI podle `requirements.txt` (aplikace: MLX, FastAPI, pywebview) a `requirements-docling.txt` (docling-serve pro převod PDF). Dohromady asi 2,5 GB.
5. **Jazykový model:** stáhne z Hugging Face `mlx-community/Qwen3-4B-Instruct-2507-4bit` (asi 2,3 GB) do běžné cache `~/.cache/huggingface`. Modely pro převod PDF si docling stáhne sám při prvním importu.
6. **Aplikace v Docku:** vytvoří `~/Applications/Energie.app`, malý spouštěč nainstalovaného Pythonu s ikonou, a otevře ji.

Po instalaci už aplikace internet nepotřebuje. Faktury, převedený text ani výsledky Mac neopouštějí: docling-serve i model běží lokálně a server aplikace poslouchá jen na `127.0.0.1`.

### Požadavky

- Mac s Apple Silicon (M1 a novější). Jazykový model běží přes MLX, které na Intelu nefunguje.
- macOS 14 Sonoma nebo novější.
- Paměť: aspoň 8 GB, doporučeno 16 GB. Model zabere asi 3 GB, převod PDF dalších 1 až 2 GB.
- Místo na disku: instalace zabere asi 5 GB (Python a knihovny 2,5 GB, jazykový model 2,3 GB, modely pro převod PDF se stáhnou při prvním importu). Instalátor chce 10 GB volných kvůli rezervě.
- Internet jen pro instalaci a první spuštění. Pak všechno běží offline a faktury Mac neopouštějí.

### Aktualizace a odinstalace

- **Aktualizace:** spusťte instalátor znovu (dvojklik nebo příkaz). Stáhne nový kód a doinstaluje, co chybí. Nastavení, cache i knihovna faktur zůstanou.
- **Odinstalace:** `~/Library/Application\ Support/Energie/app/scripts/uninstall.sh`. Odstraní aplikaci a její Python prostředí, s `--all` i nastavení, cache a reporty. Knihovna s fakturami zůstane vždy.

## Spuštění

- `Energie.app` ze Spotlightu nebo ze složky `~/Applications`.
- Bez aplikace: `.venv/bin/python -m energie.app`, případně s `--browser` v prohlížeči na `http://127.0.0.1:8765`.
- PDF převádí lokálně [docling-serve](https://github.com/docling-project/docling-serve) na `http://127.0.0.1:5002`. Aplikace si ho spustí sama, když je potřeba (`scripts/start_docling.sh`).

## Vývoj

```bash
git clone https://github.com/vtalas/energie && cd energie
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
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
├── el/2024/…pdf        el/odecty.csv
└── voda/2024/…pdf      voda/odecty.csv
```

- Rok složky je rok začátku zúčtovacího období.
- Soubor, který už v knihovně je (stejný obsah), se znovu nezkopíruje.
- PDF přidaná ručně ve Finderu se načtou po kliknutí na **Přepočítat**.
- Složku knihovny jde změnit tlačítkem **Změnit** v hlavičce.

Nastavení, cache a reporty jsou v `~/Library/Application Support/Energie/` (`config.json`, `cache/`, `reports/<komodita>/`). V `config.json` jde změnit adresu docling-serve (`docling_url`), skript, který ho spouští (`docling_start`), a model (`model`).

## Ruční odečty

Když se v době, za kterou chybí faktura, měnilo měřidlo, nejde spotřebu z faktur spočítat a aplikace ji odhadne. Přesné číslo dá soubor `odecty.csv` ve složce komodity se stavy z portálu distributora nebo z protokolu o výměně:

```
datum;plynomer;stav_m3;poznamka
15.6.2021;12345678;19012;demontáž
15.6.2021;87654321;0;montáž
```

Pro elektřinu jsou sloupce `datum;elektromer;stav_kwh`, pro vodu `datum;vodomer;stav_m3`.

## Jak to funguje

1. **PDF → Markdown:** lokální docling-serve.
2. **Komodita:** podle typických slov (EIC a plynoměr, EAN a elektroměr, vodné a stočné). Když nerozhodnou, rozhodne lokální model.
3. **Markdown → data:** lokální model `mlx-community/Qwen3-4B-Instruct-2507-4bit` přes MLX, s promptem pro každou komoditu. U elektřiny se tarify VT a NT sčítají.
4. **Kontrola:** skript ověří aritmetiku každé faktury (konečný − počáteční stav, m³ × koeficient × spalné teplo = kWh u plynu, součet řádků) a opraví typické chyby modelu (záměna MWh a kWh, ztracená desetinná čárka v ceně).
5. **Analýza:**
   - mezery v pokrytí fakturami,
   - spotřeba v mezeře podle rozdílu stavů měřidla, pokud je měřidlo stejné,
   - odhad podle stejných měsíců v ostatních letech nebo podle průměrné denní spotřeby, pokud se měřidlo měnilo,
   - skoky stavu měřidla mezi navazujícími fakturami,
   - překrývající se a duplicitní faktury,
   - roční součty a cena za kWh nebo m³.

Převod i extrakce se cachují podle hashe PDF, takže přepočet knihovny trvá jednotky sekund. Nová faktura zabere zhruba 10 až 60 sekund podle délky.

## Příkazová řádka

```bash
.venv/bin/python -m energie ~/…/energie --out out-all     # celá knihovna, komodita se rozpozná u každého PDF
.venv/bin/python -m energie ~/…/energie/el --out out-el    # jen elektřina
.venv/bin/python -m energie <PDF…> --komodita voda         # bez rozpoznávání
```

Výstupem je `report.html` (offline, bez externích požadavků), `obdobi.csv` a `roky.csv`; s více komoditami v podsložkách `plyn/`, `el/`, `voda/`. `--refresh` vynutí novou extrakci.

## Proč ne Electron

Celé jádro je v Pythonu (docling, MLX, analýza). Electron by k němu přidal Node a vlastní Chromium (~150 MB) a Python by stejně musel běžet jako druhý proces. Aplikace proto je FastAPI server a jedna HTML stránka v nativním okně macOS přes pywebview (WebKit). Stejná stránka běží i v prohlížeči. Kdyby byl Electron potřeba, stačí ho nasměrovat na tutéž stránku.

## Známá omezení

- Roční součty rozkládají každé období rovnoměrně do dnů. Dlouhé zúčtovací období přes Nový rok tak rozdělí topnou sezónu jen přibližně.
- Malý model občas zamění typ odečtu (odhad vs. odečet distributorem). Čísla hlídá aritmetická kontrola, typ odečtu ne.
- Některá PDF (ČEZ) mají číslo faktury jen v zakódovaném fontu. Faktury se proto párují podle období a spotřeby, ne podle čísla.
- `Energie.app` spouští Python ze složky, ze které vznikla. Po přesunutí checkoutu je potřeba znovu `scripts/make_app.sh`.
