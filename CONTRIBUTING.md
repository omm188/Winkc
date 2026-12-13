# Contributing to Winkc

Thank you for helping improve **Winkc**! Please follow these guidelines to keep local development clean, offline-safe, and easy to review.

---

## 1. Prerequisites & `D:` Drive Isolation

To avoid cluttering `C:` with virtual environments, `pip` caches, or large PyInstaller artifacts, keep your workspace and toolchain isolated on `D:\universal-converter`:

- **OS:** Windows 10 or Windows 11 (64-bit) with Edge WebView2 Runtime
- **Python:** Python 3.12 (or 3.11+ matching CI)

Set up the environment inside `D:\universal-converter`:

```powershell
git clone https://github.com/omm188/Winkc.git D:\universal-converter
cd D:\universal-converter

py -3.12 -m venv D:\universal-converter\.venv
D:\universal-converter\.venv\Scripts\pip.exe install --cache-dir "D:\universal-converter\.pip_cache" pyinstaller pywebview Pillow pandas pypandoc_binary PyMuPDF pypdf cryptography pdf2docx openpyxl tabulate
```

> **Important:** Always use `D:\universal-converter\.venv\Scripts\python.exe` and `--cache-dir "D:\universal-converter\.pip_cache"`. Never commit `.venv/`, `.pip_cache/`, `release/`, `dist/`, `build/`, `*.spec`, `*.pfx`, or `*.cer` files.

---

## 2. Running Winkc Locally

Launch the desktop app directly from `D:\universal-converter` using the instant launcher:

```powershell
.\Winkc.bat
```

Or run directly with Python to inspect console/stderr logs while debugging:

```powershell
D:\universal-converter\.venv\Scripts\python.exe desktop_web.py
```

Before committing any backend change, verify syntax compilation cleanly:

```powershell
D:\universal-converter\.venv\Scripts\python.exe -m py_compile desktop_web.py
```

---

## 3. Architecture & Coding Rules

Please respect these core constraints in every pull request:

1. **Zero-Storage Privacy:** Perform conversions in memory (`io.BytesIO`) or ephemeral `tempfile.TemporaryDirectory` contexts. Never create persistent `output/` or `history/` directories inside the repository or user directories.
2. **100% Offline Frontend (`ui.html`):** Never add external `<script>`, `<link>`, Google Fonts, CDN imports, or telemetry calls to `ui.html`. Keep the UI self-contained and compatible with all built-in and custom CSS themes.
3. **`pywebview` COM Safety:** Keep the WebView window reference private (`self._window`) inside `WorkbenchApi`. Exposing a public `self.window` attribute triggers `pywebview` COM `AccessibilityObject` serialization failures on Windows.
4. **Testing Your Changes:**
   - Verify file picking, PDF/TXT annotation (`Apply` / font-matched replacement / transparent redaction), conversion/organization workflows, and output inspection inside the **Preview** tab (`Done → Preview → Save Edited Document`) before final export.
   - Verify no temporary test files remain in the workspace or on `C:` before staging commits.
   - Avoid calling external network hosts except explicit user-triggered GitHub Releases update checks (`omm188/Winkc`).

---

## 4. Pull Request Process

1. Fork `omm188/Winkc` and create a focused feature/fix branch from `main`.
2. Run `.\.venv\Scripts\python.exe -m py_compile desktop_web.py` and test the affected tool flows end-to-end via `Winkc.bat`.
3. Ensure `.github/workflows/build.yml` remains compatible with Windows PyInstaller single-file builds (`Winkc.exe`).
4. Open a pull request describing what changed, why it was needed, and how you verified it on Windows 10/11.

All contributors are expected to follow our [Code of Conduct](CODE_OF_CONDUCT.md).
