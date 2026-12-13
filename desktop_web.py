import io
import os
import re
import ssl
import sys
import json
import base64
import shutil
import zipfile
import tempfile
import traceback
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import webview
from webview.dom import DOMEventHandler
from PIL import Image
import pandas as pd
import pypandoc
import fitz  # PyMuPDF
from pypdf import PdfReader, PdfWriter
from pdf2docx import Converter as PdfToDocxConverter


APP_VERSION = "v1.3.1"
GITHUB_REPO = "omm188/Winkc"


FORMAT_MAP = {
    "image": [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".tiff"],
    "data": [".csv", ".xlsx", ".json", ".html", ".md"],
    "document": [".pdf", ".docx", ".md", ".html", ".txt", ".epub", ".rst"],
    "pdf": [".docx", ".txt", ".md", ".html", ".png"],
    "media": [".mp4", ".mkv", ".avi", ".mp3", ".wav", ".flac", ".gif"],
}


def _parse_semver(version_str: str) -> tuple[int, ...]:
    """Parse a semantic version string like 'v1.2.0' into a comparable integer tuple."""
    core = str(version_str or "").strip().lstrip("vV").split("-", 1)[0]
    nums = [int(n) for n in re.findall(r"\d+", core)]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def _theme_config_path() -> Path:
    """Resolve user theme config path in %APPDATA%\\Winkc\\theme.json."""
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
    return base / "Winkc" / "theme.json"


def get_resource_path(relative_path: str) -> Path:
    """Resolve bundled asset paths both in dev mode and inside a PyInstaller executable."""
    base_path = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base_path / relative_path


def detect_category(ext: str):
    ext = ext.lower()
    if ext == ".pdf":
        return "pdf"
    for cat, exts in FORMAT_MAP.items():
        if ext in exts:
            return cat
    return None


def human_size(num_bytes: int) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


def parse_page_selection(spec: str, total_pages: int) -> set[int]:
    """Parse '1, 3-5' into 0-based page indices."""
    selected = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            s_str, e_str = part.split("-", 1)
            start_p = max(1, int(s_str))
            end_p = min(total_pages, int(e_str))
            for p in range(start_p, end_p + 1):
                selected.add(p - 1)
        else:
            p = int(part)
            if 1 <= p <= total_pages:
                selected.add(p - 1)
    return selected


def _hex_to_rgb01(hex_color: str, default: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> tuple[float, float, float]:
    """Convert a CSS hex color (#rrggbb) into PyMuPDF 0..1 RGB tuple."""
    if not isinstance(hex_color, str):
        return default
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6:
        return default
    try:
        return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)
    except ValueError:
        return default


def _map_pdf_font(raw_font: str, flags: int = 0) -> str:
    """Map a PDF font name and PyMuPDF flags bitmask to a Base14 PyMuPDF fontname."""
    name = (raw_font or "").lower()
    is_italic = bool(flags & 2) or any(tok in name for tok in ("italic", "oblique", "slant"))
    is_bold = bool(flags & 16) or any(tok in name for tok in ("bold", "black", "heavy", "semibold", "demibold", "-bd"))

    if any(tok in name for tok in ("cour", "consolas", "mono", "menlo", "monaco", "fira", "jetbrains", "inconsolata")):
        family = ("cour", "cobo", "coit", "cobi")
    elif any(tok in name for tok in ("times", "tiro", "georgia", "garamond", "palatino", "cambria", "serif", "baskerville", "minion", "century")):
        family = ("tiro", "tibo", "tiit", "tibi")
    else:
        family = ("helv", "hebo", "heit", "hebi")

    if is_bold and is_italic:
        return family[3]
    if is_bold:
        return family[1]
    if is_italic:
        return family[2]
    return family[0]


def _extract_text_spans(page: fitz.Page, pdf_width: float, pdf_height: float) -> list[dict]:
    """Extract normalized text spans with font, point size, flags, and hex color via get_text('dict')."""
    page_dict = page.get_text("dict") or {}
    spans_out = []
    for block in page_dict.get("blocks", []):
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text or not text.strip():
                    continue
                bbox = span.get("bbox", (0, 0, 0, 0))
                x0 = max(0.0, min(pdf_width, float(bbox[0])))
                y0 = max(0.0, min(pdf_height, float(bbox[1])))
                x1 = max(0.0, min(pdf_width, float(bbox[2])))
                y1 = max(0.0, min(pdf_height, float(bbox[3])))
                color_int = int(span.get("color", 0)) & 0xFFFFFF
                orig = span.get("origin") or (x0, y1 - float(span.get("size", 12.0)) * 0.2)
                ox = max(0.0, min(1.0, float(orig[0]) / pdf_width))
                oy = max(0.0, min(1.0, float(orig[1]) / pdf_height))
                spans_out.append({
                    "bbox": [x0 / pdf_width, y0 / pdf_height, x1 / pdf_width, y1 / pdf_height],
                    "origin": [ox, oy],
                    "text": text,
                    "font": str(span.get("font", "Helvetica")),
                    "size": round(float(span.get("size", 12.0)), 1),
                    "flags": int(span.get("flags", 0)),
                    "color": f"#{color_int:06x}",
                })
    return spans_out


def inspect_file_paths(paths: list[str]) -> list[dict]:
    results = []
    for p_str in paths:
        p = Path(p_str)
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        cat = detect_category(ext)
        targets = [t for t in FORMAT_MAP.get(cat, []) if t != ext] if cat else []
        results.append({
            "path": str(p),
            "name": p.name,
            "ext": ext.upper().lstrip("."),
            "size": human_size(p.stat().st_size),
            "category": cat or "unknown",
            "targets": targets,
        })
    return results


class WorkbenchApi:
    def __init__(self):
        self._window = None

    def get_app_version(self) -> str:
        return APP_VERSION

    def load_theme_prefs(self) -> dict:
        cfg = _theme_config_path()
        try:
            if not cfg.is_file():
                return {"ok": True, "prefs": None}
            data = json.loads(cfg.read_text(encoding="utf-8"))
            return {"ok": True, "prefs": data if isinstance(data, dict) else None}
        except Exception as exc:
            return {"ok": False, "prefs": None, "error": str(exc)}

    def save_theme_prefs(self, prefs: dict) -> dict:
        cfg = _theme_config_path()
        try:
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text(json.dumps(prefs or {}, indent=2), encoding="utf-8")
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def _urlopen_ssl(self, req: urllib.request.Request, timeout: int = 6):
        try:
            ctx = ssl.create_default_context()
            return urllib.request.urlopen(req, timeout=timeout, context=ctx)
        except Exception:
            unverified = ssl._create_unverified_context()
            return urllib.request.urlopen(req, timeout=timeout, context=unverified)

    def check_for_updates(self) -> dict:
        url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Winkc-Updater",
                "Accept": "application/vnd.github+json",
            },
        )
        try:
            with self._urlopen_ssl(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            latest_version = str(data.get("tag_name", "")).strip()
            download_url = ""
            for asset in data.get("assets") or []:
                if str(asset.get("name", "")).lower() == "winkc.exe":
                    download_url = str(asset.get("browser_download_url", ""))
                    break
            update_available = bool(latest_version) and (
                _parse_semver(latest_version) > _parse_semver(APP_VERSION)
            )
            return {
                "update_available": update_available,
                "current_version": APP_VERSION,
                "latest_version": latest_version,
                "download_url": download_url,
                "release_notes": str(data.get("body", "") or ""),
            }
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, Exception) as exc:
            return {
                "update_available": False,
                "current_version": APP_VERSION,
                "error": str(exc),
            }

    def perform_self_update(self, download_url: str = "") -> dict:
        try:
            is_frozen = getattr(sys, "frozen", False)
            tmp_dir = tempfile.gettempdir()
            updater_vbs = os.path.join(tmp_dir, "winkc_run_hidden.vbs")
            vbs_script = (
                'Set WshShell = CreateObject("WScript.Shell")\r\n'
                'cmd = """" & WScript.Arguments(0) & """"\r\n'
                'For i = 1 To WScript.Arguments.Count - 1\r\n'
                '    cmd = cmd & " """ & WScript.Arguments(i) & """"\r\n'
                'Next\r\n'
                'WshShell.Run cmd, 0, False\r\n'
                'CreateObject("Scripting.FileSystemObject").DeleteFile WScript.ScriptFullName\r\n'
            )

            # Branch A: Running from Python source (Winkc.bat / pythonw.exe)
            if not is_frozen:
                app_dir = os.path.dirname(os.path.abspath(__file__))
                git_updated = False
                if os.path.isdir(os.path.join(app_dir, ".git")) and shutil.which("git"):
                    fetch = subprocess.run(
                        ["git", "-C", app_dir, "fetch", "origin", "main"],
                        capture_output=True,
                        text=True,
                    )
                    if fetch.returncode == 0:
                        reset = subprocess.run(
                            ["git", "-C", app_dir, "reset", "--hard", "origin/main"],
                            capture_output=True,
                            text=True,
                        )
                        if reset.returncode == 0:
                            git_updated = True

                if not git_updated:
                    zip_url = f"https://github.com/{GITHUB_REPO}/archive/refs/heads/main.zip"
                    req = urllib.request.Request(zip_url, headers={"User-Agent": "Winkc-Updater"})
                    with tempfile.TemporaryDirectory() as ztmp:
                        zip_path = os.path.join(ztmp, "main.zip")
                        with self._urlopen_ssl(req, timeout=60) as resp, open(zip_path, "wb") as zf_out:
                            while True:
                                chunk = resp.read(65536)
                                if not chunk:
                                    break
                                zf_out.write(chunk)
                        with zipfile.ZipFile(zip_path, "r") as zf:
                            for member in zf.namelist():
                                base_name = os.path.basename(member)
                                if base_name in ("desktop_web.py", "ui.html") and not member.endswith("/"):
                                    with zf.open(member) as src_f, open(os.path.join(app_dir, base_name), "wb") as dst_f:
                                        shutil.copyfileobj(src_f, dst_f)

                bat_launcher = os.path.join(app_dir, "Winkc.bat")
                restart_bat = os.path.join(tmp_dir, "winkc_restart_bat.bat")
                bat_script = (
                    "@echo off\r\n"
                    "timeout /t 1 /nobreak >nul\r\n"
                    'explorer.exe "%~1"\r\n'
                    'del "%~f0" >nul 2>&1\r\n'
                    "exit\r\n"
                )
                with open(restart_bat, "w", encoding="utf-8") as bf:
                    bf.write(bat_script)
                with open(updater_vbs, "w", encoding="utf-8") as vf:
                    vf.write(vbs_script)
                subprocess.Popen(["wscript.exe", updater_vbs, restart_bat, bat_launcher], close_fds=True)
                os._exit(0)

            # Branch B: Frozen compiled Winkc.exe
            if not download_url:
                info = self.check_for_updates()
                if info.get("error"):
                    return {"ok": False, "message": f"Update check failed: {info['error']}"}
                download_url = info.get("download_url", "")
                if not download_url:
                    return {"ok": False, "message": "No Winkc.exe binary found in the latest GitHub release."}

            if not str(download_url).startswith("https://"):
                return {"ok": False, "message": "Invalid Winkc.exe download URL."}

            staged_exe = os.path.join(tmp_dir, "Winkc_latest.exe")
            updater_bat = os.path.join(tmp_dir, "winkc_update_swap.bat")
            current_exe = os.path.abspath(sys.executable)

            req = urllib.request.Request(download_url, headers={"User-Agent": "Winkc-Updater"})
            with self._urlopen_ssl(req, timeout=60) as resp, open(staged_exe, "wb") as fh:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fh.write(chunk)

            if os.path.getsize(staged_exe) <= 1_000_000:
                try:
                    os.remove(staged_exe)
                except OSError:
                    pass
                return {"ok": False, "message": "Downloaded update is incomplete (<= 1,000,000 bytes)."}

            bat_script = (
                "@echo off\r\n"
                "timeout /t 2 /nobreak >nul\r\n"
                ":retry\r\n"
                'del /f /q "%~1" >nul 2>&1\r\n'
                'if exist "%~1" (\r\n'
                "    timeout /t 1 /nobreak >nul\r\n"
                "    goto retry\r\n"
                ")\r\n"
                'move /y "%~2" "%~1" >nul\r\n'
                'explorer.exe "%~1"\r\n'
                'del "%~f0" >nul 2>&1\r\n'
                "exit\r\n"
            )
            with open(updater_bat, "w", encoding="utf-8") as bf:
                bf.write(bat_script)
            with open(updater_vbs, "w", encoding="utf-8") as vf:
                vf.write(vbs_script)

            subprocess.Popen(["wscript.exe", updater_vbs, updater_bat, current_exe, staged_exe], close_fds=True)
            os._exit(0)
        except Exception as exc:
            print(f"[Winkc] perform_self_update failed: {exc}", file=sys.stderr, flush=True)
            traceback.print_exc(file=sys.stderr)
            return {"ok": False, "message": str(exc)}

    def update_app(self, download_url: str = "") -> dict:
        return self.perform_self_update(download_url)

    def download_and_install_update(self, download_url: str) -> dict:
        return self.perform_self_update(download_url)

    def pick_files(self, filter_mode: str | bool = "all", allow_txt: bool = False):
        if allow_txt or filter_mode == "annotate":
            file_types = ("Supported Files (*.pdf;*.txt)", "PDF Files (*.pdf)", "Text Files (*.txt)")
        elif filter_mode is True or filter_mode == "pdf":
            file_types = ("PDF Files (*.pdf)",)
        elif filter_mode == "image":
            file_types = ("Image Files (*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tiff)",)
        elif filter_mode == "word":
            file_types = ("Word Documents (*.docx)",)
        else:
            file_types = ("All Files (*.*)",)
        try:
            paths = self._window.create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=True, file_types=file_types
            )
            if not paths:
                return []
            return inspect_file_paths(list(paths))
        except Exception as exc:
            print(f"[Winkc] pick_files failed: {exc}", file=sys.stderr, flush=True)
            traceback.print_exc(file=sys.stderr)
            raise

    def select_annotate_file(self) -> str | None:
        try:
            paths = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                allow_multiple=False,
                file_types=("Supported Files (*.pdf;*.txt)", "PDF Files (*.pdf)", "Text Files (*.txt)"),
            )
            if not paths:
                return None
            selected = paths if isinstance(paths, str) else paths[0]
            return str(selected)
        except Exception as exc:
            print(f"[Winkc] select_annotate_file failed: {exc}", file=sys.stderr, flush=True)
            traceback.print_exc(file=sys.stderr)
            raise

    def inspect_dropped_paths(self, paths: list[str]):
        return inspect_file_paths(paths)

    def pick_save_pdf(self, default_name: str = "edited.pdf") -> str:
        save_res = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename=default_name,
            file_types=("PDF Files (*.pdf)",),
        )
        if not save_res:
            return ""
        return str(save_res if isinstance(save_res, str) else save_res[0])

    def get_pdf_page_preview(self, pdf_path: str, page_index: int = 0) -> dict:
        src = Path(pdf_path)
        if not src.is_file():
            return {"ok": False, "message": "PDF file not found."}
        doc = fitz.open(stream=src.read_bytes(), filetype="pdf")
        try:
            total_pages = len(doc)
            if total_pages == 0:
                return {"ok": False, "message": "PDF has no pages."}
            idx = max(0, min(int(page_index), total_pages - 1))
            page = doc[idx]
            pw = max(1.0, float(page.rect.width))
            ph = max(1.0, float(page.rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
            image_b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
            text_spans = _extract_text_spans(page, pw, ph)
            return {
                "ok": True,
                "page_index": idx,
                "total_pages": total_pages,
                "width": pix.width,
                "height": pix.height,
                "pdf_width": pw,
                "pdf_height": ph,
                "image_b64": image_b64,
                "text_spans": text_spans,
            }
        finally:
            doc.close()

    def apply_pdf_edits(self, pdf_path: str, output_path: str | None, edits_by_page: dict) -> dict:
        src = Path(pdf_path)
        if not src.is_file():
            return {"ok": False, "message": "Source PDF not found."}

        if not output_path:
            chosen = self.pick_save_pdf(f"{src.stem}_edited.pdf")
            if not chosen:
                return {"ok": False, "message": "Export cancelled."}
            output_path = chosen

        doc = fitz.open(stream=src.read_bytes(), filetype="pdf")
        try:
            total_pages = len(doc)
            for page_key, page_edits in (edits_by_page or {}).items():
                try:
                    idx = int(page_key)
                except (TypeError, ValueError):
                    continue
                if not (0 <= idx < total_pages) or not page_edits:
                    continue

                page = doc[idx]
                pw = max(1.0, float(page.rect.width))
                ph = max(1.0, float(page.rect.height))

                if isinstance(page_edits, dict):
                    replacements = list(page_edits.get("replaced_texts") or [])
                    texts = list(page_edits.get("added_texts") or [])
                    inks = list(page_edits.get("inks") or [])
                else:
                    replacements = [e for e in page_edits if e.get("type") == "replace"]
                    texts = [e for e in page_edits if e.get("type") == "text"]
                    inks = [e for e in page_edits if e.get("type") == "ink"]

                if replacements:
                    for rep in replacements:
                        nx0, ny0, nx1, ny1 = [float(v) for v in rep["bbox"]]
                        rect = fitz.Rect(nx0 * pw, ny0 * ph, nx1 * pw, ny1 * ph)
                        redact_rect = fitz.Rect(rect.x0, rect.y0 + 1, rect.x1, rect.y1 - 1)
                        if redact_rect.y1 <= redact_rect.y0:
                            redact_rect = rect
                        page.add_redact_annot(redact_rect, fill=None)
                    page.apply_redactions(
                        images=fitz.PDF_REDACT_IMAGE_NONE,
                        graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                    )

                    for rep in replacements:
                        new_text = str(rep.get("new_text", ""))
                        if not new_text:
                            continue
                        nx0, ny0, nx1, ny1 = [float(v) for v in rep["bbox"]]
                        rect = fitz.Rect(nx0 * pw, ny0 * ph, nx1 * pw, ny1 * ph)
                        fontsize = float(rep.get("fontsize") or rep.get("font_size") or rep.get("size") or 12)
                        color = _hex_to_rgb01(rep.get("color", "#000000"), (0.0, 0.0, 0.0))
                        fontname = _map_pdf_font(str(rep.get("font", "")), int(rep.get("flags", 0)))
                        orig = rep.get("origin")
                        if isinstance(orig, (list, tuple)) and len(orig) >= 2:
                            insert_pt = fitz.Point(float(orig[0]) * pw, float(orig[1]) * ph)
                        else:
                            insert_pt = fitz.Point(rect.x0, rect.y1 - (fontsize * 0.2))
                        page.insert_text(
                            insert_pt,
                            new_text,
                            fontname=fontname,
                            fontsize=fontsize,
                            color=color,
                        )

                for txt in texts:
                    content = str(txt.get("text", ""))
                    if not content:
                        continue
                    x = float(txt["x"]) * pw
                    y = float(txt["y"]) * ph
                    fontsize = float(txt.get("fontsize") or txt.get("font_size") or 14)
                    color = _hex_to_rgb01(txt.get("color", "#000000"), (0.0, 0.0, 0.0))
                    raw_font = str(txt.get("fontname") or txt.get("font") or "helv")
                    base14 = {"helv", "hebo", "heit", "hebi", "tiro", "tibo", "tiit", "tibi", "cour", "cobo", "coit", "cobi"}
                    fontname = raw_font if raw_font in base14 else _map_pdf_font(raw_font, int(txt.get("flags", 0)))
                    page.insert_text(
                        fitz.Point(x, y + fontsize),
                        content,
                        fontname=fontname,
                        fontsize=fontsize,
                        color=color,
                    )

                for ink in inks:
                    raw_pts = ink.get("points") or []
                    if not raw_pts:
                        continue
                    pts = [fitz.Point(float(pt[0]) * pw, float(pt[1]) * ph) for pt in raw_pts]
                    if len(pts) == 1:
                        pts.append(fitz.Point(pts[0].x + 0.5, pts[0].y + 0.5))
                    color = _hex_to_rgb01(ink.get("color", "#ef4444"), (0.937, 0.267, 0.267))
                    width = float(ink.get("width", 3))
                    annot = page.add_ink_annot([[(p.x, p.y) for p in pts]])
                    annot.set_colors(stroke=color)
                    annot.set_border(width=width)
                    annot.update()

            out_bytes = doc.tobytes(garbage=3, deflate=True)
            out_file = Path(output_path)
            out_file.write_bytes(out_bytes)
            src_size = src.stat().st_size
            out_size = len(out_bytes)
            return {
                "ok": True,
                "output": str(out_file),
                "source_bytes": src_size,
                "output_bytes": out_size,
                "message": f"Saved edited PDF to {out_file.name}",
            }
        except Exception as exc:
            return {"ok": False, "message": str(exc)}
        finally:
            doc.close()

    def load_txt_pages(self, txt_path: str, lines_per_page: int = 45) -> dict:
        src = Path(txt_path)
        if not src.is_file():
            return {"ok": False, "message": "Text file not found."}
        try:
            raw_text = src.read_text(encoding="utf-8", errors="replace")
            lines = raw_text.splitlines()
            chunk_size = max(1, int(lines_per_page))
            pages = ["\n".join(lines[i:i + chunk_size]) for i in range(0, len(lines), chunk_size)]
            if not pages:
                pages = [""]
            return {"ok": True, "pages": pages, "total_pages": len(pages)}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def save_txt_pages(self, output_path: str | None, pages_list: list[str], default_name: str = "edited.txt") -> dict:
        try:
            if not output_path:
                save_res = self._window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    save_filename=default_name,
                    file_types=("Text Files (*.txt)",),
                )
                if not save_res:
                    return {"ok": False, "message": "Export cancelled."}
                output_path = str(save_res if isinstance(save_res, str) else save_res[0])

            content = "\n".join(str(p) for p in (pages_list or []))
            out_file = Path(output_path)
            out_file.write_text(content, encoding="utf-8")
            return {
                "ok": True,
                "output": str(out_file),
                "output_bytes": len(content.encode("utf-8")),
                "message": f"Saved edited TXT to {out_file.name}",
            }
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def preview_any_file(self, file_path: str, page_index: int = 0) -> dict:
        src = Path(file_path)
        if not src.is_file():
            return {"ok": False, "message": "File not found."}
        ext = src.suffix.lower()
        size_bytes = src.stat().st_size
        size_human = human_size(size_bytes)

        try:
            if ext == ".pdf":
                doc = fitz.open(stream=src.read_bytes(), filetype="pdf")
                try:
                    total = len(doc)
                    if total == 0:
                        return {"ok": False, "message": "PDF has no pages."}
                    idx = max(0, min(int(page_index), total - 1))
                    pix = doc[idx].get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
                    b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
                    return {
                        "ok": True,
                        "kind": "image",
                        "ext": "PDF",
                        "name": src.name,
                        "size_bytes": size_bytes,
                        "size_human": size_human,
                        "page_index": idx,
                        "total_pages": total,
                        "width": pix.width,
                        "height": pix.height,
                        "image_b64": b64,
                    }
                finally:
                    doc.close()

            if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".tiff", ".gif"):
                with Image.open(io.BytesIO(src.read_bytes())) as img:
                    if img.mode not in ("RGB", "RGBA"):
                        img = img.convert("RGBA")
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                    w, h = img.size
                return {
                    "ok": True,
                    "kind": "image",
                    "ext": ext.upper().lstrip("."),
                    "name": src.name,
                    "size_bytes": size_bytes,
                    "size_human": size_human,
                    "page_index": 0,
                    "total_pages": 1,
                    "width": w,
                    "height": h,
                    "image_b64": b64,
                }

            if ext in (".txt", ".md", ".csv", ".json", ".html", ".rst"):
                raw_text = src.read_text(encoding="utf-8", errors="replace")
                lines = raw_text.splitlines()
                chunk = 45
                pages = ["\n".join(lines[i:i + chunk]) for i in range(0, len(lines), chunk)] or [""]
                idx = max(0, min(int(page_index), len(pages) - 1))
                return {
                    "ok": True,
                    "kind": "text",
                    "ext": ext.upper().lstrip("."),
                    "name": src.name,
                    "size_bytes": size_bytes,
                    "size_human": size_human,
                    "page_index": idx,
                    "total_pages": len(pages),
                    "text": pages[idx],
                }

            if ext == ".docx":
                import docx as python_docx
                d = python_docx.Document(io.BytesIO(src.read_bytes()))
                lines = [p.text for p in d.paragraphs if p.text.strip()]
                for tbl in d.tables:
                    for row in tbl.rows:
                        row_txt = " | ".join(c.text.strip() for c in row.cells)
                        if row_txt.strip(" |"):
                            lines.append(row_txt)
                if not lines:
                    lines = ["(Empty DOCX document)"]
                chunk = 40
                pages = ["\n".join(lines[i:i + chunk]) for i in range(0, len(lines), chunk)]
                idx = max(0, min(int(page_index), len(pages) - 1))
                return {
                    "ok": True,
                    "kind": "text",
                    "ext": "DOCX",
                    "name": src.name,
                    "size_bytes": size_bytes,
                    "size_human": size_human,
                    "page_index": idx,
                    "total_pages": len(pages),
                    "text": pages[idx],
                }

            if ext == ".xlsx":
                xf = pd.ExcelFile(io.BytesIO(src.read_bytes()))
                sheets = xf.sheet_names or ["Sheet1"]
                idx = max(0, min(int(page_index), len(sheets) - 1))
                sheet_name = sheets[idx]
                df = xf.parse(sheet_name)
                preview_txt = f"[Sheet: {sheet_name}]\n\n" + df.head(60).to_string(index=False)
                return {
                    "ok": True,
                    "kind": "text",
                    "ext": "XLSX",
                    "name": src.name,
                    "size_bytes": size_bytes,
                    "size_human": size_human,
                    "page_index": idx,
                    "total_pages": len(sheets),
                    "text": preview_txt,
                }

            return {
                "ok": True,
                "kind": "meta",
                "ext": ext.upper().lstrip("."),
                "name": src.name,
                "size_bytes": size_bytes,
                "size_human": size_human,
                "page_index": 0,
                "total_pages": 1,
                "text": f"{src.name} ({size_human}) — ready.",
            }
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def save_output_copy(self, source_path: str) -> dict:
        src = Path(source_path)
        if not src.is_file():
            return {"ok": False, "message": "Output file not found."}
        ext = src.suffix.lower()
        ft_label = f"{ext.upper().lstrip('.')} Files (*{ext})" if ext else "All Files (*.*)"
        save_res = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename=src.name,
            file_types=(ft_label, "All Files (*.*)"),
        )
        if not save_res:
            return {"ok": False, "message": "Save cancelled."}
        dest = Path(save_res if isinstance(save_res, str) else save_res[0])
        dest.write_bytes(src.read_bytes())
        return {"ok": True, "output": str(dest), "message": f"Saved copy to {dest.name}"}

    def open_local_file(self, file_path: str) -> dict:
        p = Path(file_path)
        if not p.is_file():
            return {"ok": False, "message": "File not found."}
        try:
            os.startfile(str(p))
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def run_job(self, mode: str, file_paths: list[str], options: dict):
        files = [Path(p) for p in file_paths]
        if not files:
            return {"ok": False, "message": "No files queued."}

        source_bytes = sum(p.stat().st_size for p in files if p.is_file())

        try:
            if mode == "merge":
                save_res = self._window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    save_filename="merged.pdf",
                    file_types=("PDF Files (*.pdf)",),
                )
                if not save_res:
                    return {"ok": False, "message": "Export cancelled."}
                save_path = Path(save_res if isinstance(save_res, str) else save_res[0])

                writer = PdfWriter()
                statuses = []
                for p in files:
                    reader = PdfReader(io.BytesIO(p.read_bytes()))
                    for page in reader.pages:
                        writer.add_page(page)
                    statuses.append({"path": str(p), "status": "Merged"})

                buf = io.BytesIO()
                writer.write(buf)
                out_raw = buf.getvalue()
                save_path.write_bytes(out_raw)
                return {
                    "ok": True,
                    "message": f"Merged PDF saved to {save_path.name}",
                    "statuses": statuses,
                    "outputs": [str(save_path)],
                    "primary_output": str(save_path),
                    "source_bytes": source_bytes,
                    "output_bytes": len(out_raw),
                }

            if mode == "img2pdf":
                save_res = self._window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    save_filename="images_combined.pdf",
                    file_types=("PDF Files (*.pdf)",),
                )
                if not save_res:
                    return {"ok": False, "message": "Export cancelled."}
                save_path = Path(save_res if isinstance(save_res, str) else save_res[0])

                pil_pages = []
                statuses = []
                for p in files:
                    with Image.open(io.BytesIO(p.read_bytes())) as im:
                        pil_pages.append(im.convert("RGB"))
                    statuses.append({"path": str(p), "status": "Added"})
                if not pil_pages:
                    return {"ok": False, "message": "No valid image files queued."}
                buf = io.BytesIO()
                pil_pages[0].save(buf, format="PDF", save_all=True, append_images=pil_pages[1:])
                out_raw = buf.getvalue()
                save_path.write_bytes(out_raw)
                return {
                    "ok": True,
                    "message": f"Saved PDF to {save_path.name}",
                    "statuses": statuses,
                    "outputs": [str(save_path)],
                    "primary_output": str(save_path),
                    "source_bytes": source_bytes,
                    "output_bytes": len(out_raw),
                }

            dir_res = self._window.create_file_dialog(webview.FOLDER_DIALOG)
            if not dir_res:
                return {"ok": False, "message": "Export cancelled."}
            out_dir = Path(dir_res[0])
            before_mtimes = {f: f.stat().st_mtime_ns for f in out_dir.iterdir() if f.is_file()}

            statuses = []
            for p in files:
                try:
                    if mode == "convert":
                        status = self._convert_single(p, out_dir, options.get("target_ext", ""))
                    elif mode == "split":
                        status = self._split_single(p, out_dir, options.get("range", ""))
                    elif mode == "remove":
                        status = self._remove_pages_single(p, out_dir, options.get("pages", ""))
                    elif mode == "annotate":
                        status = self._annotate_single(p, out_dir, options)
                    elif mode == "compress":
                        status = self._compress_single(p, out_dir)
                    elif mode == "rotate":
                        status = self._rotate_single(p, out_dir, int(options.get("angle", 90)))
                    elif mode == "protect":
                        status = self._protect_single(p, out_dir, options.get("password", ""))
                    elif mode == "unlock":
                        status = self._unlock_single(p, out_dir, options.get("password", ""))
                    else:
                        status = "Unknown mode"
                    statuses.append({"path": str(p), "status": status})
                except Exception as exc:
                    statuses.append({"path": str(p), "status": f"Error: {exc}"})

            produced = sorted(
                [
                    f for f in out_dir.iterdir()
                    if f.is_file() and (f not in before_mtimes or f.stat().st_mtime_ns != before_mtimes[f])
                ],
                key=lambda f: f.stat().st_mtime_ns,
                reverse=True,
            )
            out_bytes = sum(f.stat().st_size for f in produced)
            out_strs = [str(f) for f in produced]
            return {
                "ok": True,
                "message": f"Finished exporting to {out_dir}",
                "statuses": statuses,
                "outputs": out_strs,
                "primary_output": out_strs[0] if out_strs else "",
                "source_bytes": source_bytes,
                "output_bytes": out_bytes,
            }

        except Exception as e:
            return {"ok": False, "message": str(e)}

    def _convert_single(self, src_path: Path, out_dir: Path, target_ext: str) -> str:
        src_ext = src_path.suffix.lower()
        cat = detect_category(src_ext)
        if not cat or target_ext not in FORMAT_MAP.get(cat, []):
            return "Skipped"

        dest = out_dir / f"{src_path.stem}{target_ext}"

        if cat == "image":
            with Image.open(io.BytesIO(src_path.read_bytes())) as img:
                if target_ext in [".jpg", ".jpeg"] and img.mode in ("RGBA", "P"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                fmt = "JPEG" if target_ext in [".jpg", ".jpeg"] else target_ext.lstrip(".").upper()
                img.save(buf, format=fmt)
                dest.write_bytes(buf.getvalue())

        elif cat == "data":
            df = (
                pd.read_csv(src_path) if src_ext == ".csv"
                else pd.read_excel(src_path) if src_ext == ".xlsx"
                else pd.read_json(src_path)
            )
            if target_ext == ".csv":
                dest.write_text(df.to_csv(index=False), encoding="utf-8")
            elif target_ext == ".xlsx":
                buf = io.BytesIO()
                df.to_excel(buf, index=False)
                dest.write_bytes(buf.getvalue())
            elif target_ext == ".json":
                dest.write_text(df.to_json(orient="records", indent=2), encoding="utf-8")
            elif target_ext == ".html":
                dest.write_text(df.to_html(index=False), encoding="utf-8")
            elif target_ext == ".md":
                dest.write_text(df.to_markdown(index=False), encoding="utf-8")

        elif cat == "document":
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_out = Path(tmpdir) / f"out{target_ext}"
                if target_ext == ".pdf":
                    # Convert Word/Markdown/HTML to HTML via pypandoc, then render cleanly to PDF via PyMuPDF Story
                    html_str = pypandoc.convert_file(str(src_path), "html")
                    story = fitz.Story(html=html_str)
                    writer = fitz.DocumentWriter(str(tmp_out))
                    mediabox = fitz.paper_rect("a4")
                    where = mediabox + (48, 48, -48, -48)
                    more = True
                    while more:
                        dev = writer.begin_page(mediabox)
                        more, _ = story.place(where)
                        story.draw(dev, None)
                        writer.end_page()
                    writer.close()
                else:
                    pypandoc.convert_file(str(src_path), target_ext.lstrip("."), outputfile=str(tmp_out))
                dest.write_bytes(tmp_out.read_bytes())

        elif cat == "pdf":
            if target_ext == ".docx":
                with tempfile.TemporaryDirectory() as tmpdir:
                    tmp_pdf = Path(tmpdir) / "in.pdf"
                    tmp_docx = Path(tmpdir) / "out.docx"
                    tmp_pdf.write_bytes(src_path.read_bytes())
                    cv = PdfToDocxConverter(str(tmp_pdf))
                    cv.convert(str(tmp_docx))
                    cv.close()
                    dest.write_bytes(tmp_docx.read_bytes())
            else:
                doc = fitz.open(stream=src_path.read_bytes(), filetype="pdf")
                if target_ext == ".png":
                    dest.write_bytes(doc[0].get_pixmap(dpi=200).tobytes("png"))
                else:
                    dest.write_text("\n\n".join(page.get_text("text") for page in doc), encoding="utf-8")
                doc.close()

        elif cat == "media":
            if not shutil.which("ffmpeg"):
                return "FFmpeg missing"
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_out = Path(tmpdir) / f"out{target_ext}"
                subprocess.run(
                    ["ffmpeg", "-y", "-i", str(src_path), str(tmp_out)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
                )
                dest.write_bytes(tmp_out.read_bytes())

        return "Done"

    def _split_single(self, pdf_path: Path, out_dir: Path, page_range: str) -> str:
        reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
        total = len(reader.pages)
        page_range = page_range.strip()

        if page_range:
            s_str, e_str = page_range.split("-")
            start_p = max(1, int(s_str)) - 1
            end_p = min(total, int(e_str))
            writer = PdfWriter()
            for p in range(start_p, end_p):
                writer.add_page(reader.pages[p])
            buf = io.BytesIO()
            writer.write(buf)
            (out_dir / f"{pdf_path.stem}_pages_{start_p+1}-{end_p}.pdf").write_bytes(buf.getvalue())
        else:
            for idx, page in enumerate(reader.pages, start=1):
                writer = PdfWriter()
                writer.add_page(page)
                buf = io.BytesIO()
                writer.write(buf)
                (out_dir / f"{pdf_path.stem}_page_{idx}.pdf").write_bytes(buf.getvalue())
        return "Split Complete"

    def _remove_pages_single(self, pdf_path: Path, out_dir: Path, pages_spec: str) -> str:
        if not pages_spec.strip():
            return "Specify pages"
        reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
        total = len(reader.pages)
        to_remove = parse_page_selection(pages_spec, total)
        if not to_remove or len(to_remove) >= total:
            return "Invalid selection"

        writer = PdfWriter()
        for idx, page in enumerate(reader.pages):
            if idx not in to_remove:
                writer.add_page(page)

        buf = io.BytesIO()
        writer.write(buf)
        (out_dir / f"{pdf_path.stem}_trimmed.pdf").write_bytes(buf.getvalue())
        return f"Removed {len(to_remove)} pg"

    def _annotate_single(self, pdf_path: Path, out_dir: Path, options: dict) -> str:
        action = options.get("action", "note")
        text = options.get("text", "").strip()
        page_spec = options.get("page", "1").strip()
        if not text:
            return "Text required"

        doc = fitz.open(stream=pdf_path.read_bytes(), filetype="pdf")
        total = len(doc)
        target_indices = (
            list(range(total))
            if page_spec.lower() in ("all", "*")
            else sorted(parse_page_selection(page_spec or "1", total))
        )

        hits = 0
        for idx in target_indices:
            page = doc[idx]
            if action == "note":
                rect = fitz.Rect(42, 42, page.rect.width - 42, 110)
                annot = page.add_freetext_annot(
                    rect,
                    text,
                    fontsize=11,
                    text_color=(0.88, 0.28, 0.15),
                    fill_color=(1.0, 0.97, 0.94),
                )
                annot.set_border(width=0.8)
                annot.update()
                hits += 1
            elif action == "highlight":
                quads = page.search_for(text, quads=True)
                for q in quads:
                    page.add_highlight_annot(q)
                    hits += 1
            elif action == "redact":
                rects = page.search_for(text)
                for r in rects:
                    page.add_redact_annot(r, fill=(0.08, 0.09, 0.11))
                    hits += 1
                if rects:
                    page.apply_redactions()

        out_bytes = doc.tobytes(garbage=3, deflate=True)
        doc.close()
        (out_dir / f"{pdf_path.stem}_edited.pdf").write_bytes(out_bytes)
        return f"Updated ({hits})"

    def _compress_single(self, pdf_path: Path, out_dir: Path) -> str:
        raw = pdf_path.read_bytes()
        doc = fitz.open(stream=raw, filetype="pdf")
        comp = doc.tobytes(garbage=4, deflate=True, clean=True)
        doc.close()
        (out_dir / f"{pdf_path.stem}_compressed.pdf").write_bytes(comp)
        saved = max(0, round((1 - len(comp) / max(1, len(raw))) * 100))
        return f"Done (-{saved}%)"

    def _rotate_single(self, pdf_path: Path, out_dir: Path, angle: int) -> str:
        reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
        writer = PdfWriter()
        for page in reader.pages:
            page.rotate(angle)
            writer.add_page(page)
        buf = io.BytesIO()
        writer.write(buf)
        (out_dir / f"{pdf_path.stem}_rotated.pdf").write_bytes(buf.getvalue())
        return f"Rotated {angle}°"

    def _protect_single(self, pdf_path: Path, out_dir: Path, pwd: str) -> str:
        if not pwd:
            return "Password required"
        reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        writer.encrypt(user_password=pwd, owner_password=pwd, algorithm="AES-256")
        buf = io.BytesIO()
        writer.write(buf)
        (out_dir / f"{pdf_path.stem}_protected.pdf").write_bytes(buf.getvalue())
        return "AES-256 Locked"

    def _unlock_single(self, pdf_path: Path, out_dir: Path, pwd: str) -> str:
        reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
        if reader.is_encrypted and reader.decrypt(pwd) == 0:
            return "Wrong Password"
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        buf = io.BytesIO()
        writer.write(buf)
        (out_dir / f"{pdf_path.stem}_unlocked.pdf").write_bytes(buf.getvalue())
        return "Unlocked"


def bind_native_drag_drop(window):
    def on_drop(e):
        files = e.get("dataTransfer", {}).get("files", [])
        paths = [f["pywebviewFullPath"] for f in files if "pywebviewFullPath" in f]
        if paths:
            items = inspect_file_paths(paths)
            window.evaluate_js(f"window.addExternalFiles({json.dumps(items)})")

    window.dom.document.events.dragover += DOMEventHandler(lambda e: None, prevent_default=True)
    window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True, stop_propagation=True)


if __name__ == "__main__":
    api = WorkbenchApi()
    html_file = get_resource_path("ui.html")
    window = webview.create_window(
        "Winkc",
        url=html_file.as_uri(),
        js_api=api,
        width=1240,
        height=780,
        min_size=(980, 620),
    )
    api._window = window
    webview.start(bind_native_drag_drop, window)