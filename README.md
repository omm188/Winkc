# Winkc

**Winkc** is a local, zero-storage Windows desktop utility for universal file conversion, PDF ↔ Word (`.docx`) conversion, PDF organization, and PDF security. Built with Python, `pywebview` (Microsoft Edge WebView2), and a self-contained offline UI (`ui.html`), it processes files directly in memory (`io.BytesIO`) or ephemeral temporary directories without writing application history, output caches, or telemetry.

## Features

- **Universal Convert**
  - **Images:** `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.ico`, `.tiff`
  - **Data:** `.csv`, `.xlsx`, `.json`, `.html`, `.md`
  - **Documents:** `.pdf`, `.docx`, `.md`, `.html`, `.txt`, `.epub`, `.rst` (including PDF ↔ Word `.docx` conversion)
  - **PDF Extraction:** `.docx`, `.txt`, `.md`, `.html`, `.png`
  - **Media:** `.mp4`, `.mkv`, `.avi`, `.mp3`, `.wav`, `.flac`, `.gif` (via local `ffmpeg`)
- **PDF Organize**
  - Merge PDFs, Split PDF (page range or burst all), Remove PDF Pages, Rotate PDF (`90°`, `180°`, `270°`), Compress PDF (lossless stream deflation), and Annotate / Edit PDF (note box, highlight, redact).
- **PDF Security**
  - Protect PDF (`AES-256` encryption) and Unlock PDF.

## Download Releases

Prebuilt Windows executables are distributed via **GitHub Releases** on the [Winkc Releases](https://github.com/omm188/Winkc/releases) page. Download `Winkc.exe` from the latest release and run it directly on Windows 10/11 (requires Microsoft Edge WebView2 Runtime, preinstalled on Windows 11 and modern Windows 10 systems).

## Build Locally from Source (Windows)

### Prerequisites

- Windows 10 or 11 (64-bit)
- **Python 3.12**

### Steps

1. Clone the repository and enter the directory:
   ```powershell
   git clone https://github.com/omm188/Winkc.git
   cd Winkc
   ```

2. Create and activate a virtual environment, then install dependencies:
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install pyinstaller pywebview Pillow pandas pypandoc_binary PyMuPDF pypdf cryptography pdf2docx openpyxl tabulate
   ```

3. Run from source (optional):
   ```powershell
   python desktop_web.py
   ```

4. Build the standalone single-file Windows executable with PyInstaller:
   ```powershell
   pyinstaller --noconfirm --clean --onefile --windowed `
     --name "Winkc" `
     --icon "icon.ico" `
     --add-data "ui.html;." `
     --collect-all "pypandoc_binary" `
     --collect-all "webview" `
     --collect-all "cryptography" `
     --collect-all "pdf2docx" `
     desktop_web.py
   ```
   The resulting executable is written to `dist\Winkc.exe`.

## Privacy & Code Signing Policy

- **Zero-Storage & Local Processing:** All file conversions, PDF edits, and encryption/decryption operations are executed strictly locally in memory (`io.BytesIO`) or ephemeral OS temp directories (`tempfile.TemporaryDirectory`) that are deleted immediately after export. Winkc sends zero telemetry, analytics, or cloud uploads, and never writes persistent history or output folders inside the application directory.
- **Reproducible CI Builds:** Official Windows executables are built exclusively via public [GitHub Actions CI](https://github.com/omm188/Winkc/actions) (`.github/workflows/build.yml`) directly from tagged source commits in the [Winkc repository](https://github.com/omm188/Winkc).
- **SignPath Foundation Code Signing:** Only CI-built artifacts produced by GitHub Actions are submitted to the **SignPath Foundation** for HSM-backed Authenticode code signing. Private signing keys never touch developer machines or this repository.

## License

Licensed under the [MIT License](LICENSE).
