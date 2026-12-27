# 🌸 Whisper Stahovač & Přepisovač (Linux + Windows, přenositelný)

Samostatná přenositelná aplikace (PyQt6) pro stahování videí a zvuku z internetu, převod do MP3, lokální přepis řeči pomocí modelu Whisper a vestavěné přehrávání médií. Vše běží na tvém počítači, bez cloudových služeb a bez registrace.

> *English: a portable desktop app (Linux + Windows) that downloads media with yt-dlp, converts it to MP3 and transcribes speech locally with Whisper. Free software under GPL-3.0.*

**Zdarma pro všechny** pod licencí [GNU GPL v3](LICENSE).

## ⚖️ Než začneš
- Stahuj jen obsah, ke kterému máš právo: vlastní videa, volně šiřitelná díla, nebo obsah pro osobní potřebu tam, kde to zákon dovoluje.
- Dodržuj podmínky webů, ze kterých stahuješ. Za to, jak aplikaci použiješ, odpovídáš ty.
- Aplikace neobchází žádnou ochranu proti kopírování (DRM). Placený a chráněný obsah (Netflix, Spotify a podobně) stáhnout neumí a ani to není jejím cílem.
- Nejde o oficiální produkt OpenAI ani autorů yt-dlp. Aplikace jen využívá jejich svobodný software (viz níže).

## ✨ Co umí
- **Stahovač médií (`yt-dlp`)**: YouTube, Vimeo, TikTok, Instagram, X a další weby, které `yt-dlp` podporuje; jednotlivá videa, playlisty i kanály; při potížích s načtením zkusí jiný typ přehrávače a pamatuje si naposledy funkční; volitelně použije **cookies z tvého prohlížeče** (`Chrome`, `Firefox`, `Edge`, `Brave`…) pro videa, která vyžadují tvoje přihlášení; živé přenosy bez konce rozpozná a odmítne.
- **Fronta a aktualizace**: položky ve frontě lze vybrat a smazat tlačítkem **✕ Odebrat** nebo klávesou `Delete`; `yt-dlp` se aktualizuje automaticky i ručně tlačítkem **🔄 Aktualizovat yt-dlp**.
- **Výběr kvality**: přehledná tabulka rozlišení (4K, 2K, FHD, HD, HDR), kodeků, datového toku a velikosti + volba zvukové stopy.
- **Převod do MP3 přes `ffmpeg`**: bez opakovaného stahování, s živým ukazatelem průběhu a podporou němých videí.
- **Přepis řeči (Whisper)**: načte se až při zaškrtnutí exportu (`TXT`, `SRT`, `VTT`, `JSON`), sám pozná grafiku NVIDIA (jinak běží na procesoru), modely `tiny`, `base`, `small`, `medium`, `large`, `large-v3`, `turbo`, okamžité zastavení tlačítkem **STOP**.
- **Přehrávač, prohlížeč médií a galerie**: klik na časovou osu, hlasitost, rychlost `0.5×–2.0×`, celá obrazovka dvojklikem (`Esc` zpět), dlaždice dříve stažených videí s náhledy.
- **20 barevných motivů** (klik na květ krásenky) a **vlastní obrázek na pozadí** (tlačítko 🖤 ho zkopíruje do `assets/`).
- **Přenositelnost mezi Linuxem a Windows**:
  - Oddělená prostředí `.venv-linux` a `python-win` (celou složku můžeš mít na USB flashce a spouštět na obou systémech).
  - Relativní cesty v `config.json` + ochrana před cestami z jiného systému (`C:\...` vs `/home/...`).
  - `ffmpeg` se najde nebo doplní automaticky (i na čerstvých Windows bez ruční instalace).

---

## 🚀 Spuštění
**Nic předem neinstaluj, ani Python.** Při prvním spuštění si aplikace stáhne všechno potřebné do vlastní složky a vyzkouší, že to funguje. Do systému nic nepřidává, odinstaluješ ji smazáním složky.

### 🪟 Windows 10 / 11 (64bitové)
1. ZIP nejdřív **rozbal** (pravé tlačítko → *Extrahovat vše*).
2. Dvakrát klikni na **`Spustit.bat`**.
3. Když se objeví modré okno „Systém Windows ochránil váš počítač“, klikni na *Další informace* → *Přesto spustit* (program nemá placený podpis).

### 🐧 Linux
```bash
./Spustit.sh
```
Použije se Python ze systému, a když vhodný není, stáhne se vlastní. Chybějící systémové knihovny pro okno se doplní přes `apt`, `dnf`, `zypper` nebo `pacman` (systém se zeptá na heslo).

### Co se stáhne
| | Stáhne se | Na disku |
|---|---|---|
| Bez grafiky NVIDIA | asi 1 GB | asi 3 GB |
| S grafikou NVIDIA | asi 3,5 GB | asi 8 GB |

Patří k tomu Python, okno aplikace, `yt-dlp`, `ffmpeg`, `deno` (pomocník pro YouTube), PyTorch podle tvé grafiky, Whisper a model `small`. Větší modely se stáhnou, až je poprvé vybereš (`turbo` asi 1,6 GB, pro češtinu nejlepší poměr rychlosti a kvality).

Když se stahování přeruší nebo něco chybí, stačí aplikaci spustit znovu a doplní se to. Podrobný záznam je v `instalace.log`.

Jen stahovač bez přepisu řeči (asi 250 MB): `./Instalovat_Linux.sh --bez-whisper`, na Windows `Instalovat_Windows.bat --bez-whisper`.

## 🎒 Přenos na jiný počítač / USB flashku
1. Zkopíruj složku aplikace (složky `python-win`, `python-linux` a `.venv-linux` kopírovat **nemusíš**, na cílovém počítači se vytvoří znovu).
2. Pro přepis bez internetu nakopíruj stažené modely Whisperu (`.pt`, např. `small.pt`, `large-v3-turbo.pt`) do složky `models/whisper/`.
3. Vlastní programy (`ffmpeg`, `yt-dlp`, `deno`) můžeš vložit do složky `bin/`.
4. Volitelně lze aplikaci zabalit do samostatné složky bez nutnosti Pythonu přes `python build_exe.py` (vyžaduje `pip install pyinstaller`). Pokud takový balíček šíříš dál, platí pro něj také GPL v3 a licence přibalených knihoven.

## 💻 Použití z příkazové řádky (volitelně)
```bash
./Spustit.sh --check
./Spustit.sh --download "https://www.youtube.com/watch?v=..." --mp3-only
./Spustit.sh --download "https://www.youtube.com/watch?v=..." --cookies chrome
./Spustit.sh --transcribe "/cesta/k/videu.mp4" --model small --lang Czech
```

## 📜 Licence
Copyright © 2026 Lilugpt

Tento program je svobodný software: můžeš ho šířit a upravovat podle podmínek licence **GNU General Public License verze 3** (plné znění v souboru [LICENSE](LICENSE)). Program je poskytován bez jakékoli záruky.

### Použité knihovny a jejich licence
Aplikace je nepřibaluje do repozitáře; instalátory je stáhnou z oficiálních zdrojů (PyPI, PyTorch, NuGet).

| Knihovna | Licence |
|---|---|
| [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) | GPL v3 |
| [Qt 6](https://www.qt.io/) (součást PyQt6) | LGPL v3 |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Unlicense (volné dílo) |
| [OpenAI Whisper](https://github.com/openai/whisper) (kód i modely) | MIT |
| [PyTorch](https://pytorch.org/) | BSD-3-Clause |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | BSD-2-Clause |
| [FFmpeg](https://ffmpeg.org/) (dodává imageio-ffmpeg) | GPL v3 |
| [curl_cffi](https://github.com/lexiforest/curl_cffi) | MIT |
| [tqdm](https://github.com/tqdm/tqdm) | MPL-2.0 a MIT |
| [Deno](https://deno.com/) | MIT |
| [Python](https://www.python.org/) (na Windows, na Linuxu jen když v systému chybí) | PSF License |
| [Microsoft Visual C++ Runtime](https://pypi.org/project/msvc-runtime/) (jen Windows) | Microsoft Visual Studio Redistributable |

Ikona aplikace (květ krásenky) je kreslená přímo kódem aplikace.
