import io
import os
import sys
import shutil
import tempfile
import subprocess
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox, QFileDialog, QAbstractItemView, QFrame, QLineEdit,
    QMessageBox, QStackedWidget
)

from PIL import Image
import pandas as pd
import pypandoc
import fitz  # PyMuPDF
from pypdf import PdfReader, PdfWriter


# ---------------------------------------------------------------------------
# 1. CONVERSION & PDF ENGINE (ZERO PERSISTENT STORAGE)
# ---------------------------------------------------------------------------
FORMAT_MAP = {
    "image": [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".tiff"],
    "data": [".csv", ".xlsx", ".json", ".html", ".md"],
    "document": [".docx", ".md", ".html", ".txt", ".epub", ".rst"],
    "pdf": [".txt", ".md", ".html", ".png"],
    "media": [".mp4", ".mkv", ".avi", ".mp3", ".wav", ".flac", ".gif"],
}

PDF_ONLY_MODES = {"merge", "split", "compress", "rotate", "protect", "unlock"}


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


class ConversionWorker(QThread):
    row_status = Signal(int, str)
    finished_all = Signal(bool, str)

    def __init__(self, mode: str, files: list[Path], options: dict):
        super().__init__()
        self.mode = mode
        self.files = files
        self.options = options

    def run(self):
        try:
            if self.mode == "convert":
                self._run_universal_convert()
            elif self.mode == "merge":
                self._run_merge_pdf()
            elif self.mode == "split":
                self._run_split_pdf()
            elif self.mode == "compress":
                self._run_compress_pdf()
            elif self.mode == "rotate":
                self._run_rotate_pdf()
            elif self.mode == "protect":
                self._run_protect_pdf()
            elif self.mode == "unlock":
                self._run_unlock_pdf()
        except Exception as e:
            self.finished_all.emit(False, str(e))

    def _run_universal_convert(self):
        target_ext = self.options["target_ext"]
        out_dir = Path(self.options["out_dir"])

        for idx, src_path in enumerate(self.files):
            self.row_status.emit(idx, "Processing...")
            src_ext = src_path.suffix.lower()
            category = detect_category(src_ext)
            dest_path = out_dir / f"{src_path.stem}{target_ext}"

            if not category or target_ext not in FORMAT_MAP.get(category, []):
                self.row_status.emit(idx, "Skipped (Incompatible)")
                continue

            try:
                if category == "image":
                    raw_bytes = src_path.read_bytes()
                    with Image.open(io.BytesIO(raw_bytes)) as img:
                        if target_ext in [".jpg", ".jpeg"] and img.mode in ("RGBA", "P"):
                            img = img.convert("RGB")
                        out_buf = io.BytesIO()
                        fmt = "JPEG" if target_ext in [".jpg", ".jpeg"] else target_ext.lstrip(".").upper()
                        img.save(out_buf, format=fmt)
                        dest_path.write_bytes(out_buf.getvalue())

                elif category == "data":
                    if src_ext == ".csv":
                        df = pd.read_csv(src_path)
                    elif src_ext == ".xlsx":
                        df = pd.read_excel(src_path)
                    elif src_ext == ".json":
                        df = pd.read_json(src_path)
                    else:
                        raise ValueError(f"Cannot parse {src_ext} as table")

                    if target_ext == ".csv":
                        dest_path.write_text(df.to_csv(index=False), encoding="utf-8")
                    elif target_ext == ".xlsx":
                        buf = io.BytesIO()
                        df.to_excel(buf, index=False)
                        dest_path.write_bytes(buf.getvalue())
                    elif target_ext == ".json":
                        dest_path.write_text(df.to_json(orient="records", indent=2), encoding="utf-8")
                    elif target_ext == ".html":
                        dest_path.write_text(df.to_html(index=False), encoding="utf-8")
                    elif target_ext == ".md":
                        dest_path.write_text(df.to_markdown(index=False), encoding="utf-8")

                elif category == "document":
                    with tempfile.TemporaryDirectory() as tmpdir:
                        tmp_out = Path(tmpdir) / f"out{target_ext}"
                        pypandoc.convert_file(str(src_path), target_ext.lstrip("."), outputfile=str(tmp_out))
                        dest_path.write_bytes(tmp_out.read_bytes())

                elif category == "pdf":
                    doc = fitz.open(stream=src_path.read_bytes(), filetype="pdf")
                    if target_ext == ".png":
                        pix = doc[0].get_pixmap(dpi=200)
                        dest_path.write_bytes(pix.tobytes("png"))
                    else:
                        text = "\n\n".join(page.get_text("text") for page in doc)
                        dest_path.write_text(text, encoding="utf-8")
                    doc.close()

                elif category == "media":
                    if not shutil.which("ffmpeg"):
                        self.row_status.emit(idx, "Error: FFmpeg missing")
                        continue
                    with tempfile.TemporaryDirectory() as tmpdir:
                        tmp_out = Path(tmpdir) / f"out{target_ext}"
                        subprocess.run(
                            ["ffmpeg", "-y", "-i", str(src_path), str(tmp_out)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
                        )
                        dest_path.write_bytes(tmp_out.read_bytes())

                self.row_status.emit(idx, "Done")
            except Exception as exc:
                self.row_status.emit(idx, f"Failed: {exc}")

        self.finished_all.emit(True, f"Exported to {out_dir}")

    def _run_merge_pdf(self):
        save_path = Path(self.options["save_path"])
        writer = PdfWriter()
        for idx, pdf_path in enumerate(self.files):
            self.row_status.emit(idx, "Merging...")
            reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
            for page in reader.pages:
                writer.add_page(page)
            self.row_status.emit(idx, "Merged")

        out_buf = io.BytesIO()
        writer.write(out_buf)
        save_path.write_bytes(out_buf.getvalue())
        self.finished_all.emit(True, f"Merged PDF saved to {save_path}")

    def _run_split_pdf(self):
        out_dir = Path(self.options["out_dir"])
        page_range = self.options.get("range", "").strip()

        for idx, pdf_path in enumerate(self.files):
            self.row_status.emit(idx, "Splitting...")
            reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
            total_pages = len(reader.pages)

            if page_range:
                start_s, end_s = page_range.split("-")
                start_p = max(1, int(start_s)) - 1
                end_p = min(total_pages, int(end_s))
                writer = PdfWriter()
                for p in range(start_p, end_p):
                    writer.add_page(reader.pages[p])
                buf = io.BytesIO()
                writer.write(buf)
                (out_dir / f"{pdf_path.stem}_pages_{start_p+1}-{end_p}.pdf").write_bytes(buf.getvalue())
            else:
                for p_num, page in enumerate(reader.pages, start=1):
                    writer = PdfWriter()
                    writer.add_page(page)
                    buf = io.BytesIO()
                    writer.write(buf)
                    (out_dir / f"{pdf_path.stem}_page_{p_num}.pdf").write_bytes(buf.getvalue())

            self.row_status.emit(idx, "Split Complete")

        self.finished_all.emit(True, f"Split files exported to {out_dir}")

    def _run_compress_pdf(self):
        out_dir = Path(self.options["out_dir"])
        for idx, pdf_path in enumerate(self.files):
            self.row_status.emit(idx, "Compressing...")
            raw_bytes = pdf_path.read_bytes()
            doc = fitz.open(stream=raw_bytes, filetype="pdf")
            compressed_bytes = doc.tobytes(garbage=4, deflate=True, clean=True)
            doc.close()

            dest_path = out_dir / f"{pdf_path.stem}_compressed.pdf"
            dest_path.write_bytes(compressed_bytes)

            ratio = max(0, round((1 - len(compressed_bytes) / max(1, len(raw_bytes))) * 100))
            self.row_status.emit(idx, f"Done (-{ratio}%)")

        self.finished_all.emit(True, f"Compressed PDFs saved to {out_dir}")

    def _run_rotate_pdf(self):
        out_dir = Path(self.options["out_dir"])
        angle = self.options["angle"]

        for idx, pdf_path in enumerate(self.files):
            self.row_status.emit(idx, f"Rotating {angle}°...")
            try:
                reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
                writer = PdfWriter()
                for page in reader.pages:
                    page.rotate(angle)
                    writer.add_page(page)

                buf = io.BytesIO()
                writer.write(buf)
                dest_path = out_dir / f"{pdf_path.stem}_rotated.pdf"
                dest_path.write_bytes(buf.getvalue())
                self.row_status.emit(idx, f"Rotated ({angle}°)")
            except Exception as exc:
                self.row_status.emit(idx, f"Failed: {exc}")

        self.finished_all.emit(True, f"Rotated PDFs saved to {out_dir}")

    def _run_protect_pdf(self):
        out_dir = Path(self.options["out_dir"])
        password = self.options["password"]

        for idx, pdf_path in enumerate(self.files):
            self.row_status.emit(idx, "Encrypting...")
            try:
                reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
                writer = PdfWriter()
                for page in reader.pages:
                    writer.add_page(page)

                writer.encrypt(user_password=password, owner_password=password, algorithm="AES-256")
                buf = io.BytesIO()
                writer.write(buf)
                dest_path = out_dir / f"{pdf_path.stem}_protected.pdf"
                dest_path.write_bytes(buf.getvalue())
                self.row_status.emit(idx, "Protected (AES-256)")
            except Exception as exc:
                self.row_status.emit(idx, f"Failed: {exc}")

        self.finished_all.emit(True, f"Protected PDFs saved to {out_dir}")

    def _run_unlock_pdf(self):
        out_dir = Path(self.options["out_dir"])
        password = self.options["password"]

        for idx, pdf_path in enumerate(self.files):
            self.row_status.emit(idx, "Decrypting...")
            try:
                reader = PdfReader(io.BytesIO(pdf_path.read_bytes()))
                if reader.is_encrypted:
                    res = reader.decrypt(password)
                    if res == 0:
                        self.row_status.emit(idx, "Wrong Password")
                        continue

                writer = PdfWriter()
                for page in reader.pages:
                    writer.add_page(page)

                buf = io.BytesIO()
                writer.write(buf)
                dest_path = out_dir / f"{pdf_path.stem}_unlocked.pdf"
                dest_path.write_bytes(buf.getvalue())
                self.row_status.emit(idx, "Unlocked")
            except Exception as exc:
                self.row_status.emit(idx, f"Failed: {exc}")

        self.finished_all.emit(True, f"Processed unlock queue to {out_dir}")


# ---------------------------------------------------------------------------
# 2. CUSTOM WORKBENCH STYLESHEETS (SWISS STUDIO DARK & LIGHT)
# ---------------------------------------------------------------------------
DARK_QSS = """
QMainWindow, QWidget#Root {
    background-color: #111214;
    color: #E6E8EB;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#Sidebar {
    background-color: #16181B;
    border-right: 1px solid #26292E;
}
QLabel#BrandTitle {
    font-size: 15px;
    font-weight: 700;
    color: #F4F5F7;
    letter-spacing: 0.4px;
}
QLabel#BrandSub {
    font-size: 11px;
    color: #7D8490;
}
QLabel#SectionTag {
    font-size: 10px;
    font-weight: 700;
    color: #636A75;
    letter-spacing: 0.8px;
    padding-left: 4px;
    margin-top: 8px;
}
QPushButton#NavBtn {
    text-align: left;
    padding: 9px 14px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
    color: #A0A7B4;
    font-weight: 500;
}
QPushButton#NavBtn:hover {
    background-color: #1F2227;
    color: #F4F5F7;
}
QPushButton#NavBtn[active="true"] {
    background-color: #24282F;
    color: #FFFFFF;
    font-weight: 600;
    border-left: 3px solid #E85D3F;
}
QFrame#TopBar, QFrame#ActionBar {
    background-color: #16181B;
    border: 1px solid #26292E;
    border-radius: 8px;
}
QTableWidget {
    background-color: #141619;
    alternate-background-color: #181A1E;
    border: 1px solid #26292E;
    border-radius: 8px;
    gridline-color: #22252A;
    selection-background-color: #262B33;
    selection-color: #FFFFFF;
}
QHeaderView::section {
    background-color: #191B1F;
    color: #8C93A0;
    padding: 8px 12px;
    border: none;
    border-bottom: 1px solid #26292E;
    font-weight: 600;
    font-size: 12px;
}
QPushButton#SecondaryBtn {
    background-color: #212429;
    border: 1px solid #30343C;
    border-radius: 6px;
    padding: 7px 14px;
    color: #E6E8EB;
    font-weight: 500;
}
QPushButton#SecondaryBtn:hover {
    background-color: #2A2E35;
}
QPushButton#PrimaryBtn {
    background-color: #E85D3F;
    border: none;
    border-radius: 6px;
    padding: 8px 18px;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #F26B4D;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #3A2A27;
    color: #7D7675;
}
QComboBox, QLineEdit {
    background-color: #1D2024;
    border: 1px solid #30343C;
    border-radius: 6px;
    padding: 6px 10px;
    color: #F4F5F7;
    min-width: 110px;
}
"""

LIGHT_QSS = """
QMainWindow, QWidget#Root {
    background-color: #F6F7F9;
    color: #181A1F;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#Sidebar {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E5EB;
}
QLabel#BrandTitle {
    font-size: 15px;
    font-weight: 700;
    color: #111317;
    letter-spacing: 0.4px;
}
QLabel#BrandSub {
    font-size: 11px;
    color: #6E7685;
}
QLabel#SectionTag {
    font-size: 10px;
    font-weight: 700;
    color: #8C95A6;
    letter-spacing: 0.8px;
    padding-left: 4px;
    margin-top: 8px;
}
QPushButton#NavBtn {
    text-align: left;
    padding: 9px 14px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
    color: #525966;
    font-weight: 500;
}
QPushButton#NavBtn:hover {
    background-color: #F0F2F5;
    color: #111317;
}
QPushButton#NavBtn[active="true"] {
    background-color: #F3F4F7;
    color: #111317;
    font-weight: 600;
    border-left: 3px solid #D94E32;
}
QFrame#TopBar, QFrame#ActionBar {
    background-color: #FFFFFF;
    border: 1px solid #E2E5EB;
    border-radius: 8px;
}
QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #FAFBFD;
    border: 1px solid #E2E5EB;
    border-radius: 8px;
    gridline-color: #ECEEF2;
    selection-background-color: #EEF1F6;
    selection-color: #111317;
}
QHeaderView::section {
    background-color: #F8F9FB;
    color: #5E6675;
    padding: 8px 12px;
    border: none;
    border-bottom: 1px solid #E2E5EB;
    font-weight: 600;
    font-size: 12px;
}
QPushButton#SecondaryBtn {
    background-color: #FFFFFF;
    border: 1px solid #D5D9E2;
    border-radius: 6px;
    padding: 7px 14px;
    color: #181A1F;
    font-weight: 500;
}
QPushButton#SecondaryBtn:hover {
    background-color: #F2F4F8;
}
QPushButton#PrimaryBtn {
    background-color: #D94E32;
    border: none;
    border-radius: 6px;
    padding: 8px 18px;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #E85D3F;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #E5C5BE;
    color: #FFFFFF;
}
QComboBox, QLineEdit {
    background-color: #FFFFFF;
    border: 1px solid #D5D9E2;
    border-radius: 6px;
    padding: 6px 10px;
    color: #181A1F;
    min-width: 110px;
}
"""


# ---------------------------------------------------------------------------
# 3. MAIN WORKBENCH STUDIO WINDOW
# ---------------------------------------------------------------------------
class WorkbenchWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Workbench Studio — Zero-Storage Local Converter")
        self.resize(1000, 640)
        self.setAcceptDrops(True)

        self.dark_mode = True
        self.current_mode = "convert"
        self.queued_files: list[Path] = []
        self.worker = None

        self._build_ui()
        self._apply_theme()
        self._switch_mode("convert")

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)

        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # --- LEFT SLIM SIDEBAR ---
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 20, 16, 16)
        side_layout.setSpacing(4)

        brand = QLabel("WORKBENCH")
        brand.setObjectName("BrandTitle")
        sub = QLabel("Local • Zero-Storage")
        sub.setObjectName("BrandSub")
        side_layout.addWidget(brand)
        side_layout.addWidget(sub)
        side_layout.addSpacing(14)

        self.nav_buttons = {}

        def add_nav_group(section_title: str, items: list[tuple[str, str]]):
            lbl = QLabel(section_title)
            lbl.setObjectName("SectionTag")
            side_layout.addWidget(lbl)
            for key, label in items:
                btn = QPushButton(label)
                btn.setObjectName("NavBtn")
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda checked=False, k=key: self._switch_mode(k))
                side_layout.addWidget(btn)
                self.nav_buttons[key] = btn

        add_nav_group("CONVERSION", [
            ("convert", "Universal Convert"),
        ])
        add_nav_group("PDF ORGANIZE & OPTIMIZE", [
            ("merge", "Merge PDFs"),
            ("split", "Split PDF"),
            ("rotate", "Rotate PDF"),
            ("compress", "Compress PDF"),
        ])
        add_nav_group("PDF SECURITY", [
            ("protect", "Protect PDF"),
            ("unlock", "Unlock PDF"),
        ])

        side_layout.addStretch()

        self.theme_btn = QPushButton("Switch to Light Theme")
        self.theme_btn.setObjectName("SecondaryBtn")
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.clicked.connect(self._toggle_theme)
        side_layout.addWidget(self.theme_btn)

        main_layout.addWidget(sidebar)

        # --- RIGHT WORKSPACE ---
        workspace = QWidget()
        ws_layout = QVBoxLayout(workspace)
        ws_layout.setContentsMargins(20, 20, 20, 20)
        ws_layout.setSpacing(14)

        # Top Bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(14, 10, 14, 10)

        self.mode_heading = QLabel("Universal File Conversion")
        self.mode_heading.setStyleSheet("font-weight: 600; font-size: 14px;")

        add_btn = QPushButton("+ Add Files")
        add_btn.setObjectName("SecondaryBtn")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.clicked.connect(self._browse_files)

        clear_btn = QPushButton("Clear Queue")
        clear_btn.setObjectName("SecondaryBtn")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_queue)

        top_layout.addWidget(self.mode_heading)
        top_layout.addStretch()
        top_layout.addWidget(add_btn)
        top_layout.addWidget(clear_btn)
        ws_layout.addWidget(top_bar)

        # Live File Queue Table
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["File Name", "Type", "Size", "Status"])
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        ws_layout.addWidget(self.table)

        # Drop Hint Label
        self.hint_label = QLabel(
            "Drag and drop files anywhere onto this window. Files process in RAM and are never stored by the app."
        )
        self.hint_label.setObjectName("BrandSub")
        ws_layout.addWidget(self.hint_label)

        # Bottom Action Bar
        action_bar = QFrame()
        action_bar.setObjectName("ActionBar")
        act_layout = QHBoxLayout(action_bar)
        act_layout.setContentsMargins(14, 10, 14, 10)

        self.option_stack = QStackedWidget()

        # Page 0: Universal Convert Target Format
        p_conv = QWidget()
        l_conv = QHBoxLayout(p_conv)
        l_conv.setContentsMargins(0, 0, 0, 0)
        l_conv.addWidget(QLabel("Target Format:"))
        self.target_combo = QComboBox()
        l_conv.addWidget(self.target_combo)
        l_conv.addStretch()
        self.option_stack.addWidget(p_conv)

        # Page 1: Merge PDF info
        p_merge = QWidget()
        l_merge = QHBoxLayout(p_merge)
        l_merge.setContentsMargins(0, 0, 0, 0)
        l_merge.addWidget(QLabel("Combines queued PDFs top-to-bottom into one file."))
        l_merge.addStretch()
        self.option_stack.addWidget(p_merge)

        # Page 2: Split PDF range
        p_split = QWidget()
        l_split = QHBoxLayout(p_split)
        l_split.setContentsMargins(0, 0, 0, 0)
        l_split.addWidget(QLabel("Page Range (e.g. 1-3 or blank for all pages):"))
        self.split_input = QLineEdit()
        self.split_input.setPlaceholderText("All pages")
        self.split_input.setFixedWidth(130)
        l_split.addWidget(self.split_input)
        l_split.addStretch()
        self.option_stack.addWidget(p_split)

        # Page 3: Compress PDF info
        p_comp = QWidget()
        l_comp = QHBoxLayout(p_comp)
        l_comp.setContentsMargins(0, 0, 0, 0)
        l_comp.addWidget(QLabel("Lossless stream deflation & object cleanup in memory."))
        l_comp.addStretch()
        self.option_stack.addWidget(p_comp)

        # Page 4: Rotate PDF angle
        p_rot = QWidget()
        l_rot = QHBoxLayout(p_rot)
        l_rot.setContentsMargins(0, 0, 0, 0)
        l_rot.addWidget(QLabel("Rotation Angle:"))
        self.rotate_combo = QComboBox()
        self.rotate_combo.addItem("90° Clockwise", 90)
        self.rotate_combo.addItem("180°", 180)
        self.rotate_combo.addItem("90° Counter-Clockwise", 270)
        self.rotate_combo.setMinimumWidth(175)
        l_rot.addWidget(self.rotate_combo)
        l_rot.addStretch()
        self.option_stack.addWidget(p_rot)

        # Page 5: Protect PDF password
        p_prot = QWidget()
        l_prot = QHBoxLayout(p_prot)
        l_prot.setContentsMargins(0, 0, 0, 0)
        l_prot.addWidget(QLabel("Set Encryption Password:"))
        self.protect_input = QLineEdit()
        self.protect_input.setEchoMode(QLineEdit.Password)
        self.protect_input.setPlaceholderText("Enter password...")
        self.protect_input.setFixedWidth(180)
        l_prot.addWidget(self.protect_input)
        l_prot.addStretch()
        self.option_stack.addWidget(p_prot)

        # Page 6: Unlock PDF password
        p_unl = QWidget()
        l_unl = QHBoxLayout(p_unl)
        l_unl.setContentsMargins(0, 0, 0, 0)
        l_unl.addWidget(QLabel("Current PDF Password:"))
        self.unlock_input = QLineEdit()
        self.unlock_input.setEchoMode(QLineEdit.Password)
        self.unlock_input.setPlaceholderText("Enter password...")
        self.unlock_input.setFixedWidth(180)
        l_unl.addWidget(self.unlock_input)
        l_unl.addStretch()
        self.option_stack.addWidget(p_unl)

        self.run_btn = QPushButton("Export Converted Files...")
        self.run_btn.setObjectName("PrimaryBtn")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.clicked.connect(self._execute_job)

        act_layout.addWidget(self.option_stack)
        act_layout.addWidget(self.run_btn)
        ws_layout.addWidget(action_bar)

        main_layout.addWidget(workspace)

    # --- THEME & NAVIGATION ---
    def _apply_theme(self):
        self.setStyleSheet(DARK_QSS if self.dark_mode else LIGHT_QSS)
        self.theme_btn.setText("Switch to Light Theme" if self.dark_mode else "Switch to Dark Theme")

    def _toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self._apply_theme()

    def _switch_mode(self, mode: str):
        self.current_mode = mode
        for key, btn in self.nav_buttons.items():
            btn.setProperty("active", "true" if key == mode else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        titles = {
            "convert": ("Universal File Conversion", 0, "Export Converted Files..."),
            "merge": ("Merge PDF Documents", 1, "Save Merged PDF As..."),
            "split": ("Split PDF Pages", 2, "Export Split Pages..."),
            "compress": ("Compress PDF Size", 3, "Export Compressed PDFs..."),
            "rotate": ("Rotate PDF Pages", 4, "Export Rotated PDFs..."),
            "protect": ("Protect PDF with Password", 5, "Export Protected PDFs..."),
            "unlock": ("Unlock Password-Protected PDF", 6, "Export Unlocked PDFs..."),
        }
        heading, stack_idx, btn_text = titles[mode]
        self.mode_heading.setText(heading)
        self.option_stack.setCurrentIndex(stack_idx)
        self.run_btn.setText(btn_text)
        self._refresh_target_dropdown()

    # --- DRAG & DROP / QUEUE MANAGEMENT ---
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if Path(u.toLocalFile()).is_file()]
        self._add_files(paths)

    def _browse_files(self):
        filter_str = "PDF Files (*.pdf)" if self.current_mode in PDF_ONLY_MODES else "All Files (*.*)"
        selected, _ = QFileDialog.getOpenFileNames(self, "Select Files", "", filter_str)
        if selected:
            self._add_files([Path(p) for p in selected])

    def _add_files(self, paths: list[Path]):
        for p in paths:
            if self.current_mode in PDF_ONLY_MODES and p.suffix.lower() != ".pdf":
                continue
            if p not in self.queued_files:
                self.queued_files.append(p)
                row = self.table.rowCount()
                self.table.insertRow(row)
                self.table.setItem(row, 0, QTableWidgetItem(p.name))
                self.table.setItem(row, 1, QTableWidgetItem(p.suffix.upper().lstrip(".")))
                self.table.setItem(row, 2, QTableWidgetItem(human_size(p.stat().st_size)))
                self.table.setItem(row, 3, QTableWidgetItem("Queued"))
        self._refresh_target_dropdown()

    def _clear_queue(self):
        self.queued_files.clear()
        self.table.setRowCount(0)
        self.target_combo.clear()

    def _refresh_target_dropdown(self):
        self.target_combo.clear()
        if not self.queued_files or self.current_mode != "convert":
            return
        first_ext = self.queued_files[0].suffix.lower()
        cat = detect_category(first_ext)
        if cat:
            choices = [ext for ext in FORMAT_MAP[cat] if ext != first_ext]
            self.target_combo.addItems(choices)

    # --- EXECUTION ---
    def _execute_job(self):
        if not self.queued_files:
            QMessageBox.information(self, "Queue Empty", "Drop or add at least one file first.")
            return

        options = {}
        if self.current_mode == "convert":
            target_ext = self.target_combo.currentText()
            if not target_ext:
                QMessageBox.warning(self, "Unsupported File", "No valid target formats detected for the queued file.")
                return
            out_dir = QFileDialog.getExistingDirectory(self, "Choose Destination Folder")
            if not out_dir:
                return
            options = {"target_ext": target_ext, "out_dir": out_dir}

        elif self.current_mode == "merge":
            save_path, _ = QFileDialog.getSaveFileName(self, "Save Merged PDF", "merged.pdf", "PDF Files (*.pdf)")
            if not save_path:
                return
            options = {"save_path": save_path}

        elif self.current_mode == "split":
            out_dir = QFileDialog.getExistingDirectory(self, "Choose Folder for Split Pages")
            if not out_dir:
                return
            options = {"out_dir": out_dir, "range": self.split_input.text()}

        elif self.current_mode == "compress":
            out_dir = QFileDialog.getExistingDirectory(self, "Choose Folder for Compressed PDFs")
            if not out_dir:
                return
            options = {"out_dir": out_dir}

        elif self.current_mode == "rotate":
            out_dir = QFileDialog.getExistingDirectory(self, "Choose Folder for Rotated PDFs")
            if not out_dir:
                return
            options = {"out_dir": out_dir, "angle": self.rotate_combo.currentData()}

        elif self.current_mode == "protect":
            pwd = self.protect_input.text()
            if not pwd:
                QMessageBox.warning(self, "Password Required", "Enter a password to encrypt the PDF.")
                return
            out_dir = QFileDialog.getExistingDirectory(self, "Choose Folder for Protected PDFs")
            if not out_dir:
                return
            options = {"out_dir": out_dir, "password": pwd}

        elif self.current_mode == "unlock":
            pwd = self.unlock_input.text()
            if not pwd:
                QMessageBox.warning(self, "Password Required", "Enter the current password to unlock the PDF.")
                return
            out_dir = QFileDialog.getExistingDirectory(self, "Choose Folder for Unlocked PDFs")
            if not out_dir:
                return
            options = {"out_dir": out_dir, "password": pwd}

        self.run_btn.setEnabled(False)
        self.worker = ConversionWorker(self.current_mode, list(self.queued_files), options)
        self.worker.row_status.connect(self._update_row_status)
        self.worker.finished_all.connect(self._on_finished)
        self.worker.start()

    def _update_row_status(self, row: int, status: str):
        if row < self.table.rowCount():
            self.table.setItem(row, 3, QTableWidgetItem(status))

    def _on_finished(self, success: bool, message: str):
        self.run_btn.setEnabled(True)
        # Clear password inputs immediately after job finishes
        self.protect_input.clear()
        self.unlock_input.clear()
        if success:
            QMessageBox.information(self, "Complete", message)
        else:
            QMessageBox.critical(self, "Error", message)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = WorkbenchWindow()
    window.show()
    sys.exit(app.exec())