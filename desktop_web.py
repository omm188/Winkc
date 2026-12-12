import io
import sys
import json
import shutil
import tempfile
import subprocess
from pathlib import Path

import webview
from webview.dom import DOMEventHandler
from PIL import Image
import pandas as pd
import pypandoc
import fitz  # PyMuPDF
from pypdf import PdfReader, PdfWriter
from pdf2docx import Converter as PdfToDocxConverter


FORMAT_MAP = {
    "image": [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".tiff"],
    "data": [".csv", ".xlsx", ".json", ".html", ".md"],
    "document": [".pdf", ".docx", ".md", ".html", ".txt", ".epub", ".rst"],
    "pdf": [".docx", ".txt", ".md", ".html", ".png"],
    "media": [".mp4", ".mkv", ".avi", ".mp3", ".wav", ".flac", ".gif"],
}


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

    def pick_files(self, pdf_only: bool = False):
        file_types = ("PDF Files (*.pdf)",) if pdf_only else ("All Files (*.*)",)
        paths = self._window.create_file_dialog(
            webview.OPEN_DIALOG, allow_multiple=True, file_types=file_types
        )
        if not paths:
            return []
        return inspect_file_paths(list(paths))

    def inspect_dropped_paths(self, paths: list[str]):
        return inspect_file_paths(paths)

    def run_job(self, mode: str, file_paths: list[str], options: dict):
        files = [Path(p) for p in file_paths]
        if not files:
            return {"ok": False, "message": "No files queued."}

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
                save_path.write_bytes(buf.getvalue())
                return {"ok": True, "message": f"Merged PDF saved to {save_path.name}", "statuses": statuses}

            dir_res = self._window.create_file_dialog(webview.FOLDER_DIALOG)
            if not dir_res:
                return {"ok": False, "message": "Export cancelled."}
            out_dir = Path(dir_res[0])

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

            return {"ok": True, "message": f"Finished exporting to {out_dir}", "statuses": statuses}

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
        "Workbench Studio",
        url=html_file.as_uri(),
        js_api=api,
        width=1040,
        height=660,
        min_size=(860, 540),
    )
    api._window = window
    webview.start(bind_native_drag_drop, window)