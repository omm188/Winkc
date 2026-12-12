import os
import shutil
import subprocess
from pathlib import Path
import gradio as gr
from PIL import Image
import pandas as pd
import pypandoc
import fitz  # PyMuPDF

OUTPUT_DIR = Path(r"D:\universal-converter\output")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

FORMAT_MAP = {
    "image": [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".tiff"],
    "data": [".csv", ".xlsx", ".json", ".html", ".md"],
    "document": [".docx", ".md", ".html", ".txt", ".epub", ".rst"],
    "pdf": [".txt", ".md", ".html", ".png"],
    "media": [".mp4", ".mkv", ".avi", ".mp3", ".wav", ".flac", ".gif"],
}

def get_category(ext: str):
    ext = ext.lower()
    if ext == ".pdf":
        return "pdf"
    for category, exts in FORMAT_MAP.items():
        if ext in exts:
            return category
    return None

def update_targets(file_obj):
    if file_obj is None:
        return gr.update(choices=[], value=None), "Upload a file to see valid formats."
    ext = Path(file_obj.name).suffix.lower()
    category = get_category(ext)
    if not category:
        return gr.update(choices=[], value=None), f"Unsupported source extension: {ext}"
    targets = [t for t in FORMAT_MAP[category] if t != ext]
    return gr.update(choices=targets, value=targets[0] if targets else None), f"Detected **{category.upper()}** file (`{ext}`)"

def convert_file(file_obj, target_ext):
    if file_obj is None or not target_ext:
        return None, "Please upload a file and select a target extension."

    src_path = Path(file_obj.name)
    src_ext = src_path.suffix.lower()
    out_path = OUTPUT_DIR / f"{src_path.stem}_converted{target_ext}"
    category = get_category(src_ext)

    try:
        # 1. Images
        if category == "image":
            with Image.open(src_path) as img:
                if target_ext in [".jpg", ".jpeg"] and img.mode in ("RGBA", "P"):
                    img = img.convert("RGB")
                img.save(out_path)

        # 2. Tabular Data
        elif category == "data":
            if src_ext == ".csv":
                df = pd.read_csv(src_path)
            elif src_ext == ".xlsx":
                df = pd.read_excel(src_path)
            elif src_ext == ".json":
                df = pd.read_json(src_path)
            else:
                raise ValueError(f"Reading {src_ext} as tabular data is not configured yet.")

            if target_ext == ".csv":
                df.to_csv(out_path, index=False)
            elif target_ext == ".xlsx":
                df.to_excel(out_path, index=False)
            elif target_ext == ".json":
                df.to_json(out_path, orient="records", indent=2)
            elif target_ext == ".html":
                df.to_html(out_path, index=False)
            elif target_ext == ".md":
                out_path.write_text(df.to_markdown(index=False), encoding="utf-8")

        # 3. Documents via Pandoc
        elif category == "document":
            pypandoc.convert_file(str(src_path), target_ext.lstrip("."), outputfile=str(out_path))

        # 4. PDF Extraction / Rendering
        elif category == "pdf":
            doc = fitz.open(src_path)
            if target_ext == ".png":
                page = doc[0]
                pix = page.get_pixmap(dpi=200)
                pix.save(out_path)
            else:
                text = "\n\n".join(page.get_text("text") for page in doc)
                out_path.write_text(text, encoding="utf-8")
            doc.close()

        # 5. Audio / Video via FFmpeg
        elif category == "media":
            if not shutil.which("ffmpeg"):
                return None, "FFmpeg was not found in your system PATH."
            subprocess.run(["ffmpeg", "-y", "-i", str(src_path), str(out_path)], check=True)

        return str(out_path), f"Converted successfully -> `{out_path}`"

    except Exception as e:
        return None, f"Conversion failed: {e}"

with gr.Blocks(title="Local Universal File Converter") as demo:
    gr.Markdown("## Local Universal File Converter\n100% offline processing on your machine.")
    with gr.Row():
        file_input = gr.File(label="Drop File Here")
        with gr.Column():
            status_md = gr.Markdown("Waiting for file...")
            target_dropdown = gr.Dropdown(label="Convert To", choices=[])
            convert_btn = gr.Button("Convert File", variant="primary")
    file_output = gr.File(label="Download Converted File")

    file_input.change(fn=update_targets, inputs=file_input, outputs=[target_dropdown, status_md])
    convert_btn.click(fn=convert_file, inputs=[file_input, target_dropdown], outputs=[file_output, status_md])

if __name__ == "__main__":
    demo.launch(inbrowser=True)