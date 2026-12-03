# Energie

Desktopová aplikace na spotřebu plynu, elektřiny a vody z faktur. Přetáhnete do ní PDF faktury a ona:

1. pozná, jestli jde o plyn, elektřinu nebo vodu (a smlouvy či zálohové listy odmítne),
2. vytáhne z faktury období, stavy měřidla, spotřebu a cenu,
3. zařadí PDF do knihovny `<komodita>/<rok>/` a pozná duplicity,
4. přepočítá report: spotřeba po obdobích a letech, cena za jednotku, chybějící období a odhad spotřeby v nich.

Všechno běží lokálně na Macu, žádná faktura ani číslo z ní neodchází ven.

## Spuštění

```bash
~/Applications/Energie.app                 # po scripts/make_app.sh, nebo:
.venv/bin/python -m energie.app            # nativní okno
.venv/bin/python -m energie.app --browser  # totéž v prohlížeči na http://127.0.0.1:8765
```

Při prvním importu nového PDF aplikace sama spustí docling-serve, pokud neběží (`scripts/start_docling.sh`).

## Instalace

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
scripts/make_app.sh                        # vytvoří ~/Applications/Energie.app
```

Potřebuje Mac s Apple Silicon (MLX). PDF převádí [docling-serve](https://github.com/docling-project/docling-serve), který běží lokálně na `http://127.0.0.1:5002` ve vlastním virtuálním prostředí:

```bash
python3 -m venv .venv-docling
.venv-docling/bin/pip install docling-serve
scripts/start_docling.sh                   # aplikace ho jinak spustí sama, když je potřeba
```

Model pro čtení faktur (`mlx-community/Qwen3-4B-Instruct-2507-4bit`, asi 2,3 GB) se stáhne z Hugging Face při prvním použití.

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
- `Energie.app` spouští Python z tohoto adresáře, takže se s ním nesmí hýbat (jinak znovu `scripts/make_app.sh`).
