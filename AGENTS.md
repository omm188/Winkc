# Project Rules & Architecture: Winkc (`D:\universal-converter`)

## 1. Core Identity & Architecture
* **App Name:** Winkc (Zero-Storage Local File & PDF Utility)
* **Stack:** Python + `pywebview` (Edge WebView2 desktop wrapper) + self-contained HTML/CSS/JS frontend (`ui.html`).
* **Entry Point:** `D:\universal-converter\desktop_web.py`
* **Frontend UI:** `D:\universal-converter\ui.html` (must remain 100% offline with zero external CDN links, fonts, or scripts).

---

## 2. Strict `D:` Drive Isolation Rules
* **Never pollute `C:`:** All virtual environments, `pip` caches, PyInstaller build artifacts, and Inno Setup outputs MUST stay inside `D:\universal-converter`.
* **Virtual Environment:** Always use `D:\universal-converter\.venv\Scripts\python.exe` and `D:\universal-converter\.venv\Scripts\pip.exe`.
* **Pip Cache:** When installing packages, always pass `--cache-dir "D:\universal-converter\.pip_cache"`.
* **Build Paths:** PyInstaller outputs must always target:
  * `--distpath "D:\universal-converter\release\dist"` (producing `D:\universal-converter\release\dist\Winkc.exe`)
  * `--workpath "D:\universal-converter\release\build"`
  * `--specpath "D:\universal-converter\release"`

---

## 3. Zero-Storage Privacy Constraints
* **No Output Folders or History:** Never create or write to a persistent `output/` or `history/` folder inside the app directory.
* **In-Memory Processing (`io.BytesIO`):** Perform image (`Pillow`), spreadsheet/data (`pandas`), and PDF (`pypdf`, `PyMuPDF`) operations directly in RAM using `io.BytesIO`.
* **Ephemeral Temp Directories:** For CLI engines that require disk paths (`pypandoc`, `ffmpeg`), wrap execution strictly inside `with tempfile.TemporaryDirectory() as tmpdir:` so Windows deletes temporary files immediately after export.
* **User-Chosen Destination Only:** Always prompt the user via `window.create_file_dialog(...)` (`SAVE_DIALOG` or `FOLDER_DIALOG`) before writing final output bytes.
* **Credential Hygiene:** Immediately clear password input fields in the UI (`pdfPwd`) after `Protect PDF` or `Unlock PDF` finishes.

---

## 4. `pywebview` & Packaging Rules (Windows)
* **Avoid COM Serialization Errors:** Inside `WorkbenchApi`, keep the `pywebview` window reference prefixed with an underscore (`self._window = window`). Never expose `self.window` publicly on `js_api` or `pywebview` will fail with a COM `AccessibilityObject` recursion error.
* **PyInstaller Asset Resolution:** Always resolve bundled files via `get_resource_path("ui.html")` checking `sys._MEIPASS` so paths work in both dev mode and packaged builds.
* **Bundled Dependencies:** Always include `--name "Winkc"`, `--icon "D:\universal-converter\icon.ico"`, `--add-data "D:\universal-converter\ui.html;."`, `--collect-all "pypandoc_binary"`, `--collect-all "webview"`, `--collect-all "cryptography"`, and `--collect-all "pdf2docx"` when running PyInstaller.

---

## 5. UI & Design Guidelines
* **Bespoke Swiss Studio Aesthetic:** Maintain a clean, sharp, non-generic desktop utility look (custom dark/light CSS variables, `1px` hairline borders, monospaced format badges, interactive drag-and-drop empty state, and non-blocking toast notifications).
* **No Generic Templates:** Do not replace `ui.html` with Gradio, Streamlit, or default browser alert dialogs (`alert()`).

---

## 6. Current Feature Set
1. **Universal Convert:** Images (`.png`, `.jpg`, `.webp`, `.bmp`, `.ico`, `.tiff`), Data (`.csv`, `.xlsx`, `.json`, `.html`, `.md`), Documents (`.docx`, `.md`, `.html`, `.txt`, `.epub`, `.rst`, including PDF ↔ Word `.docx` conversion), PDF extraction (`.docx`, `.txt`, `.md`, `.html`, `.png`), Media (`.mp4`, `.mkv`, `.avi`, `.mp3`, `.wav`, `.flac`, `.gif` via `ffmpeg`).
2. **PDF Organize:** Merge PDFs, Split PDF (page range or burst all), Remove PDF Pages, Rotate PDF (`90°`, `180°`, `270°`), Compress PDF (lossless stream deflation), Annotate / Edit PDF (note box, highlight, redact).
3. **PDF Security:** Protect PDF (`AES-256` encryption), Unlock PDF.