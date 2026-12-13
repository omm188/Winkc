<div align="center">

# Winkc

### *Fast, 100% Offline PDF & Document Utility Suite for Windows 10/11*

[![Latest Release](https://img.shields.io/github/v/release/omm188/Winkc?style=flat-square&logo=github)](https://github.com/omm188/Winkc/releases/latest)
[![Build Winkc](https://github.com/omm188/Winkc/actions/workflows/build.yml/badge.svg)](https://github.com/omm188/Winkc/actions/workflows/build.yml)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011%20(64--bit)-0078D6?style=flat-square&logo=windows)](https://github.com/omm188/Winkc/releases/latest)
[![License: MIT](https://img.shields.io/github/license/omm188/Winkc?style=flat-square)](LICENSE)

</div>

---

## Direct Download

![Winkc Tool Hub](docs/hub-preview.png)

> **[Download Latest `Winkc.exe` from GitHub Releases →](https://github.com/omm188/Winkc/releases/latest)**  
> Portable single-file Windows executable (`Winkc.exe`) — **zero installation and zero Python setup required.**

- **Built-In One-Click Auto-Updates:** Click the **`↻ Update`** button in Winkc's top navigation bar at any time (or the update banner when notified) to check GitHub Releases, download the latest `Winkc.exe` release binary, swap it seamlessly, and relaunch automatically.

---

## Key Features

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🔒 100% Local &amp; Private</h3>
      <p>Files never leave your PC—no cloud uploads, accounts, watermarks, or file-size limits. Images, spreadsheets, and PDFs process directly in RAM (<code>io.BytesIO</code>) with zero telemetry or saved file history.</p>
    </td>
    <td width="50%" valign="top">
      <h3>📄 Complete PDF &amp; TXT Hub</h3>
      <p>Merge, Split, Compress, Rotate/Organize, Protect/Unlock (<code>AES-256</code>), PDF ↔ Word (<code>.docx</code>), PDF ↔ Images, font-matched PDF text editing with transparent redactions, freehand ink annotations, paged <code>.txt</code> editing, plus Universal Convert (CSV/XLSX/JSON/MD/HTML/EPUB &amp; FFmpeg media).</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>👁️ Universal Preview Before Saving</h3>
      <p>Every tool stages processed output into an interactive <strong>Preview</strong> tab (<code>Done → Preview → Save Edited Document</code>) so you can inspect rendered pages, zoom, navigate multi-page outputs, and review size savings before choosing where to save.</p>
    </td>
    <td width="50%" valign="top">
      <h3>🎨 Adaptive Theme Engine</h3>
      <p>Switch seamlessly between <strong>Auto (Windows OS Sync)</strong>, <strong>Crisp Light</strong>, <strong>Studio Dark</strong>, <strong>Midnight OLED</strong>, <strong>Warm Paper (Eye-Care)</strong>, and a <strong>Custom Color Studio</strong> with smart auto-contrast and persistent cross-session preferences.</p>
    </td>
  </tr>
</table>

---

## Windows SmartScreen & Security Transparency

Because community open-source builds are currently distributed without a commercial EV code-signing certificate, Windows Defender SmartScreen may show:

> *"Windows protected your PC"*

To run an official release downloaded from [GitHub Releases](https://github.com/omm188/Winkc/releases/latest), click **More info** → **Run anyway**.

You can independently audit every line of source code and build provenance:
- Every official `Winkc.exe` release binary is compiled publicly on Microsoft-hosted Windows runners in [`.github/workflows/build.yml`](https://github.com/omm188/Winkc/blob/main/.github/workflows/build.yml) directly from tagged commits in this repository.
- No private signing keys or secrets are stored in this repository or on developer machines. Official CI-built artifacts are structured for **SignPath Foundation** HSM-backed Authenticode code signing.
- See [SECURITY.md](SECURITY.md) for full zero-storage privacy guarantees and vulnerability reporting instructions.

---

## System Requirements & Local Development Setup

### End Users
- **OS:** Windows 10 or Windows 11 (64-bit)
- **Runtime:** **Microsoft Edge WebView2 Runtime** (pre-installed on Windows 11 and modern Windows 10 installations)
- **Optional (Media Conversion only):** Local `ffmpeg` on `PATH` for audio/video conversion

### Developers (Isolated `D:` Drive Setup)

Keep all virtual environments, `pip` caches, and PyInstaller build outputs strictly inside `D:\universal-converter` (do not install project caches on `C:`):

1. Clone the repository to `D:`:
   ```powershell
   git clone https://github.com/omm188/Winkc.git D:\universal-converter
   cd D:\universal-converter
   ```

2. Create the virtual environment and install dependencies using the local `D:` cache:
   ```powershell
   py -3.12 -m venv D:\universal-converter\.venv
   D:\universal-converter\.venv\Scripts\python.exe -m pip install --upgrade pip --cache-dir "D:\universal-converter\.pip_cache"
   D:\universal-converter\.venv\Scripts\pip.exe install --cache-dir "D:\universal-converter\.pip_cache" pyinstaller pywebview Pillow pandas pypandoc_binary PyMuPDF pypdf cryptography pdf2docx openpyxl tabulate
   ```

3. Launch Winkc locally using the included launcher or Python entry point:
   ```powershell
   .\Winkc.bat
   ```
   Or directly from PowerShell:
   ```powershell
   D:\universal-converter\.venv\Scripts\python.exe desktop_web.py
   ```

4. Build a local standalone `Winkc.exe` (keeping all build artifacts on `D:`):
   ```powershell
   D:\universal-converter\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed `
     --name "Winkc" `
     --icon "D:\universal-converter\icon.ico" `
     --add-data "D:\universal-converter\ui.html;." `
     --add-data "D:\universal-converter\icon.ico;." `
     --collect-all "pypandoc_binary" `
     --collect-all "webview" `
     --collect-all "cryptography" `
     --collect-all "pdf2docx" `
     --distpath "D:\universal-converter\release\dist" `
     --workpath "D:\universal-converter\release\build" `
     --specpath "D:\universal-converter\release" `
     "D:\universal-converter\desktop_web.py"
   ```

---

## Contributing & License

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening a pull request.

Licensed under the [MIT License](LICENSE) © 2026 Om Dilip Patil.
