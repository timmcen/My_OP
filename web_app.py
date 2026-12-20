# -*- coding: utf-8 -*-
"""
web_app.py - Веб-версия студии Ousterhout Book Studio.
Работает через стандартную библиотеку Python (http.server),
не требуя сторонних веб-фреймворков.
Идеально подходит для работы как локально, так и внутри Docker на любой ОС!
"""

import os
import sys
import re
import json
import mimetypes
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
import socketserver
import threading
import pymupdf

from pdf_engine import compile_markdown_to_pdf, render_pdf_page_image
from editor_engine import BookEditorEngine
from local_llm import LocalLLMClient

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
active_md_file = "translated_programming_book.md"
active_pdf_file = "2018-John Ousterhout-A Philosophy of Software Design (Russian).pdf"
file_lock = threading.Lock()

PORT = int(os.environ.get("PORT", 8080))
HOST = os.environ.get("HOST", "0.0.0.0")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")

engine = BookEditorEngine(os.path.join(BASE_DIR, active_md_file))
llm_client = LocalLLMClient(base_url=OLLAMA_URL)

def get_file_path(filename, default="translated_programming_book.md"):
    if not filename:
        filename = default
    filename = os.path.basename(filename)
    return os.path.join(BASE_DIR, filename)

def get_pdf_path(filename, default="2018-John Ousterhout-A Philosophy of Software Design (Russian).pdf"):
    if not filename:
        filename = default
    filename = os.path.basename(filename)
    return os.path.join(BASE_DIR, filename)

def list_editable_files():
    valid_exts = ('.md', '.markdown', '.txt')
    files = []
    for f in sorted(os.listdir(BASE_DIR)):
        if f.startswith('.'):
            continue
        full_path = os.path.join(BASE_DIR, f)
        if os.path.isfile(full_path) and f.lower().endswith(valid_exts):
            files.append({
                "name": f,
                "size": os.path.getsize(full_path),
                "is_active": (f == active_md_file)
            })
    return files

def list_pdf_files():
    files = []
    for f in sorted(os.listdir(BASE_DIR)):
        if f.startswith('.'):
            continue
        full_path = os.path.join(BASE_DIR, f)
        if os.path.isfile(full_path) and f.lower().endswith('.pdf'):
            files.append({
                "name": f,
                "size": os.path.getsize(full_path),
                "is_active": (f == active_pdf_file)
            })
    return files

def set_active_md(filename):
    global active_md_file, active_pdf_file
    with file_lock:
        filename = os.path.basename(filename)
        path = os.path.join(BASE_DIR, filename)
        if not os.path.exists(path):
            return False, f"Файл {filename} не найден"
        active_md_file = filename
        engine.set_file(path)
        base, _ = os.path.splitext(filename)
        if filename == "translated_programming_book.md":
            cand = "2018-John Ousterhout-A Philosophy of Software Design (Russian).pdf"
        else:
            cand = f"{base}.pdf"
        if os.path.exists(os.path.join(BASE_DIR, cand)):
            active_pdf_file = cand
        return True, active_md_file

def set_active_pdf(filename):
    global active_pdf_file
    with file_lock:
        filename = os.path.basename(filename)
        path = os.path.join(BASE_DIR, filename)
        if not os.path.exists(path):
            return False, f"PDF {filename} не найден"
        active_pdf_file = filename
        return True, active_pdf_file

def get_pdf_info(pdf_name=None):
    global active_pdf_file
    if not pdf_name:
        pdf_name = active_pdf_file
    pdf_name = os.path.basename(pdf_name)
    pdf_path = os.path.join(BASE_DIR, pdf_name)
    if not os.path.exists(pdf_path):
        return {"exists": False, "pages": 0, "filename": pdf_name}
    try:
        doc = pymupdf.open(pdf_path)
        pages = len(doc)
        doc.close()
        return {"exists": True, "pages": pages, "filename": pdf_name}
    except Exception as e:
        return {"exists": True, "pages": 0, "filename": pdf_name, "error": str(e)}

def compile_book_pdf(target_md=None, target_pdf=None):
    global active_md_file, active_pdf_file
    if not target_md:
        target_md = active_md_file
    target_md = os.path.basename(target_md)
    md_path = os.path.join(BASE_DIR, target_md)
    if not os.path.exists(md_path):
        return False, f"Файл {target_md} не существует", 0, ""

    if not target_pdf:
        base_name, _ = os.path.splitext(target_md)
        if target_md == "translated_programming_book.md":
            target_pdf = "2018-John Ousterhout-A Philosophy of Software Design (Russian).pdf"
        else:
            target_pdf = f"{base_name}.pdf"
    target_pdf = os.path.basename(target_pdf)
    pdf_path = os.path.join(BASE_DIR, target_pdf)

    success, msg, pages = compile_markdown_to_pdf(md_path, pdf_path)
    if success:
        with file_lock:
            active_pdf_file = target_pdf
    return success, msg, pages, target_pdf

def render_page(page_num, zoom=1.3, pdf_name=None):
    global active_pdf_file
    if not pdf_name:
        pdf_name = active_pdf_file
    pdf_name = os.path.basename(pdf_name)
    pdf_path = os.path.join(BASE_DIR, pdf_name)
    if not os.path.exists(pdf_path):
        return None
    dpi = int(96 * zoom)
    png_bytes, _, _ = render_pdf_page_image(pdf_path, page_num, dpi=dpi)
    return png_bytes

def extract_images_from_pdf(pdf_filename=None, output_dir=None):
    global active_pdf_file
    if not pdf_filename:
        pdf_filename = active_pdf_file
    pdf_path = get_pdf_path(pdf_filename)
    if not os.path.exists(pdf_path):
        return []

    if not output_dir:
        output_dir = os.path.join(BASE_DIR, "images")
    os.makedirs(output_dir, exist_ok=True)

    extracted = []
    try:
        doc = pymupdf.open(pdf_path)
        for page_idx in range(len(doc)):
            page = doc[page_idx]
            img_list = page.get_images(full=True)
            for img_idx, img_info in enumerate(img_list):
                xref = img_info[0]
                try:
                    base_image = doc.extract_image(xref)
                    image_bytes = base_image["image"]
                    image_ext = base_image.get("ext", "jpeg")
                    w = base_image.get("width", 0)
                    h = base_image.get("height", 0)
                    img_name = f"page_{page_idx+1}_img_{img_idx+1}_xref{xref}.{image_ext}"
                    out_path = os.path.join(output_dir, img_name)
                    if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
                        with open(out_path, "wb") as f:
                            f.write(image_bytes)

                    label = f"Стр. {page_idx+1} (Рис. {img_idx+1})"
                    if page_idx == 0:
                        label = "Обложка книги (Стр. 1)"
                    elif page_idx == 19 or "page_19_img" in img_name:
                        label = "Формула сложности (Стр. 20)"

                    extracted.append({
                        "name": img_name,
                        "page": page_idx + 1,
                        "index": img_idx + 1,
                        "xref": xref,
                        "rel_path": f"images/{img_name}",
                        "url": f"/images/{img_name}",
                        "width": w,
                        "height": h,
                        "size": len(image_bytes),
                        "label": label
                    })
                except Exception:
                    continue
        doc.close()
    except Exception as e:
        print(f"Ошибка извлечения картинок из PDF: {e}")
    return extracted

def list_project_images():
    img_dir = os.path.join(BASE_DIR, "images")
    os.makedirs(img_dir, exist_ok=True)
    images = []
    valid_exts = ('.jpeg', '.jpg', '.png', '.webp', '.gif', '.svg')
    existing = [f for f in sorted(os.listdir(img_dir)) if f.lower().endswith(valid_exts)]

    if not existing and os.path.exists(get_pdf_path(active_pdf_file)):
        return extract_images_from_pdf()

    for f in existing:
        full_p = os.path.join(img_dir, f)
        p_match = re.search(r'page_(\d+)_', f)
        page_num = int(p_match.group(1)) if p_match else 1
        label = f"Стр. {page_num}"
        if "page_1_" in f:
            label = "Обложка книги (Стр. 1)"
        elif "page_19_" in f:
            label = "Формула сложности (Стр. 20)"
        images.append({
            "name": f,
            "page": page_num,
            "rel_path": f"images/{f}",
            "url": f"/images/{f}",
            "size": os.path.getsize(full_p),
            "label": label
        })
    return images

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="color-scheme" content="light dark">
    <title>Ousterhout Book Studio | Docker & Web</title>
    <style>
        :root {
            /* Базовые цвета светлой темы по умолчанию (стиль Microsoft Word) */
            --bg-body: #f1f5f9;
            --bg-workspace: #e2e8f0;       /* цвет стола вокруг листа страницы */
            --bg-header: #ffffff;
            --bg-panel: #ffffff;
            --bg-ribbon: #f8fafc;
            --bg-card: #f1f5f9;
            --bg-input: #ffffff;
            --bg-dark: #f8fafc;
            --text-main: #0f172a;
            --text-muted: #64748b;
            --border: #cbd5e1;
            --border-light: #e2e8f0;
            --accent: #2563eb;
            --accent-hover: #1d4ed8;
            --accent-green: #16a34a;
            --accent-red: #dc2626;

            --sheet-bg: #ffffff;
            --sheet-text: #0f172a;
            --sheet-shadow: 0 4px 24px rgba(0, 0, 0, 0.12), 0 1px 4px rgba(0, 0, 0, 0.08);
            --sheet-border: 1px solid #cbd5e1;
        }

        body.dark-theme {
            --bg-body: #0f111a;
            --bg-workspace: #111220;
            --bg-header: #1a1c2b;
            --bg-panel: #1a1c2b;
            --bg-ribbon: #141624;
            --bg-card: #222638;
            --bg-input: #121320;
            --bg-dark: #121320;
            --text-main: #f8fafc;
            --text-muted: #94a3b8;
            --border: #2e334d;
            --border-light: #242738;
            --accent: #38bdf8;
            --accent-hover: #0ea5e9;
            --accent-green: #2ecc71;
            --accent-red: #e74c3c;

            --sheet-bg: #1e2235;
            --sheet-text: #f8fafc;
            --sheet-shadow: 0 8px 32px rgba(0, 0, 0, 0.5);
            --sheet-border: 1px solid #2e334d;
        }

        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background: var(--bg-body);
            color: var(--text-main);
            height: 100vh;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            transition: background 0.2s, color 0.2s;
        }
        header {
            background: var(--bg-header);
            padding: 8px 18px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border);
        }
        .header-title {
            font-size: 16px;
            font-weight: 600;
            display: flex;
            align-items: center;
            gap: 10px;
        }
        .badge {
            background: rgba(37, 99, 235, 0.12);
            color: var(--accent);
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 12px;
            font-weight: bold;
        }
        .header-actions {
            display: flex;
            gap: 8px;
            align-items: center;
        }
        .btn {
            background: var(--accent);
            color: white;
            border: none;
            padding: 6px 14px;
            border-radius: 6px;
            font-size: 12.5px;
            font-weight: 500;
            cursor: pointer;
            transition: all 0.2s;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            text-decoration: none;
        }
        .btn:hover { background: var(--accent-hover); }
        .btn-success { background: var(--accent-green); }
        .btn-success:hover { background: #15803d; }
        .btn-outline {
            background: transparent;
            border: 1px solid var(--border);
            color: var(--text-main);
        }
        .btn-outline:hover { background: var(--bg-card); }
        
        main {
            flex: 1;
            display: grid;
            grid-template-columns: 1fr 1.2fr 380px;
            overflow: hidden;
        }
        .panel {
            display: flex;
            flex-direction: column;
            border-right: 1px solid var(--border);
            height: 100%;
            overflow: hidden;
            background: var(--bg-panel);
        }
        .panel:last-child { border-right: none; }
        .panel-header {
            background: var(--bg-panel);
            padding: 8px 14px;
            font-size: 13px;
            font-weight: 600;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid var(--border);
        }
        
        /* PDF Viewer */
        .pdf-controls {
            display: flex;
            gap: 8px;
            align-items: center;
            background: var(--bg-ribbon);
            padding: 6px 12px;
            border-bottom: 1px solid var(--border);
            font-size: 13px;
        }
        .pdf-view-container {
            flex: 1;
            overflow: auto;
            display: flex;
            justify-content: center;
            align-items: flex-start;
            padding: 15px;
            background: var(--bg-workspace);
        }
        .pdf-page-img {
            max-width: 100%;
            box-shadow: 0 4px 20px rgba(0,0,0,0.15);
            border-radius: 4px;
            background: white;
        }
        

        /* Панель инструментов Word (Ribbon) */
        .word-ribbon-bar {
            background: var(--bg-ribbon);
            padding: 5px 12px;
            border-bottom: 1px solid var(--border);
            display: flex;
            align-items: center;
            gap: 4px;
            flex-wrap: wrap;
            font-size: 12px;
            user-select: none;
        }
        .word-tool-select {
            background: var(--bg-input);
            color: var(--text-main);
            border: 1px solid var(--border);
            border-radius: 4px;
            padding: 4px 8px;
            font-size: 11.5px;
            cursor: pointer;
            outline: none;
        }
        .word-tool-sep {
            width: 1px;
            height: 18px;
            background: var(--border);
            margin: 0 4px;
        }
        .word-tool-btn {
            background: var(--bg-input);
            border: 1px solid var(--border);
            color: var(--text-main);
            border-radius: 4px;
            padding: 4px 8px;
            font-size: 12px;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            line-height: 1.2;
            transition: all 0.15s ease;
        }
        .word-tool-btn:hover {
            background: var(--bg-card);
            border-color: var(--accent);
        }
        .word-tool-btn:active {
            background: var(--accent);
            color: #ffffff;
        }
        .word-tool-btn-accent {
            background: rgba(37, 99, 235, 0.1);
            color: var(--accent);
            border-color: var(--accent);
            font-weight: 500;
        }
        .word-tool-btn-accent:hover {
            background: var(--accent);
            color: #ffffff;
        }

        /* Холст документа Word вокруг листа */
        .editor-container {
            flex: 1;
            display: flex;
            flex-direction: column;
            overflow-y: auto;
            position: relative;
            background: var(--bg-workspace) !important;
            padding: 24px 20px 80px 20px;
            transition: background 0.2s;
        }

        /* Белый лист страницы Word */
        .word-document-page {
            width: 100%;
            max-width: 840px;
            min-height: 1120px;
            margin: 0 auto 50px auto;
            background-color: var(--sheet-bg) !important;
            color: var(--sheet-text) !important;
            padding: 56px 64px;
            box-shadow: var(--sheet-shadow);
            border: var(--sheet-border);
            border-radius: 4px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            font-size: 15px;
            line-height: 1.7;
            outline: none;
            box-sizing: border-box;
            word-break: break-word;
            color-scheme: light;
            forced-color-adjust: none;
            transition: background-color 0.2s, color 0.2s;
        }
        body.dark-theme .word-document-page {
            color-scheme: dark;
        }
        .word-document-page:focus {
            box-shadow: 0 10px 36px rgba(0, 0, 0, 0.25), 0 0 0 2px var(--accent);
        }

        /* Типографика листа Word */
        .word-document-page h1 {
            color: var(--text-main);
            font-size: 26px;
            font-weight: 700;
            margin: 28px 0 14px 0;
            border-bottom: 2px solid var(--border-light);
            padding-bottom: 8px;
            line-height: 1.3;
        }
        .word-document-page h2 {
            color: #1e40af;
            font-size: 20px;
            font-weight: 700;
            margin: 24px 0 12px 0;
            border-bottom: 1px solid var(--border-light);
            padding-bottom: 6px;
            line-height: 1.35;
        }
        body.dark-theme .word-document-page h2 {
            color: #60a5fa;
        }
        .word-document-page h3 {
            color: #1e40af;
            font-size: 16.5px;
            font-weight: 600;
            margin: 20px 0 10px 0;
            line-height: 1.4;
        }
        body.dark-theme .word-document-page h3 {
            color: #38bdf8;
        }
        .word-document-page h4 {
            color: var(--text-main);
            font-size: 15px;
            font-weight: 600;
            margin: 16px 0 8px 0;
        }
        .word-document-page p {
            margin: 10px 0;
            color: var(--sheet-text);
        }
        .word-document-page hr {
            border: none;
            border-top: 1px solid var(--border);
            margin: 24px 0;
        }
        .word-document-page ul, .word-document-page ol {
            padding-left: 28px;
            margin: 10px 0;
            color: var(--sheet-text);
        }
        .word-document-page li {
            margin: 5px 0;
        }
        .word-document-page blockquote {
            border-left: 4px solid var(--accent);
            padding: 8px 18px;
            background: rgba(37, 99, 235, 0.06);
            color: var(--sheet-text);
            border-radius: 0 6px 6px 0;
            margin: 14px 0;
            font-style: italic;
        }
        .word-document-page pre {
            background: #0f172a;
            color: #f8fafc;
            border-radius: 6px;
            padding: 14px;
            overflow-x: auto;
            margin: 14px 0;
            font-family: "Consolas", monospace;
            font-size: 13px;
        }
        .word-code {
            background: rgba(37, 99, 235, 0.08);
            color: #b91c1c;
            padding: 2px 6px;
            border-radius: 4px;
            font-family: "Consolas", monospace;
            font-size: 13.5px;
            border: 1px solid var(--border-light);
        }

        /* Разрыв страницы */
        .word-pagebreak {
            display: flex;
            align-items: center;
            justify-content: center;
            margin: 26px 0;
            border-top: 2px dashed #94a3b8;
            position: relative;
            user-select: none;
        }
        .word-pagebreak span {
            background: var(--bg-card);
            color: var(--text-muted);
            border: 1px solid var(--border);
            padding: 2px 12px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 600;
            position: relative;
            top: -10px;
        }

        /* Тревожные сигналы */
        .word-red-flag {
            background: rgba(239, 68, 68, 0.08);
            border: 1px solid rgba(239, 68, 68, 0.25);
            border-left: 4px solid #ef4444;
            color: #b91c1c;
            padding: 12px 16px;
            border-radius: 0 6px 6px 0;
            margin: 14px 0;
        }
        body.dark-theme .word-red-flag {
            color: #fca5a5;
        }

        /* Карточка с картинкой (Word Style) */
        .word-img-box {
            position: relative;
            display: block;
            margin: 18px 0 4px 0;
            user-select: none;
            box-sizing: border-box;
            cursor: pointer;
            width: fit-content;
            max-width: 100%;
        }
        .word-img-box.align-left {
            margin-left: 0;
            margin-right: auto;
            text-align: left;
        }
        .word-img-box.align-center {
            margin-left: auto;
            margin-right: auto;
            text-align: center;
        }
        .word-img-box.align-right {
            margin-left: auto;
            margin-right: 0;
            text-align: right;
        }

        /* Рамка выделения картинки (как в Word) */
        .word-img-frame {
            position: relative;
            display: inline-block;
            border: 2px solid transparent;
            border-radius: 4px;
            transition: border-color 0.15s ease;
            max-width: 100%;
            line-height: 0;
        }
        .word-img-box:hover .word-img-frame {
            border-color: #93c5fd;
        }
        .word-img-box.selected .word-img-frame {
            border-color: #2563eb;
            box-shadow: 0 0 0 1px #2563eb;
        }
        .word-img-frame img {
            display: block;
            width: 100%;
            height: auto;
            border-radius: 2px;
            pointer-events: none;
        }

        /* 8 ручек изменения размера Word */
        .word-resize-handle {
            position: absolute;
            width: 10px;
            height: 10px;
            background: #ffffff;
            border: 2px solid #2563eb;
            border-radius: 2px;
            display: none;
            z-index: 10;
            box-sizing: border-box;
        }
        .word-img-box.selected .word-resize-handle {
            display: block;
        }
        .handle-nw { top: -5px; left: -5px; cursor: nwse-resize; }
        .handle-n  { top: -5px; left: calc(50% - 5px); cursor: ns-resize; }
        .handle-ne { top: -5px; right: -5px; cursor: nesw-resize; }
        .handle-e  { top: calc(50% - 5px); right: -5px; cursor: ew-resize; }
        .handle-se { bottom: -5px; right: -5px; cursor: nwse-resize; }
        .handle-s  { bottom: -5px; left: calc(50% - 5px); cursor: ns-resize; }
        .handle-sw { bottom: -5px; left: -5px; cursor: nesw-resize; }
        .handle-w  { top: calc(50% - 5px); left: -5px; cursor: ew-resize; }

        /* Всплывающее меню настроек картинки Word */
        .word-img-menu {
            position: absolute;
            top: -44px;
            left: 50%;
            transform: translateX(-50%);
            display: none;
            background: #1e293b;
            color: #ffffff;
            border: 1px solid #334155;
            border-radius: 6px;
            padding: 4px 8px;
            gap: 4px;
            align-items: center;
            box-shadow: 0 6px 18px rgba(0,0,0,0.35);
            z-index: 25;
            white-space: nowrap;
            font-size: 11.5px;
        }
        .word-img-box.selected .word-img-menu {
            display: flex;
        }
        .word-img-menu-btn {
            background: #334155;
            color: #f8fafc;
            border: 1px solid #475569;
            border-radius: 4px;
            padding: 3px 7px;
            font-size: 11px;
            cursor: pointer;
            transition: all 0.15s ease;
        }
        .word-img-menu-btn:hover {
            background: #2563eb;
            border-color: #3b82f6;
        }
        .word-img-menu-btn.active {
            background: #2563eb;
            border-color: #60a5fa;
            font-weight: bold;
        }

        /* Редактируемая подпись к картинке как отдельный параграф */
        .word-img-caption {
            font-size: 13.5px;
            line-height: 1.5;
            color: var(--text-muted);
            font-style: italic;
            margin: 6px 0 8px 0;
            outline: none;
            cursor: text;
            user-select: text !important;
            padding: 3px 6px;
            border-radius: 4px;
            transition: background 0.15s;
        }
        .word-img-caption:hover, .word-img-caption:focus {
            background: rgba(37, 99, 235, 0.08);
            color: var(--text-main);
        }
        .word-img-caption.align-left { text-align: left; }
        .word-img-caption.align-center { text-align: center; }
        .word-img-caption.align-right { text-align: right; }

        /* Пустой абзац после картинки для легкого клика и ввода текста */
        .word-spacer-p {
            min-height: 22px;
            margin: 4px 0 12px 0;
            outline: none;
            cursor: text;
        }

        /* Разрыв страницы */
        .pagebreak-divider {
            display: flex;
            align-items: center;
            justify-content: center;
            margin: 30px 0;
            position: relative;
        }
        .pagebreak-divider::before {
            content: "";
            position: absolute;
            left: 0;
            right: 0;
            height: 1px;
            background: repeating-linear-gradient(90deg, var(--border), var(--border) 6px, transparent 6px, transparent 12px);
        }
        .pagebreak-divider span {
            position: relative;
            background: #151522;
            padding: 4px 12px;
            font-size: 11px;
            color: #94a3b8;
            border: 1px solid var(--border);
            border-radius: 12px;
            letter-spacing: 0.5px;
        }

        /* Тревожный сигнал 🚩 */
        .red-flag-card {
            border-left: 4px solid #ef4444;
            background: rgba(239, 68, 68, 0.08);
            border-radius: 0 8px 8px 0;
            padding: 12px 16px;
            margin: 16px 0;
        }
        .red-flag-title {
            color: #f87171;
            font-weight: 600;
            display: flex;
            align-items: center;
            gap: 6px;
            margin-bottom: 6px;
        }

        /* Modal Gallery */
        .modal-overlay {
            position: fixed;
            top: 0; left: 0; right: 0; bottom: 0;
            background: rgba(0, 0, 0, 0.75);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 2000;
            backdrop-filter: blur(4px);
        }
        .modal-content {
            background: var(--bg-panel);
            border: 1px solid var(--border);
            border-radius: 10px;
            box-shadow: 0 15px 40px rgba(0, 0, 0, 0.6);
            width: 90%;
            max-width: 760px;
            max-height: 85vh;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            animation: modalFadeIn 0.2s ease;
        }
        @keyframes modalFadeIn {
            from { opacity: 0; transform: scale(0.97); }
            to { opacity: 1; transform: scale(1); }
        }
        .gallery-item-card {
            background: var(--bg-dark);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 10px;
            display: flex;
            flex-direction: column;
            align-items: center;
            cursor: pointer;
            transition: all 0.2s;
            text-align: center;
            position: relative;
        }
        .gallery-item-card:hover {
            border-color: var(--accent);
            transform: translateY(-2px);
            box-shadow: 0 6px 16px rgba(0, 173, 181, 0.3);
        }
        .gallery-item-card img {
            max-width: 100%;
            height: 120px;
            object-fit: contain;
            background: #ffffff;
            border-radius: 4px;
            padding: 4px;
        }
        .gallery-item-title {
            margin-top: 8px;
            font-size: 11.5px;
            font-weight: 600;
            color: var(--text-main);
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            width: 100%;
        }
        .gallery-item-sub {
            font-size: 10.5px;
            color: var(--text-muted);
            margin-top: 3px;
        }
        .gallery-item-btn {
            margin-top: 8px;
            background: rgba(0, 173, 181, 0.15);
            color: var(--accent);
            border: 1px solid var(--accent);
            border-radius: 4px;
            padding: 4px 8px;
            font-size: 11px;
            font-weight: 500;
            width: 100%;
            cursor: pointer;
            transition: all 0.2s;
        }
        .gallery-item-card:hover .gallery-item-btn {
            background: var(--accent);
            color: white;
        }
        
        /* AI Chat */
        .chat-container {
            flex: 1;
            display: flex;
            flex-direction: column;
            overflow: hidden;
            background: var(--bg-panel);
        }
        .chat-messages {
            flex: 1;
            overflow-y: auto;
            padding: 15px;
            display: flex;
            flex-direction: column;
            gap: 12px;
        }
        .chat-msg {
            max-width: 90%;
            padding: 10px 14px;
            border-radius: 8px;
            font-size: 13px;
            line-height: 1.5;
            word-break: break-word;
        }
        .chat-msg.user {
            align-self: flex-end;
            background: var(--accent);
            color: white;
            border-bottom-right-radius: 2px;
        }
        .chat-msg.ai {
            align-self: flex-start;
            background: var(--bg-card);
            color: var(--text-main);
            border-bottom-left-radius: 2px;
            border: 1px solid var(--border);
        }
        .chat-msg code {
            background: rgba(0,0,0,0.3);
            padding: 2px 4px;
            border-radius: 3px;
            font-family: monospace;
        }
        .chat-msg pre {
            background: #161622;
            padding: 8px;
            border-radius: 6px;
            overflow-x: auto;
            margin: 6px 0;
            font-family: monospace;
            font-size: 12px;
        }
        .patch-box {
            background: #1e293b;
            border: 1px solid #3b82f6;
            border-radius: 8px;
            padding: 12px;
            margin-top: 10px;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.2);
        }
        .patch-header {
            display: flex;
            align-items: center;
            gap: 8px;
            color: #f1c40f;
            font-size: 13px;
            font-weight: 600;
            margin-bottom: 8px;
        }
        .patch-label {
            font-size: 11px;
            color: var(--text-muted);
            margin: 6px 0 2px 0;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }
        .patch-diff-del {
            color: #f87171;
            background: rgba(239, 68, 68, 0.12);
            border-left: 3px solid #ef4444;
            padding: 6px 8px;
            border-radius: 4px;
            font-family: monospace;
            font-size: 12px;
            white-space: pre-wrap;
            max-height: 140px;
            overflow-y: auto;
            margin: 2px 0;
        }
        .patch-diff-add {
            color: #4ade80;
            background: rgba(34, 197, 94, 0.12);
            border-left: 3px solid #22c55e;
            padding: 6px 8px;
            border-radius: 4px;
            font-family: monospace;
            font-size: 12px;
            white-space: pre-wrap;
            max-height: 140px;
            overflow-y: auto;
            margin: 2px 0;
        }
        .patch-confirm-bar {
            margin-top: 10px;
            padding-top: 10px;
            border-top: 1px solid rgba(255, 255, 255, 0.1);
            display: flex;
            flex-direction: column;
            gap: 8px;
        }
        .patch-confirm-prompt {
            font-size: 12px;
            font-weight: 600;
            color: #f3f4f6;
        }
        .patch-buttons-row {
            display: flex;
            gap: 8px;
            flex-wrap: wrap;
        }
        .btn-confirm-patch {
            background: #16a34a;
            color: white;
            border: none;
            padding: 7px 14px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 12px;
            font-weight: 600;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            transition: background 0.2s;
        }
        .btn-confirm-patch:hover {
            background: #15803d;
        }
        .btn-reject-patch {
            background: #475569;
            color: white;
            border: none;
            padding: 7px 12px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 12px;
            font-weight: 500;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            transition: background 0.2s;
        }
        .btn-reject-patch:hover {
            background: #334155;
        }
        .patch-status-badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 6px 12px;
            border-radius: 6px;
            font-size: 12px;
            font-weight: 600;
            margin-top: 6px;
        }
        .patch-status-applied {
            background: rgba(34, 197, 94, 0.2);
            color: #4ade80;
            border: 1px solid #22c55e;
        }
        .patch-status-rejected {
            background: rgba(239, 68, 68, 0.2);
            color: #f87171;
            border: 1px solid #ef4444;
        }
        .chat-input-area {
            padding: 12px;
            background: var(--bg-card);
            border-top: 1px solid var(--border);
            display: flex;
            flex-direction: column;
            gap: 8px;
        }
        .chat-input-row {
            display: flex;
            gap: 8px;
        }
        .chat-input {
            flex: 1;
            background: var(--bg-dark);
            border: 1px solid var(--border);
            color: var(--text-main);
            padding: 10px;
            border-radius: 6px;
            outline: none;
            font-size: 13px;
            resize: none;
            height: 50px;
        }
        .chat-input:focus { border-color: var(--accent); }
        select.model-select {
            background: var(--bg-dark);
            border: 1px solid var(--border);
            color: var(--text-main);
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 12px;
            outline: none;
        }
        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            display: inline-block;
            background: var(--accent-green);
        }
        .status-dot.offline { background: var(--accent-red); }
        
        #toast {
            position: fixed;
            bottom: 20px;
            right: 20px;
            background: #2ecc71;
            color: white;
            padding: 12px 20px;
            border-radius: 6px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.3);
            font-size: 14px;
            opacity: 0;
            transition: opacity 0.3s;
            pointer-events: none;
            z-index: 1000;
        }
    </style>
</head>
<body>
    <header>
        <div class="header-title">
            <span>📖 Ousterhout Book Studio</span>
            <span class="badge">Docker Edition</span>
            <span id="activeFileBadge" style="background: rgba(0, 173, 181, 0.2); border: 1px solid var(--accent); color: var(--accent); padding: 2px 8px; border-radius: 4px; font-size: 12px; font-weight: 500;" title="Текущий активный файл">translated_programming_book.md</span>
            <span id="aiStatusPill" style="font-size: 12px; color: var(--text-muted); display: flex; align-items: center; gap: 6px;">
                <span id="aiDot" class="status-dot"></span>
                <span id="aiStatusText">Подключение к LLM...</span>
            </span>
        </div>
        <div class="header-actions">
            <button id="themeToggleBtn" class="btn btn-outline" style="padding: 5px 12px; font-size: 12px;" onclick="toggleTheme()" title="Переключить тему оформления (Светлая / Тёмная)">☀️ Светлая</button>
            <button class="btn btn-outline" onclick="saveMarkdown()">💾 Сохранить</button>
            <button class="btn btn-success" id="compileBtn" onclick="compilePdf()" title="Скомпилировать активный Markdown файл в PDF">⚡ Собрать в PDF</button>
            <a id="downloadPdfBtn" href="/api/pdf" target="_blank" download="book.pdf" class="btn">📥 Скачать PDF</a>
        </div>
    </header>
    
    <main>
        <!-- Левая панель: Просмотрщик PDF -->
        <div class="panel">
            <div class="panel-header" style="flex-wrap: wrap; gap: 8px;">
                <div style="display: flex; align-items: center; gap: 6px; flex: 1; min-width: 0;">
                    <span style="white-space: nowrap; font-size: 13px;">📄 PDF:</span>
                    <select id="pdfSelect" class="model-select" style="max-width: 220px; font-size: 11px;" onchange="onSwitchPdf(this.value)" title="Выбрать PDF для просмотра">
                    </select>
                </div>
                <span id="pdfPageInfo" style="color: var(--text-muted); font-size: 12px; white-space: nowrap;">Стр. 1 из ...</span>
            </div>
            <div class="pdf-controls">
                <button class="btn btn-outline" style="padding: 4px 8px;" onclick="prevPage()">◀</button>
                <input type="number" id="pageInput" value="1" min="1" style="width: 50px; background: var(--bg-dark); color: white; border: 1px solid var(--border); text-align: center; border-radius: 4px; padding: 3px;" onchange="goToPage(this.value)">
                <button class="btn btn-outline" style="padding: 4px 8px;" onclick="nextPage()">▶</button>
                <span style="flex: 1;"></span>
                <label style="font-size: 12px; color: var(--text-muted);">Масштаб:</label>
                <select id="zoomSelect" onchange="changeZoom(this.value)" class="model-select">
                    <option value="1.0">100%</option>
                    <option value="1.3" selected>130%</option>
                    <option value="1.6">160%</option>
                    <option value="2.0">200%</option>
                </select>
                <button class="btn btn-outline" style="padding: 4px 8px; font-size: 11px;" onclick="updatePdfViewer()" title="Обновить страницу">🔄</button>
            </div>
            <div class="pdf-view-container" id="pdfContainer">
                <img id="pdfImg" class="pdf-page-img" src="/api/pdf/page/1?zoom=1.3" alt="PDF Page">
            </div>
        </div>

        <!-- Центральная панель: Документ Word с картинками и прямым редактированием -->
        <div class="panel">
            <!-- Верхняя строка: Выбор файла и операции -->
            <div class="panel-header" style="padding: 6px 12px; gap: 8px; justify-content: space-between; border-bottom: 1px solid var(--border);">
                <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                    <span style="white-space: nowrap; font-size: 13px; font-weight: 600;">📄 Файл:</span>
                    <select id="fileSelect" class="model-select" style="max-width: 180px; font-size: 11px;" onchange="onSwitchFile(this.value)" title="Выбрать файл для редактирования">
                    </select>
                    <button class="btn btn-outline" style="padding: 3px 8px; font-size: 11px;" onclick="document.getElementById('fileUploadInput').click()" title="Загрузить .md или .txt файл с компьютера">📂 Загрузить</button>
                    <input type="file" id="fileUploadInput" accept=".md,.markdown,.txt" style="display: none;" onchange="handleFileUpload(event)">
                    <button class="btn btn-outline" style="padding: 3px 8px; font-size: 11px;" onclick="createNewFilePrompt()" title="Создать новый файл">+ Новый</button>
                </div>
                <div style="display: flex; align-items: center; gap: 6px;">
                    <button class="btn btn-outline" style="padding: 3px 10px; font-size: 11px; color: #38bdf8; border-color: rgba(56, 189, 248, 0.4);" onclick="openPdfImagesModal()" title="Галерея картинок из активного PDF">🖼️ Картинки из PDF</button>
                    <span style="font-size: 11px; color: var(--text-muted);" id="charCount">... симв.</span>
                    <button class="btn" style="padding: 3px 12px; font-size: 11px; font-weight: 600;" onclick="saveWordDocument(false)">💾 Сохранить</button>
                    <button class="btn btn-success" style="padding: 3px 12px; font-size: 11px; font-weight: 600;" onclick="compilePdf()" title="Собрать документ в PDF">⚡ Собрать в PDF</button>
                </div>
            </div>

            <!-- Вторая строка: Панель инструментов Word (Риббон) -->
            <div class="word-ribbon-bar">
                <select id="wordFormatSelect" class="word-tool-select" onchange="applyWordFormatBlock(this.value); this.selectedIndex=0;" title="Формат стиля текста">
                    <option value="">Стиль текста ▾</option>
                    <option value="p">Обычный текст</option>
                    <option value="h1">Заголовок 1 (Крупный)</option>
                    <option value="h2">Заголовок 2 (Средний)</option>
                    <option value="h3">Заголовок 3 (Подраздел)</option>
                    <option value="blockquote">Цитата</option>
                </select>

                <span class="word-tool-sep"></span>

                <button type="button" class="word-tool-btn" onclick="execWordCmd('bold')" title="Полужирный (Ctrl+B)"><b>Ж</b></button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('italic')" title="Курсив (Ctrl+I)"><i>К</i></button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('underline')" title="Подчеркнутый (Ctrl+U)"><u>Ч</u></button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('strikeThrough')" title="Зачеркнутый"><s>S</s></button>

                <span class="word-tool-sep"></span>

                <button type="button" class="word-tool-btn" onclick="execWordCmd('justifyLeft')" title="По левому краю">⬅</button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('justifyCenter')" title="По центру">⏺</button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('justifyRight')" title="По правому краю">➡</button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('justifyFull')" title="По ширине">↔</button>

                <span class="word-tool-sep"></span>

                <button type="button" class="word-tool-btn" onclick="execWordCmd('insertUnorderedList')" title="Маркированный список">• Список</button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('insertOrderedList')" title="Нумерованный список">1. Нумерация</button>

                <span class="word-tool-sep"></span>

                <button type="button" class="word-tool-btn word-tool-btn-accent" onclick="openPdfImagesModal()" title="Вставить иллюстрацию из PDF">🖼️ Вставить картинку</button>
                <button type="button" class="word-tool-btn" onclick="insertWordPageBreak()" title="Вставить разрыв страницы">📄 Разрыв страницы</button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('insertHorizontalRule')" title="Разделительная линия">➖ Линия</button>

                <div style="flex: 1;"></div>

                <button type="button" class="word-tool-btn" onclick="execWordCmd('undo')" title="Отменить (Ctrl+Z)">↩</button>
                <button type="button" class="word-tool-btn" onclick="execWordCmd('redo')" title="Повторить (Ctrl+Y)">↪</button>
            </div>

            <!-- Область листа Word (холст с отступами и белым листом страницы) -->
            <div class="editor-container" id="editorContainer" onclick="onDocumentWorkspaceClick(event)">
                <div id="wordSheet" class="word-document-page" contenteditable="true" spellcheck="false" oninput="onWordSheetInput()">
                    <div style="color: #94a3b8; text-align: center; padding: 40px;">Загрузка документа...</div>
                </div>
                <textarea id="mdEditor" style="display: none;"></textarea>
            </div>
        </div>

        <!-- Правая панель: AI Ассистент -->
        <div class="panel">
            <div class="panel-header">
                <span>🧠 AI-Редактор (Ollama / Qwen)</span>
                <select id="modelSelect" class="model-select">
                    <option value="qwen2.5:3b">qwen2.5:3b</option>
                </select>
            </div>
            
            <!-- Панель управления автоматическими действиями -->
            <div style="background: var(--bg-card); padding: 8px 12px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 6px; font-size: 12px;">
                <div style="display: flex; gap: 15px; align-items: center; justify-content: space-between;">
                    <label style="display: flex; align-items: center; gap: 6px; cursor: pointer; color: #f1c40f; font-weight: 600;" title="Когда включено, ассистент запрашивает подтверждение перед внесением изменений в текст">
                        <input type="checkbox" id="requireConfirmToggle" checked style="accent-color: #f1c40f; transform: scale(1.15);">
                        <span>🛡️ Спрашивать подтверждение замены</span>
                    </label>
                    <label style="display: flex; align-items: center; gap: 6px; cursor: pointer; color: #00adb5;">
                        <input type="checkbox" id="autoCompileToggle" checked style="accent-color: #00adb5; transform: scale(1.15);">
                        <span>⚡ Авто-сборка PDF</span>
                    </label>
                </div>
                <div style="display: flex; gap: 6px; overflow-x: auto; padding-top: 4px; scrollbar-width: thin;">
                    <button class="btn btn-outline" style="padding: 3px 8px; font-size: 11px; white-space: nowrap;" onclick="insertQuickPrompt('Замени слово «глубокий» на «мощный»')">✏️ Пример замены слова</button>
                    <button class="btn btn-outline" style="padding: 3px 8px; font-size: 11px; white-space: nowrap;" onclick="insertQuickPrompt('Добавь в главу 4 абзац о том, почему глубокие модули устойчивее к рефакторингу, чем классит')">+ Абзац в главу 4</button>
                    <button class="btn btn-outline" style="padding: 3px 8px; font-size: 11px; white-space: nowrap;" onclick="insertQuickPrompt('Добавь в главу 2 новый блок: Тревожный сигнал: Тактическое торнадо с описанием последствий')">+ Тревожный сигнал</button>
                </div>
            </div>

            <div class="chat-container">
                <div class="chat-messages" id="chatMessages">
                    <div class="chat-msg ai">
                        Здравствуйте! Я ваш интеллектуальный ассистент по редактированию и конвертации файлов.<br><br>
                        📁 <b>Активный файл:</b> <span id="chatActiveFile" style="color: var(--accent); font-weight: bold;">translated_programming_book.md</span><br><br>
                        🛡️ <b>Безопасный режим с подтверждением замен:</b><br>
                        Вы можете попросить меня заменить, изменить или дополнить любой фрагмент в текущем выбранном файле (например, <i>«Замени слово X на Y»</i> или <i>«Добавь раздел в главу 4»</i>).<br><br>
                        Я найду точный фрагмент в файле, покажу наглядный блок замены и <b>спрошу ваше подтверждение</b>. Как только вы подтвердите, я <b>автоматически внесу замену в файл</b> и обновлю редактор!
                    </div>
                </div>
                <div class="chat-input-area">
                    <div class="chat-input-row">
                        <textarea id="chatInput" class="chat-input" placeholder="Спросить ассистента или предложить правку... (Ctrl+Enter)" onkeydown="if(event.ctrlKey && event.key==='Enter') sendChatMessage()"></textarea>
                        <button id="sendChatBtn" class="btn" style="height: 50px; min-width: 95px;" onclick="sendChatMessage()">Отправить</button>
                        <button id="stopChatBtn" class="btn" style="height: 50px; min-width: 95px; background: #e74c3c; color: white; display: none;" onclick="stopChatMessage()">⏹ Стоп</button>
                    </div>
                </div>
            </div>
        </div>
    </main>

    <!-- Модальное окно: Галерея картинок из PDF файла -->
    <div id="pdfImagesModal" class="modal-overlay" style="display: none;" onclick="if(event.target===this) closePdfImagesModal()">
        <div class="modal-content">
            <div class="modal-header" style="display: flex; align-items: center; justify-content: space-between; padding: 12px 18px; border-bottom: 1px solid var(--border);">
                <div style="display: flex; align-items: center; gap: 10px;">
                    <span style="font-size: 15px; font-weight: 600;">🖼️ Считывание картинок из PDF</span>
                    <button class="btn btn-outline" style="padding: 3px 10px; font-size: 11px; color: #38bdf8;" onclick="extractImagesFromPdfNow()" title="Заново просканировать PDF и извлечь все иллюстрации">🔄 Считать заново из PDF</button>
                </div>
                <button class="btn btn-outline" style="padding: 2px 8px; font-size: 13px;" onclick="closePdfImagesModal()">✕</button>
            </div>
            <div style="padding: 9px 18px; background: rgba(0, 173, 181, 0.08); font-size: 12px; color: var(--text-muted); border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between;">
                <span>💡 Нажмите на любую картинку, чтобы <b>вставить её в редактируемый файл</b> в текущую позицию.</span>
                <span id="pdfImagesCount" style="font-weight: 600; color: var(--text-main);">...</span>
            </div>
            <div id="pdfImagesGrid" style="flex: 1; overflow-y: auto; padding: 16px; display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 14px; min-height: 280px;">
                <div style="grid-column: 1 / -1; text-align: center; color: var(--text-muted); padding: 40px;">Загрузка картинок из PDF...</div>
            </div>
            <div class="modal-footer" style="padding: 10px 18px; border-top: 1px solid var(--border); display: flex; justify-content: flex-end; align-items: center;">
                <button class="btn btn-outline" onclick="closePdfImagesModal()">Закрыть</button>
            </div>
        </div>
    </div>

    <div id="toast"></div>

    <script>
        let activeFile = 'translated_programming_book.md';
        let activePdf = '2018-John Ousterhout-A Philosophy of Software Design (Russian).pdf';
        let currentPage = 1;
        let totalPages = 84;
        let currentZoom = 1.3;
        // ==========================================
        // РЕДАКТОР WORD: ПРЕОБРАЗОВАНИЕ MARKDOWN <-> WORD HTML
        // ==========================================

        function formatInlineMarkdown(text) {
            if (!text) return '';
            let s = escapeHtml(text);
            s = s.replace(/\*\*(.*?)\*\*/g, '<b>$1</b>');
            s = s.replace(/\*([^\*]+)\*/g, '<i>$1</i>');
            s = s.replace(/`([^`]+)`/g, '<code class="word-code">$1</code>');
            return s;
        }

        function markdownToWordHtml(md) {
            if (!md) return '<p><br></p>';

            const lines = md.split('\n');
            let html = '';
            let inList = false;
            let listType = 'ul';
            let inBlockquote = false;

            for (let i = 0; i < lines.length; i++) {
                let line = lines[i];

                // 1. Разрыв страницы <!-- PAGEBREAK -->
                if (/<!--\s*PAGEBREAK\s*-->/i.test(line)) {
                    if (inList) { html += `</${listType}>`; inList = false; }
                    if (inBlockquote) { html += '</blockquote>'; inBlockquote = false; }
                    html += '<div class="word-pagebreak" contenteditable="false"><span>📄 Разрыв страницы (PAGEBREAK)</span></div>';
                    continue;
                }

                // 2. Картинки: ![alt](url)
                const imgMatch = line.match(/^!\[(.*?)\]\((.*?)\)$/);
                if (imgMatch) {
                    if (inList) { html += `</${listType}>`; inList = false; }
                    if (inBlockquote) { html += '</blockquote>'; inBlockquote = false; }
                    const alt = imgMatch[1];
                    const rawUrl = imgMatch[2].trim();
                    let cleanUrl = rawUrl;
                    let width = 380;
                    let align = 'center';

                    if (rawUrl.includes('?')) {
                        const parts = rawUrl.split('?');
                        cleanUrl = parts[0];
                        const params = new URLSearchParams(parts[1]);
                        if (params.has('w')) width = parseInt(params.get('w'), 10) || 380;
                        if (params.has('align')) align = params.get('align').toLowerCase() || 'center';
                    } else {
                        if (cleanUrl.includes('page_1_img_1') || alt.toLowerCase().includes('обложка')) {
                            width = 340;
                        } else if (cleanUrl.includes('page_19_img_1') || alt.toLowerCase().includes('формула')) {
                            width = 280;
                        }
                    }

                    let displayUrl = cleanUrl;
                    if (!displayUrl.startsWith('/') && !displayUrl.startsWith('http')) {
                        displayUrl = '/' + displayUrl;
                    }

                    html += `
                    <div class="word-img-box align-${align}" contenteditable="false" data-raw-url="${cleanUrl}" data-width="${width}" data-align="${align}" style="width: ${width}px;" onclick="selectWordImg(event, this)">
                        <div class="word-img-menu">
                            <button type="button" class="word-img-menu-btn ${align==='left'?'active':''}" data-align="left" onclick="onWordImgAlign(event, this, 'left')" title="По левому краю">⬅</button>
                            <button type="button" class="word-img-menu-btn ${align==='center'?'active':''}" data-align="center" onclick="onWordImgAlign(event, this, 'center')" title="По центру">⏺</button>
                            <button type="button" class="word-img-menu-btn ${align==='right'?'active':''}" data-align="right" onclick="onWordImgAlign(event, this, 'right')" title="По правому краю">➡</button>
                            <span style="width: 1px; height: 16px; background: #475569; margin: 0 4px;"></span>
                            <button type="button" class="word-img-menu-btn" onclick="onWordImgPreset(event, this, 260)">S</button>
                            <button type="button" class="word-img-menu-btn" onclick="onWordImgPreset(event, this, 380)">M</button>
                            <button type="button" class="word-img-menu-btn" onclick="onWordImgPreset(event, this, 540)">L</button>
                            <button type="button" class="word-img-menu-btn" onclick="onWordImgPreset(event, this, 720)">XL</button>
                            <span class="word-img-badge" style="color: #38bdf8; font-weight: bold; font-size: 11px; margin: 0 4px;">${width}px</span>
                            <button type="button" class="word-img-menu-btn" style="background: #dc2626; color: white;" onclick="onWordImgDelete(event, this)" title="Удалить картинку">🗑️</button>
                        </div>
                        <div class="word-img-frame">
                            <img src="${displayUrl}" alt="${escapeHtml(alt)}" loading="lazy" onerror="handleImgError(this)">
                            <div class="word-resize-handle handle-nw" data-handle="nw" onmousedown="onWordHandleMouseDown(event, this, 'nw')"></div>
                            <div class="word-resize-handle handle-n" data-handle="n" onmousedown="onWordHandleMouseDown(event, this, 'n')"></div>
                            <div class="word-resize-handle handle-ne" data-handle="ne" onmousedown="onWordHandleMouseDown(event, this, 'ne')"></div>
                            <div class="word-resize-handle handle-e" data-handle="e" onmousedown="onWordHandleMouseDown(event, this, 'e')"></div>
                            <div class="word-resize-handle handle-se" data-handle="se" onmousedown="onWordHandleMouseDown(event, this, 'se')"></div>
                            <div class="word-resize-handle handle-s" data-handle="s" onmousedown="onWordHandleMouseDown(event, this, 's')"></div>
                            <div class="word-resize-handle handle-sw" data-handle="sw" onmousedown="onWordHandleMouseDown(event, this, 'sw')"></div>
                            <div class="word-resize-handle handle-w" data-handle="w" onmousedown="onWordHandleMouseDown(event, this, 'w')"></div>
                        </div>
                    </div>`;

                    if (alt && alt.length > 0) {
                        html += `<p class="word-img-caption align-${align}" contenteditable="true" data-caption-for="img">${formatInlineMarkdown(alt)}</p>`;
                    }
                    html += `<p class="word-spacer-p" contenteditable="true"><br></p>`;
                    continue;
                }

                // 3. Заголовки
                if (line.startsWith('# ')) {
                    if (inList) { html += `</${listType}>`; inList = false; }
                    if (inBlockquote) { html += '</blockquote>'; inBlockquote = false; }
                    html += `<h1>${formatInlineMarkdown(line.substring(2))}</h1>`;
                    continue;
                }
                if (line.startsWith('## ')) {
                    if (inList) { html += `</${listType}>`; inList = false; }
                    if (inBlockquote) { html += '</blockquote>'; inBlockquote = false; }
                    html += `<h2>${formatInlineMarkdown(line.substring(3))}</h2>`;
                    continue;
                }
                if (line.startsWith('### ')) {
                    if (inList) { html += `</${listType}>`; inList = false; }
                    if (inBlockquote) { html += '</blockquote>'; inBlockquote = false; }
                    html += `<h3>${formatInlineMarkdown(line.substring(4))}</h3>`;
                    continue;
                }
                if (line.startsWith('#### ')) {
                    if (inList) { html += `</${listType}>`; inList = false; }
                    if (inBlockquote) { html += '</blockquote>'; inBlockquote = false; }
                    html += `<h4>${formatInlineMarkdown(line.substring(5))}</h4>`;
                    continue;
                }

                // 4. Горизонтальная линия
                if (/^---$/.test(line.trim())) {
                    if (inList) { html += `</${listType}>`; inList = false; }
                    if (inBlockquote) { html += '</blockquote>'; inBlockquote = false; }
                    html += '<hr>';
                    continue;
                }

                // 5. Цитата
                if (line.startsWith('> ')) {
                    if (inList) { html += `</${listType}>`; inList = false; }
                    if (!inBlockquote) { html += '<blockquote>'; inBlockquote = true; }
                    html += `<p>${formatInlineMarkdown(line.substring(2))}</p>`;
                    continue;
                } else if (inBlockquote) {
                    html += '</blockquote>';
                    inBlockquote = false;
                }

                // 6. Списки
                const ulMatch = line.match(/^\s*[-*]\s+(.*)$/);
                const olMatch = line.match(/^\s*(\d+)\.\s+(.*)$/);
                if (ulMatch) {
                    if (!inList || listType !== 'ul') {
                        if (inList) html += `</${listType}>`;
                        html += '<ul>';
                        inList = true;
                        listType = 'ul';
                    }
                    html += `<li>${formatInlineMarkdown(ulMatch[1])}</li>`;
                    continue;
                } else if (olMatch) {
                    if (!inList || listType !== 'ol') {
                        if (inList) html += `</${listType}>`;
                        html += '<ol>';
                        inList = true;
                        listType = 'ol';
                    }
                    html += `<li>${formatInlineMarkdown(olMatch[2])}</li>`;
                    continue;
                } else if (inList) {
                    html += `</${listType}>`;
                    inList = false;
                }

                // 7. Тревожные сигналы
                if (line.includes('Тревожный сигнал:')) {
                    html += `<div class="word-red-flag">${formatInlineMarkdown(line)}</div>`;
                    continue;
                }

                // 8. Обычный абзац
                if (line.trim().length === 0) {
                    continue;
                } else {
                    html += `<p>${formatInlineMarkdown(line)}</p>`;
                }
            }

            if (inList) html += `</${listType}>`;
            if (inBlockquote) html += '</blockquote>';

            return html;
        }

        function cleanInlineFormatting(el) {
            if (!el) return '';
            let html = el.innerHTML;
            html = html.replace(/<div class="word-img-menu"[\s\S]*?<\/div>/gi, '');
            html = html.replace(/<div class="word-resize-handle[\s\S]*?<\/div>/gi, '');
            html = html.replace(/<(?:b|strong)>(.*?)<\/(?:b|strong)>/gi, '**$1**');
            html = html.replace(/<(?:i|em)>(.*?)<\/(?:i|em)>/gi, '*$1*');
            html = html.replace(/<code class="word-code">(.*?)<\/code>/gi, '`$1`');
            html = html.replace(/<code>(.*?)<\/code>/gi, '`$1`');
            html = html.replace(/<br\s*[\/]?>/gi, '\n');

            const tmp = document.createElement('div');
            tmp.innerHTML = html;
            return (tmp.textContent || tmp.innerText || '').trim();
        }

        function wordSheetToMarkdown() {
            const sheet = document.getElementById('wordSheet');
            if (!sheet) return '';

            let md = [];
            const nodes = Array.from(sheet.childNodes);

            for (let i = 0; i < nodes.length; i++) {
                const node = nodes[i];
                if (node.nodeType === Node.TEXT_NODE) {
                    const t = node.textContent.trim();
                    if (t) md.push(t);
                    continue;
                }
                if (node.nodeType !== Node.ELEMENT_NODE) continue;

                const tag = node.tagName.toLowerCase();

                // 1. Изображение
                if (node.classList && node.classList.contains('word-img-box')) {
                    const rawUrl = node.dataset.rawUrl || '';
                    const width = parseInt(node.dataset.width || node.style.width, 10) || 380;
                    const align = node.dataset.align || 'center';
                    let alt = node.dataset.alt || '';

                    // Проверяем следующий узел на подпись к картинке
                    const nextNode = nodes[i + 1];
                    if (nextNode && nextNode.nodeType === Node.ELEMENT_NODE && nextNode.classList && nextNode.classList.contains('word-img-caption')) {
                        alt = cleanInlineFormatting(nextNode);
                        i++; // пропускаем узел подписи, чтобы не дублировать
                    }

                    // Проверяем пустой разделитель
                    const spacerNode = nodes[i + 1];
                    if (spacerNode && spacerNode.nodeType === Node.ELEMENT_NODE && spacerNode.classList && spacerNode.classList.contains('word-spacer-p')) {
                        const spacerText = cleanInlineFormatting(spacerNode);
                        if (!spacerText) {
                            i++; // пропускаем пустой разделитель
                        }
                    }

                    md.push(`![${alt}](${rawUrl}?w=${width}&align=${align})`);
                    continue;
                }

                // Вложенный img-box внутри параграфа (если браузер вложил)
                const imgInside = node.querySelector ? node.querySelector('.word-img-box') : null;
                if (imgInside) {
                    const rawUrl = imgInside.dataset.rawUrl || '';
                    const width = parseInt(imgInside.dataset.width || imgInside.style.width, 10) || 380;
                    const align = imgInside.dataset.align || 'center';
                    let alt = imgInside.dataset.alt || '';

                    const captionInside = node.querySelector ? node.querySelector('.word-img-caption') : null;
                    if (captionInside) {
                        alt = cleanInlineFormatting(captionInside);
                    }
                    md.push(`![${alt}](${rawUrl}?w=${width}&align=${align})`);
                    continue;
                }

                // Пропуск пустого word-spacer-p
                if (node.classList && node.classList.contains('word-spacer-p')) {
                    const txt = cleanInlineFormatting(node);
                    if (!txt) continue;
                    md.push(txt);
                    continue;
                }

                // Отдельная подпись (если осталась без img-box)
                if (node.classList && node.classList.contains('word-img-caption')) {
                    const txt = cleanInlineFormatting(node);
                    if (txt) md.push(txt);
                    continue;
                }

                if (node.classList && node.classList.contains('word-pagebreak')) {
                    md.push('<!-- PAGEBREAK -->');
                    continue;
                }

                if (tag === 'h1') { md.push(`# ${cleanInlineFormatting(node)}`); continue; }
                if (tag === 'h2') { md.push(`## ${cleanInlineFormatting(node)}`); continue; }
                if (tag === 'h3') { md.push(`### ${cleanInlineFormatting(node)}`); continue; }
                if (tag === 'h4') { md.push(`#### ${cleanInlineFormatting(node)}`); continue; }

                if (tag === 'hr') { md.push('---'); continue; }

                if (tag === 'blockquote') {
                    const lines = node.innerText.split('\n').filter(l => l.trim().length > 0);
                    for (const l of lines) md.push(`> ${l.trim()}`);
                    continue;
                }

                if (tag === 'ul') {
                    const lis = node.querySelectorAll('li');
                    lis.forEach(li => md.push(`- ${cleanInlineFormatting(li)}`));
                    continue;
                }
                if (tag === 'ol') {
                    const lis = node.querySelectorAll('li');
                    lis.forEach((li, idx) => md.push(`${idx + 1}. ${cleanInlineFormatting(li)}`));
                    continue;
                }

                if (node.classList && node.classList.contains('word-red-flag')) {
                    md.push(cleanInlineFormatting(node));
                    continue;
                }

                const txt = cleanInlineFormatting(node);
                if (txt.length > 0) {
                    md.push(txt);
                }
            }

            return md.join('\n\n');
        }

        function loadMarkdownIntoWord(mdText) {
            const sheet = document.getElementById('wordSheet');
            if (!sheet) return;
            sheet.innerHTML = markdownToWordHtml(mdText);
            const editor = document.getElementById('mdEditor');
            if (editor) editor.value = mdText;
            const counter = document.getElementById('charCount');
            if (counter) counter.textContent = `${mdText.length} символов`;
        }

        // ==========================================
        // ИНТЕРАКТИВНОЕ УПРАВЛЕНИЕ КАРТИНКАМИ В СТИЛЕ WORD
        // ==========================================

        let wordResizeState = null;

        function selectWordImg(e, box) {
            if (e) e.stopPropagation();
            document.querySelectorAll('.word-img-box.selected').forEach(b => {
                if (b !== box) b.classList.remove('selected');
            });
            box.classList.add('selected');
        }

        function onDocumentWorkspaceClick(e) {
            if (!e.target.closest('.word-img-box')) {
                document.querySelectorAll('.word-img-box.selected').forEach(b => {
                    b.classList.remove('selected');
                });
            }
        }

        function onWordHandleMouseDown(e, handleEl, handleType) {
            e.preventDefault();
            e.stopPropagation();
            const box = handleEl.closest('.word-img-box');
            if (!box) return;

            selectWordImg(e, box);

            wordResizeState = {
                box: box,
                handle: handleType,
                startX: e.clientX,
                startY: e.clientY,
                startW: box.offsetWidth,
                currentW: box.offsetWidth
            };

            function onMouseMove(ev) {
                if (!wordResizeState) return;
                const h = wordResizeState.handle;
                let delta = 0;

                if (h === 'se' || h === 'e' || h === 'ne') {
                    delta = ev.clientX - wordResizeState.startX;
                } else if (h === 'sw' || h === 'w' || h === 'nw') {
                    delta = wordResizeState.startX - ev.clientX;
                } else if (h === 's' || h === 'n') {
                    delta = (ev.clientY - wordResizeState.startY) * 1.2;
                    if (h === 'n') delta = -delta;
                }

                let newW = Math.round(wordResizeState.startW + delta);
                if (newW < 120) newW = 120;
                if (newW > 820) newW = 820;

                wordResizeState.currentW = newW;
                wordResizeState.box.style.width = newW + 'px';
                wordResizeState.box.dataset.width = newW;

                const badge = wordResizeState.box.querySelector('.word-img-badge');
                if (badge) badge.textContent = newW + 'px';
            }

            function onMouseUp(ev) {
                if (!wordResizeState) return;
                window.removeEventListener('mousemove', onMouseMove);
                window.removeEventListener('mouseup', onMouseUp);
                const finalW = wordResizeState.currentW;
                wordResizeState = null;
                saveWordDocument(true);
                showToast(`Размер картинки: ${finalW}px`);
            }

            window.addEventListener('mousemove', onMouseMove);
            window.addEventListener('mouseup', onMouseUp);
        }

        function onWordImgAlign(e, btn, align) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            const box = btn.closest('.word-img-box');
            if (!box) return;

            box.classList.remove('align-left', 'align-center', 'align-right');
            box.classList.add('align-' + align);
            box.dataset.align = align;

            // Также синхронизируем выравнивание соседней подписи
            const next = box.nextElementSibling;
            if (next && next.classList.contains('word-img-caption')) {
                next.classList.remove('align-left', 'align-center', 'align-right');
                next.classList.add('align-' + align);
            }

            box.querySelectorAll('.word-img-menu-btn[data-align]').forEach(b => {
                b.classList.toggle('active', b.dataset.align === align);
            });

            saveWordDocument(true);
            const alignRu = align === 'left' ? 'слева' : (align === 'right' ? 'справа' : 'по центру');
            showToast(`Выравнивание: ${alignRu}`);
        }

        function onWordImgPreset(e, btn, width) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            const box = btn.closest('.word-img-box');
            if (!box) return;

            box.style.width = width + 'px';
            box.dataset.width = width;

            const badge = box.querySelector('.word-img-badge');
            if (badge) badge.textContent = width + 'px';

            saveWordDocument(true);
            showToast(`Ширина: ${width}px`);
        }

        function onWordImgDelete(e, btn) {
            if (e) { e.preventDefault(); e.stopPropagation(); }
            if (!confirm('Удалить эту картинку из документа?')) return;
            const box = btn.closest('.word-img-box');
            if (box) {
                const next = box.nextElementSibling;
                if (next && next.classList.contains('word-img-caption')) {
                    const spacer = next.nextElementSibling;
                    if (spacer && spacer.classList.contains('word-spacer-p')) {
                        spacer.remove();
                    }
                    next.remove();
                } else if (next && next.classList.contains('word-spacer-p')) {
                    next.remove();
                }
                box.remove();
                saveWordDocument(true);
                showToast('Картинка удалена');
            }
        }

        // ==========================================
        // КОМАНДЫ ФОРМАТИРОВАНИЯ И СОХРАНЕНИЯ WORD
        // ==========================================

        function execWordCmd(cmd, val = null) {
            document.getElementById('wordSheet').focus();
            document.execCommand(cmd, false, val);
            saveWordDocumentDebounced();
        }

        function applyWordFormatBlock(tag) {
            if (!tag) return;
            document.getElementById('wordSheet').focus();
            document.execCommand('formatBlock', false, tag);
            saveWordDocumentDebounced();
        }

        function insertWordPageBreak() {
            const pbHtml = '<div class="word-pagebreak" contenteditable="false"><span>📄 Разрыв страницы (PAGEBREAK)</span></div><p><br></p>';
            document.getElementById('wordSheet').focus();
            document.execCommand('insertHTML', false, pbHtml);
            saveWordDocumentDebounced();
        }

        let wordSaveTimer = null;
        function onWordSheetInput() {
            const text = document.getElementById('wordSheet').innerText;
            const counter = document.getElementById('charCount');
            if (counter) counter.textContent = `${text.length} символов`;

            saveWordDocumentDebounced();
        }

        function saveWordDocumentDebounced() {
            clearTimeout(wordSaveTimer);
            wordSaveTimer = setTimeout(() => {
                saveWordDocument(true);
            }, 800);
        }

        async function saveWordDocument(silent = false) {
            const md = wordSheetToMarkdown();
            const editor = document.getElementById('mdEditor');
            if (editor) editor.value = md;

            const counter = document.getElementById('charCount');
            if (counter) counter.textContent = `${md.length} символов`;

            try {
                const resp = await fetch('/api/book', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({text: md, file: activeFile})
                });
                const res = await resp.json();
                if (res.ok) {
                    if (!silent) showToast(`Файл «${activeFile}» сохранен!`);
                    await loadFiles();
                } else {
                    if (!silent) showToast('Ошибка: ' + res.error, true);
                }
            } catch (e) {
                if (!silent) showToast('Ошибка сохранения', true);
            }
        }

        const saveMarkdown = saveWordDocument;
        const updateVisualView = () => {};

        function handleImgError(img) {
            if (!img.dataset.retried) {
                img.dataset.retried = 'true';
                const src = img.getAttribute('src');
                const fname = src.split('/').pop().split('?')[0];
                fetch('/api/pdf/extract', { method: 'POST' })
                    .then(() => {
                        img.src = '/images/' + fname + '?t=' + Date.now();
                    })
                    .catch(() => {});
            }
        }

        async function openPdfImagesModal() {
            const modal = document.getElementById('pdfImagesModal');
            if (modal) modal.style.display = 'flex';
            await loadPdfImages();
        }

        function closePdfImagesModal() {
            const modal = document.getElementById('pdfImagesModal');
            if (modal) modal.style.display = 'none';
        }

        async function extractImagesFromPdfNow() {
            const grid = document.getElementById('pdfImagesGrid');
            const countLabel = document.getElementById('pdfImagesCount');
            if (countLabel) countLabel.textContent = 'Считывание картинок из PDF...';
            if (grid) grid.innerHTML = '<div style="grid-column: 1 / -1; text-align: center; color: var(--text-muted); padding: 40px;">⏳ Извлечение картинок из текущего PDF файла...</div>';
            try {
                const resp = await fetch('/api/pdf/extract', { method: 'POST' });
                const res = await resp.json();
                if (res.ok) {
                    showToast(`Успешно считано ${res.count} картинок из PDF!`);
                    await loadPdfImages();
                } else {
                    showToast('Ошибка считывания: ' + res.error, true);
                }
            } catch (e) {
                showToast('Сбой извлечения картинок', true);
            }
        }

        async function loadPdfImages() {
            const grid = document.getElementById('pdfImagesGrid');
            const countLabel = document.getElementById('pdfImagesCount');
            if (!grid) return;
            try {
                const resp = await fetch('/api/pdf/images');
                const data = await resp.json();
                const images = data.images || [];

                if (countLabel) {
                    countLabel.textContent = `Всего в PDF: ${images.length} иллюстраций`;
                }

                if (images.length === 0) {
                    grid.innerHTML = '<div style="grid-column: 1 / -1; text-align: center; color: var(--text-muted); padding: 30px;">В активном PDF картинки еще не найдены.<br><br><button class="btn btn-outline" onclick="extractImagesFromPdfNow()">Считать из PDF</button></div>';
                    return;
                }

                grid.innerHTML = '';
                images.forEach(img => {
                    const card = document.createElement('div');
                    card.className = 'gallery-item-card';
                    const sizeKb = Math.max(1, Math.round(img.size / 1024));
                    card.innerHTML = `
                        <img src="${img.url}?t=${Date.now()}" alt="${escapeHtml(img.label)}" loading="lazy" onerror="handleImgError(this)">
                        <div class="gallery-item-title" title="${escapeHtml(img.label)}">${escapeHtml(img.label)}</div>
                        <div class="gallery-item-sub">${img.name} (${sizeKb} КБ)</div>
                        <button class="gallery-item-btn">Вставить в документ ➕</button>
                    `;
                    card.onclick = () => insertImageIntoWord(img.rel_path, img.label);
                    grid.appendChild(card);
                });
            } catch (e) {
                grid.innerHTML = '<div style="grid-column: 1 / -1; text-align: center; color: red; padding: 30px;">Ошибка загрузки списка картинок</div>';
            }
        }

        function insertImageIntoWord(relPath, altText) {
            closePdfImagesModal();
            const sheet = document.getElementById('wordSheet');
            if (!sheet) return;

            let cleanUrl = relPath.trim();
            const isCover = cleanUrl.includes('page_1_img_1') || altText.toLowerCase().includes('обложка');
            const width = isCover ? 340 : 440;
            const align = 'center';

            let displayUrl = cleanUrl;
            if (!displayUrl.startsWith('/') && !displayUrl.startsWith('http')) {
                displayUrl = '/' + displayUrl;
            }

            const imgHtml = `
            <div class="word-img-box align-${align} selected" contenteditable="false" data-raw-url="${cleanUrl}" data-width="${width}" data-align="${align}" style="width: ${width}px;" onclick="selectWordImg(event, this)">
                <div class="word-img-menu">
                    <button type="button" class="word-img-menu-btn" data-align="left" onclick="onWordImgAlign(event, this, 'left')" title="Влево">⬅</button>
                    <button type="button" class="word-img-menu-btn active" data-align="center" onclick="onWordImgAlign(event, this, 'center')" title="По центру">⏺</button>
                    <button type="button" class="word-img-menu-btn" data-align="right" onclick="onWordImgAlign(event, this, 'right')" title="Вправо">➡</button>
                    <span style="width: 1px; height: 16px; background: #475569; margin: 0 4px;"></span>
                    <button type="button" class="word-img-menu-btn" onclick="onWordImgPreset(event, this, 260)">S</button>
                    <button type="button" class="word-img-menu-btn" onclick="onWordImgPreset(event, this, 380)">M</button>
                    <button type="button" class="word-img-menu-btn" onclick="onWordImgPreset(event, this, 540)">L</button>
                    <button type="button" class="word-img-menu-btn" onclick="onWordImgPreset(event, this, 720)">XL</button>
                    <span class="word-img-badge" style="color: #38bdf8; font-weight: bold; font-size: 11px; margin: 0 4px;">${width}px</span>
                    <button type="button" class="word-img-menu-btn" style="background: #dc2626; color: white;" onclick="onWordImgDelete(event, this)" title="Удалить">🗑️</button>
                </div>
                <div class="word-img-frame">
                    <img src="${displayUrl}" alt="${escapeHtml(altText)}" loading="lazy" onerror="handleImgError(this)">
                    <div class="word-resize-handle handle-nw" data-handle="nw" onmousedown="onWordHandleMouseDown(event, this, 'nw')"></div>
                    <div class="word-resize-handle handle-n" data-handle="n" onmousedown="onWordHandleMouseDown(event, this, 'n')"></div>
                    <div class="word-resize-handle handle-ne" data-handle="ne" onmousedown="onWordHandleMouseDown(event, this, 'ne')"></div>
                    <div class="word-resize-handle handle-e" data-handle="e" onmousedown="onWordHandleMouseDown(event, this, 'e')"></div>
                    <div class="word-resize-handle handle-se" data-handle="se" onmousedown="onWordHandleMouseDown(event, this, 'se')"></div>
                    <div class="word-resize-handle handle-s" data-handle="s" onmousedown="onWordHandleMouseDown(event, this, 's')"></div>
                    <div class="word-resize-handle handle-sw" data-handle="sw" onmousedown="onWordHandleMouseDown(event, this, 'sw')"></div>
                    <div class="word-resize-handle handle-w" data-handle="w" onmousedown="onWordHandleMouseDown(event, this, 'w')"></div>
                </div>
            </div>` + (altText ? `<p class="word-img-caption align-${align}" contenteditable="true" data-caption-for="img">${formatInlineMarkdown(altText)}</p>` : '') + `<p class="word-spacer-p" contenteditable="true"><br></p>`;

            sheet.focus();
            const sel = window.getSelection();
            if (sel && sel.rangeCount > 0) {
                document.execCommand('insertHTML', false, imgHtml);
            } else {
                sheet.insertAdjacentHTML('beforeend', imgHtml);
            }

            saveWordDocument(true);
            showToast(`🖼️ Картинка вставлена в документ!`);
        }

        function showToast(msg, isError = false) {
            const toast = document.getElementById('toast');
            toast.textContent = msg;
            toast.style.background = isError ? 'var(--accent-red)' : 'var(--accent-green)';
            toast.style.opacity = '1';
            setTimeout(() => { toast.style.opacity = '0'; }, 3000);
        }

        async function loadFiles() {
            try {
                const resp = await fetch('/api/files');
                const data = await resp.json();
                activeFile = data.active_file;
                activePdf = data.active_pdf;

                const badge = document.getElementById('activeFileBadge');
                if (badge) badge.textContent = activeFile;
                const chatFile = document.getElementById('chatActiveFile');
                if (chatFile) chatFile.textContent = activeFile;

                const fileSel = document.getElementById('fileSelect');
                if (fileSel) {
                    fileSel.innerHTML = '';
                    data.files.forEach(f => {
                        const opt = document.createElement('option');
                        opt.value = f.name;
                        const sizeKb = Math.max(1, Math.round(f.size / 1024));
                        opt.textContent = `${f.name} (${sizeKb} КБ)`;
                        if (f.name === activeFile) opt.selected = true;
                        fileSel.appendChild(opt);
                    });
                }

                const pdfSel = document.getElementById('pdfSelect');
                if (pdfSel) {
                    pdfSel.innerHTML = '';
                    data.pdfs.forEach(p => {
                        const opt = document.createElement('option');
                        opt.value = p.name;
                        const sizeKb = Math.max(1, Math.round(p.size / 1024));
                        opt.textContent = `${p.name} (${sizeKb} КБ)`;
                        if (p.name === activePdf) opt.selected = true;
                        pdfSel.appendChild(opt);
                    });
                }

                updateDownloadLink();
            } catch (e) {
                console.error('Ошибка загрузки списка файлов:', e);
            }
        }

        function updateDownloadLink() {
            const dBtn = document.getElementById('downloadPdfBtn');
            if (dBtn) {
                dBtn.href = `/api/pdf?file=${encodeURIComponent(activePdf)}`;
                dBtn.download = activePdf;
            }
        }

        async function onSwitchFile(filename) {
            if (!filename) return;
            try {
                const resp = await fetch('/api/files/select', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({file: filename, type: 'md'})
                });
                const res = await resp.json();
                if (res.ok) {
                    activeFile = res.active_file;
                    loadMarkdownIntoWord(res.text);
                    const badge = document.getElementById('activeFileBadge');
                    if (badge) badge.textContent = activeFile;
                    const chatFile = document.getElementById('chatActiveFile');
                    if (chatFile) chatFile.textContent = activeFile;

                    showToast(`Выбран файл: ${activeFile}`);

                    if (res.active_pdf) {
                        activePdf = res.active_pdf;
                    }
                    await loadFiles();
                    await updatePdfViewer();
                } else {
                    showToast('Ошибка выбора файла: ' + res.error, true);
                }
            } catch (e) {
                showToast('Сбой смены файла', true);
            }
        }

        async function onSwitchPdf(pdfName) {
            if (!pdfName) return;
            try {
                const resp = await fetch('/api/files/select', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({file: pdfName, type: 'pdf'})
                });
                const res = await resp.json();
                if (res.ok) {
                    activePdf = res.active_pdf;
                    totalPages = res.pages || 0;
                    updateDownloadLink();
                    loadPage(1);
                    showToast(`Просмотр PDF: ${activePdf}`);
                }
            } catch (e) {
                showToast('Сбой переключения PDF', true);
            }
        }

        async function updatePdfViewer() {
            try {
                const resp = await fetch(`/api/pdf/info?file=${encodeURIComponent(activePdf)}`);
                const info = await resp.json();
                if (info.exists && info.pages > 0) {
                    totalPages = info.pages;
                    document.getElementById('pageInput').max = totalPages;
                    loadPage(currentPage > totalPages ? 1 : currentPage);
                } else {
                    totalPages = 0;
                    document.getElementById('pdfPageInfo').textContent = 'PDF еще не скомпилирован';
                    document.getElementById('pdfImg').src = '';
                }
            } catch (e) {
                console.error(e);
            }
        }

        function handleFileUpload(event) {
            const file = event.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = async (e) => {
                const content = e.target.result;
                try {
                    const resp = await fetch('/api/files/upload', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({name: file.name, content: content})
                    });
                    const res = await resp.json();
                    if (res.ok) {
                        showToast(`Файл «${file.name}» загружен!`);
                        activeFile = res.active_file;
                        loadMarkdownIntoWord(res.text);
                        await loadFiles();
                        await updatePdfViewer();
                    } else {
                        showToast('Ошибка загрузки: ' + res.error, true);
                    }
                } catch (err) {
                    showToast('Сбой загрузки файла', true);
                }
            };
            reader.readAsText(file, 'UTF-8');
            event.target.value = '';
        }

        async function createNewFilePrompt() {
            const name = prompt('Введите имя нового файла (например, new_chapter.md):', 'new_document.md');
            if (!name || !name.trim()) return;
            try {
                const resp = await fetch('/api/files/new', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({name: name.trim()})
                });
                const res = await resp.json();
                if (res.ok) {
                    showToast(`Файл «${res.active_file}» создан!`);
                    activeFile = res.active_file;
                    loadMarkdownIntoWord(res.text);
                    await loadFiles();
                    await updatePdfViewer();
                } else {
                    showToast('Ошибка: ' + res.error, true);
                }
            } catch (e) {
                showToast('Сбой создания файла', true);
            }
        }

        async function loadBook() {
            try {
                const resp = await fetch(`/api/book?file=${encodeURIComponent(activeFile)}`);
                const data = await resp.json();
                loadMarkdownIntoWord(data.text);
            } catch (e) {
                showToast('Ошибка загрузки текста', true);
            }
        }

        async function compilePdf() {
            const btn = document.getElementById('compileBtn');
            btn.textContent = '⏳ Компиляция...';
            btn.disabled = true;
            try {
                await saveMarkdown();
                showToast(`⏳ Конвертация «${activeFile}» в PDF...`, false);
                const resp = await fetch('/api/compile', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({file: activeFile})
                });
                const res = await resp.json();
                if (res.ok) {
                    showToast(`Готово! Собрано ${res.pages} стр. в «${res.pdf_file}»`);
                    activePdf = res.pdf_file;
                    totalPages = res.pages;
                    await loadFiles();
                    loadPage(1);
                } else {
                    showToast('Ошибка компиляции: ' + res.message, true);
                }
            } catch (e) {
                showToast('Сбой компиляции', true);
            } finally {
                btn.textContent = '⚡ Собрать в PDF';
                btn.disabled = false;
            }
        }

        function loadPage(page) {
            if (totalPages <= 0) {
                document.getElementById('pdfPageInfo').textContent = 'PDF пуст или не скомпилирован';
                return;
            }
            if (page < 1) page = 1;
            if (page > totalPages) page = totalPages;
            currentPage = page;
            document.getElementById('pageInput').value = page;
            document.getElementById('pdfPageInfo').textContent = `Стр. ${page} из ${totalPages}`;
            document.getElementById('pdfImg').src = `/api/pdf/page/${page}?file=${encodeURIComponent(activePdf)}&zoom=${currentZoom}&t=${Date.now()}`;
        }

        function prevPage() { if (currentPage > 1) loadPage(currentPage - 1); }
        function nextPage() { if (currentPage < totalPages) loadPage(currentPage + 1); }
        function goToPage(val) { loadPage(parseInt(val) || 1); }
        function changeZoom(val) {
            currentZoom = parseFloat(val);
            loadPage(currentPage);
        }

        async function checkAiStatus() {
            try {
                const resp = await fetch('/api/status');
                const data = await resp.json();
                const dot = document.getElementById('aiDot');
                const text = document.getElementById('aiStatusText');
                const select = document.getElementById('modelSelect');

                if (data.connected) {
                    dot.className = 'status-dot';
                    text.textContent = data.info;
                    if (data.models && data.models.length > 0) {
                        select.innerHTML = '';
                        data.models.forEach(m => {
                            const opt = document.createElement('option');
                            opt.value = m;
                            opt.textContent = m;
                            select.appendChild(opt);
                        });
                    }
                } else {
                    dot.className = 'status-dot offline';
                    text.textContent = 'LLM оффлайн';
                }
            } catch (e) {
                document.getElementById('aiDot').className = 'status-dot offline';
                document.getElementById('aiStatusText').textContent = 'Сервер недоступен';
            }
        }

        let chatHistory = [];
        let pendingPatches = [];
        let currentChatAbortController = null;

        function stopChatMessage() {
            if (currentChatAbortController) {
                currentChatAbortController.abort();
                currentChatAbortController = null;
            }
            const sendBtn = document.getElementById('sendChatBtn');
            const stopBtn = document.getElementById('stopChatBtn');
            if (sendBtn) sendBtn.style.display = 'block';
            if (stopBtn) stopBtn.style.display = 'none';
            showToast('⏹ Запрос к нейросети остановлен');
        }

        function escapeHtml(str) {
            if (!str) return '';
            return str
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#039;');
        }

        function insertQuickPrompt(promptText) {
            const input = document.getElementById('chatInput');
            input.value = promptText;
            input.focus();
        }

        function renderConfirmationCard(patchId, searchStr, replaceStr, status = 'pending') {
            const escapedSearch = escapeHtml(searchStr);
            const escapedReplace = escapeHtml(replaceStr);

            let actionHtml = '';
            if (status === 'applied') {
                actionHtml = `<div class="patch-status-badge patch-status-applied">✅ Замена подтверждена и успешно внесена в текст книги!</div>`;
            } else if (status === 'rejected') {
                actionHtml = `<div class="patch-status-badge patch-status-rejected">❌ Замена отклонена пользователем. Текст не изменен.</div>`;
            } else {
                actionHtml = `
                    <div class="patch-confirm-bar" id="patch-bar-${patchId}">
                        <div class="patch-confirm-prompt">⚠️ Вы подтверждаете замену в тексте книги?</div>
                        <div class="patch-buttons-row">
                            <button class="btn-confirm-patch" onclick="confirmPatch('${patchId}')">
                                ✓ Подтвердить и заменить в тексте
                            </button>
                            <button class="btn-reject-patch" onclick="rejectPatch('${patchId}')">
                                ✕ Отклонить
                            </button>
                        </div>
                    </div>`;
            }

            return `
                <div class="patch-box" id="patch-card-${patchId}">
                    <div class="patch-header">
                        <span>❓</span>
                        <span>Требуется подтверждение замены в тексте книги</span>
                    </div>
                    <div class="patch-label">🔍 Было (старый фрагмент в книге):</div>
                    <pre class="patch-diff-del">- ${escapedSearch}</pre>
                    <div class="patch-label">✏️ Станет (новый фрагмент):</div>
                    <pre class="patch-diff-add">+ ${escapedReplace}</pre>
                    <div id="patch-action-slot-${patchId}">
                        ${actionHtml}
                    </div>
                </div>`;
        }

        async function confirmPatch(patchId) {
            const patch = pendingPatches.find(p => p.id === patchId);
            if (!patch || patch.status !== 'pending') return false;

            const slot = document.getElementById(`patch-action-slot-${patchId}`);
            if (slot) {
                slot.innerHTML = `<div style="color: var(--accent); font-size: 12px; margin-top: 8px;">⏳ Применяю замену к тексту книги...</div>`;
            }

            const ok = await applyPatchDirectly(patch.search, patch.replace, false);
            if (ok) {
                patch.status = 'applied';
                if (slot) {
                    slot.innerHTML = `<div class="patch-status-badge patch-status-applied">✅ Замена подтверждена и успешно внесена в текст книги!</div>`;
                }
                showToast('⚡ Замена успешно внесена в текст книги!');
                await loadBook();

                const autoCompile = document.getElementById('autoCompileToggle').checked;
                if (autoCompile) {
                    showToast('⚡ Авто-компиляция PDF в фоне...', false);
                    await compilePdf();
                }
                return true;
            } else {
                if (slot) {
                    slot.innerHTML = `
                        <div class="patch-status-badge patch-status-rejected">❌ Не удалось сопоставить фрагмент в тексте</div>
                        <div class="patch-buttons-row" style="margin-top: 6px;">
                            <button class="btn-confirm-patch" onclick="confirmPatch('${patchId}')">🔄 Повторить попытку</button>
                            <button class="btn-reject-patch" onclick="rejectPatch('${patchId}')">✕ Отклонить</button>
                        </div>`;
                }
                return false;
            }
        }

        function rejectPatch(patchId) {
            const patch = pendingPatches.find(p => p.id === patchId);
            if (!patch || patch.status !== 'pending') return;

            patch.status = 'rejected';
            const slot = document.getElementById(`patch-action-slot-${patchId}`);
            if (slot) {
                slot.innerHTML = `<div class="patch-status-badge patch-status-rejected">❌ Замена отклонена пользователем. Текст не изменен.</div>`;
            }
            showToast('Замена отклонена');
        }

        function formatReply(text, autoApply = false) {
            let processedText = text;
            const foundPatches = [];

            // 1. Полноформатный блок замены
            const pRegex1 = /```(?:replace|diff|patch)?\s*[\r\n]+<<<SEARCH\s*[\r\n]+([\s\S]*?)===([\s\S]*?)>>>\s*[\r\n]*```/g;
            let m;
            while ((m = pRegex1.exec(text)) !== null) {
                const s = m[1].trim();
                const r = m[2].trim();
                const pId = 'patch_' + Date.now() + '_' + Math.floor(Math.random() * 10000);
                foundPatches.push({ match: m[0], id: pId, search: s, replace: r });
            }

            // 2. Блок без внешних тройных кавычек
            if (foundPatches.length === 0) {
                const pRegex2 = /<<<SEARCH\s*[\r\n]+([\s\S]*?)===([\s\S]*?)>>>/g;
                while ((m = pRegex2.exec(text)) !== null) {
                    const s = m[1].trim();
                    const r = m[2].trim();
                    const pId = 'patch_' + Date.now() + '_' + Math.floor(Math.random() * 10000);
                    foundPatches.push({ match: m[0], id: pId, search: s, replace: r });
                }
            }

            // Заменяем блоки замены на плейсхолдеры
            for (const item of foundPatches) {
                pendingPatches.push({
                    id: item.id,
                    search: item.search,
                    replace: item.replace,
                    status: autoApply ? 'applied' : 'pending'
                });
                processedText = processedText.replace(item.match, `___PATCH_CARD_${item.id}___`);
            }

            // Экранируем HTML в обычном тексте
            let html = escapeHtml(processedText);
            html = html.replace(/\n/g, '<br>');

            // Вставляем карточки подтверждения вместо плейсхолдеров
            for (const item of foundPatches) {
                const cardHtml = renderConfirmationCard(item.id, item.search, item.replace, autoApply ? 'applied' : 'pending');
                html = html.replace(`___PATCH_CARD_${item.id}___`, cardHtml);
            }

            return html;
        }

        async function sendChatMessage() {
            const input = document.getElementById('chatInput');
            const q = input.value.trim();
            if (!q) return;
            input.value = '';

            const msgs = document.getElementById('chatMessages');

            // 1. Проверяем, есть ли ожидающие подтверждения замены
            const activePending = pendingPatches.filter(p => p.status === 'pending');
            if (activePending.length > 0) {
                const isAffirmative = /^(да|подтверждаю|примени|применяй|замени|заменяй|ок|хорошо|согласен|давай|вноси|вноси правку|yes|y|\+)$/i.test(q);
                const isNegative = /^(нет|отмена|не надо|не заменяй|отклонить|отклоняю|no|n|\-)$/i.test(q);

                if (isAffirmative) {
                    const userDiv = document.createElement('div');
                    userDiv.className = 'chat-msg user';
                    userDiv.textContent = q;
                    msgs.appendChild(userDiv);

                    for (const p of activePending) {
                        await confirmPatch(p.id);
                    }

                    const aiDiv = document.createElement('div');
                    aiDiv.className = 'chat-msg ai';
                    aiDiv.innerHTML = `✅ <b>Замена подтверждена и успешно внесена в текст книги!</b><br>Файл книги и редактор обновлены автоматически.`;
                    msgs.appendChild(aiDiv);
                    msgs.scrollTop = msgs.scrollHeight;

                    chatHistory.push({role: 'user', content: q});
                    chatHistory.push({role: 'assistant', content: 'Замена подтверждена и успешно внесена в текст книги.'});
                    return;
                } else if (isNegative) {
                    const userDiv = document.createElement('div');
                    userDiv.className = 'chat-msg user';
                    userDiv.textContent = q;
                    msgs.appendChild(userDiv);

                    for (const p of activePending) {
                        rejectPatch(p.id);
                    }

                    const aiDiv = document.createElement('div');
                    aiDiv.className = 'chat-msg ai';
                    aiDiv.innerHTML = `❌ <b>Замена отклонена.</b> Текст книги оставлен без изменений.`;
                    msgs.appendChild(aiDiv);
                    msgs.scrollTop = msgs.scrollHeight;

                    chatHistory.push({role: 'user', content: q});
                    chatHistory.push({role: 'assistant', content: 'Замена отклонена пользователем.'});
                    return;
                }
            }

            // Обычное сообщение пользователя
            const userDiv = document.createElement('div');
            userDiv.className = 'chat-msg user';
            userDiv.textContent = q;
            msgs.appendChild(userDiv);
            msgs.scrollTop = msgs.scrollHeight;

            chatHistory.push({role: 'user', content: q});

            // Контейнер ответа AI
            const aiDiv = document.createElement('div');
            aiDiv.className = 'chat-msg ai';
            aiDiv.innerHTML = '<span style="color: var(--accent);">Думаю и анализирую книгу...</span>';
            msgs.appendChild(aiDiv);
            msgs.scrollTop = msgs.scrollHeight;

            const model = document.getElementById('modelSelect').value;
            const requireConfirm = document.getElementById('requireConfirmToggle').checked;

            currentChatAbortController = new AbortController();
            const sendBtn = document.getElementById('sendChatBtn');
            const stopBtn = document.getElementById('stopChatBtn');
            if (sendBtn) sendBtn.style.display = 'none';
            if (stopBtn) stopBtn.style.display = 'block';

            try {
                const resp = await fetch('/api/chat', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    signal: currentChatAbortController.signal,
                    body: JSON.stringify({
                        model: model,
                        messages: chatHistory
                    })
                });
                const res = await resp.json();
                if (res.ok) {
                    const autoCompile = document.getElementById('autoCompileToggle').checked;

                    // Если подтверждение отключено пользователем вручную, применяем сразу
                    let autoAppliedCount = 0;
                    if (!requireConfirm) {
                        const patchRegexRaw = /```(?:replace|diff|patch)?\s*[\r\n]+<<<SEARCH\s*[\r\n]+([\s\S]*?)===([\s\S]*?)>>>\s*[\r\n]*```/g;
                        let pMatch;
                        while ((pMatch = patchRegexRaw.exec(res.reply)) !== null) {
                            const s = pMatch[1].trim();
                            const r = pMatch[2].trim();
                            const applied = await applyPatchDirectly(s, r, true);
                            if (applied) autoAppliedCount++;
                        }
                    }

                    aiDiv.innerHTML = formatReply(res.reply, !requireConfirm && autoAppliedCount > 0);
                    chatHistory.push({role: 'assistant', content: res.reply});

                    if (!requireConfirm && autoAppliedCount > 0) {
                        showToast(`⚡ ИИ автоматически применил ${autoAppliedCount} правок к тексту!`);
                        await loadBook();
                        if (autoCompile) {
                            showToast('⚡ Авто-компиляция PDF в фоне...', false);
                            await compilePdf();
                        }
                    }
                } else {
                    aiDiv.textContent = 'Ошибка: ' + res.error;
                }
            } catch (e) {
                if (e.name === 'AbortError') {
                    aiDiv.innerHTML = '<span style="color: #e74c3c; font-weight: 500;">⏹ Генерация остановлена пользователем.</span>';
                } else {
                    aiDiv.textContent = 'Сбой отправки запроса к нейросети.';
                }
            } finally {
                currentChatAbortController = null;
                if (sendBtn) sendBtn.style.display = 'block';
                if (stopBtn) stopBtn.style.display = 'none';
            }
            msgs.scrollTop = msgs.scrollHeight;
        }

        async function applyPatchDirectly(searchStr, replaceStr, isSilent = false) {
            try {
                const resp = await fetch('/api/apply_patch', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({search: searchStr, replace: replaceStr})
                });
                const res = await resp.json();
                if (res.ok) {
                    if (!isSilent) {
                        showToast('Правка успешно применена к тексту книги!');
                        await loadBook();
                    }
                    return true;
                } else {
                    if (!isSilent) showToast('Не удалось найти совпадающий фрагмент в книге', true);
                    return false;
                }
            } catch (e) {
                if (!isSilent) showToast('Ошибка при применении патча', true);
                return false;
            }
        }

        // ==========================================
        // ПЕРЕКЛЮЧЕНИЕ ТЕМЫ ОФОРМЛЕНИЯ (СВЕТЛАЯ / ТЕМНАЯ)
        // ==========================================
        function initTheme() {
            const savedTheme = localStorage.getItem('ousterhout_theme') || 'light';
            setTheme(savedTheme, false);
        }

        function toggleTheme() {
            const isDark = document.body.classList.contains('dark-theme');
            setTheme(isDark ? 'light' : 'dark', true);
        }

        function setTheme(theme, showToastMsg = false) {
            const btn = document.getElementById('themeToggleBtn');
            if (theme === 'dark') {
                document.body.classList.add('dark-theme');
                if (btn) {
                    btn.innerHTML = '🌙 Тёмная';
                    btn.title = 'Переключить на светлую тему';
                }
                localStorage.setItem('ousterhout_theme', 'dark');
                if (showToastMsg) showToast('Включена тёмная тема');
            } else {
                document.body.classList.remove('dark-theme');
                if (btn) {
                    btn.innerHTML = '☀️ Светлая';
                    btn.title = 'Переключить на тёмную тему';
                }
                localStorage.setItem('ousterhout_theme', 'light');
                if (showToastMsg) showToast('Включена светлая тема (стиль Word)');
            }
        }

        window.onload = async () => {
            initTheme();
            await loadFiles();
            await loadBook();
            await updatePdfViewer();
            checkAiStatus();
            setInterval(checkAiStatus, 15000);
        };
    </script>
</body>
</html>
"""

class StudioRequestHandler(BaseHTTPRequestHandler):
    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            body = HTML_PAGE.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        elif path == "/api/status":
            connected, info, models = llm_client.check_connection()
            self._send_json({"connected": connected, "info": info, "models": models})
            return

        elif path == "/api/files":
            self._send_json({
                "files": list_editable_files(),
                "pdfs": list_pdf_files(),
                "active_file": active_md_file,
                "active_pdf": active_pdf_file
            })
            return

        elif path == "/api/pdf/info":
            qs = urllib.parse.parse_qs(parsed.query)
            target_pdf = qs.get('file', [active_pdf_file])[0]
            info = get_pdf_info(target_pdf)
            self._send_json(info)
            return

        elif path == "/api/pdf/images":
            self._send_json({"images": list_project_images(), "pdf": active_pdf_file})
            return

        elif path == "/api/book":
            qs = urllib.parse.parse_qs(parsed.query)
            target_file = qs.get('file', [active_md_file])[0]
            if target_file and target_file != active_md_file:
                set_active_md(target_file)
            text = engine.load_content()
            self._send_json({"text": text, "active_file": active_md_file})
            return

        elif path == "/api/pdf":
            qs = urllib.parse.parse_qs(parsed.query)
            target_pdf = qs.get('file', [active_pdf_file])[0]
            pdf_path = get_pdf_path(target_pdf)
            if os.path.exists(pdf_path):
                with open(pdf_path, 'rb') as f:
                    pdf_data = f.read()
                filename_header = os.path.basename(pdf_path)
                quoted_filename = urllib.parse.quote(filename_header)
                self.send_response(200)
                self.send_header('Content-Type', 'application/pdf')
                self.send_header('Content-Disposition', f"attachment; filename*=UTF-8''{quoted_filename}")
                self.send_header('Content-Length', str(len(pdf_data)))
                self.end_headers()
                self.wfile.write(pdf_data)
            else:
                self.send_error(404, "PDF not compiled yet")
            return

        elif path.startswith("/api/pdf/page/"):
            try:
                page_str = path.split("/api/pdf/page/")[1].split("?")[0]
                page_num = int(page_str)
                qs = urllib.parse.parse_qs(parsed.query)
                zoom = float(qs.get('zoom', [1.3])[0])
                target_pdf = qs.get('file', [active_pdf_file])[0]
                
                png_bytes = render_page(page_num, zoom=zoom, pdf_name=target_pdf)
                if png_bytes:
                    self.send_response(200)
                    self.send_header('Content-Type', 'image/png')
                    self.send_header('Content-Length', str(len(png_bytes)))
                    self.end_headers()
                    self.wfile.write(png_bytes)
                else:
                    self.send_error(404, "Page render failed")
            except Exception as e:
                self.send_error(500, str(e))
            return

        elif path.startswith("/images/") or path.startswith("/img/") or path.startswith("images/"):
            rel_path = path.lstrip("/")
            rel_path = urllib.parse.unquote(rel_path)
            clean_rel = os.path.normpath(rel_path)
            if clean_rel.startswith(".."):
                self.send_error(403, "Forbidden")
                return
            full_img_path = os.path.join(BASE_DIR, clean_rel)
            if not (os.path.exists(full_img_path) and os.path.isfile(full_img_path)):
                # Автоматически считываем картинки из активного PDF, если файла ещё нет
                extract_images_from_pdf()

            if os.path.exists(full_img_path) and os.path.isfile(full_img_path):
                mime, _ = mimetypes.guess_type(full_img_path)
                if not mime:
                    mime = 'image/jpeg' if full_img_path.lower().endswith(('.jpg', '.jpeg')) else 'image/png'
                with open(full_img_path, 'rb') as f:
                    img_bytes = f.read()
                self.send_response(200)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(img_bytes)))
                self.send_header('Cache-Control', 'public, max-age=86400')
                self.end_headers()
                self.wfile.write(img_bytes)
                return
            else:
                self.send_error(404, "Image Not Found")
                return

        elif any(path.lower().endswith(ext) for ext in ('.jpeg', '.jpg', '.png', '.webp', '.gif', '.svg')):
            fname = os.path.basename(urllib.parse.unquote(path))
            cand1 = os.path.join(BASE_DIR, "images", fname)
            cand2 = os.path.join(BASE_DIR, fname)
            chosen = cand1 if os.path.exists(cand1) else (cand2 if os.path.exists(cand2) else None)
            if chosen and os.path.isfile(chosen):
                mime, _ = mimetypes.guess_type(chosen)
                if not mime:
                    mime = 'image/jpeg' if chosen.lower().endswith(('.jpg', '.jpeg')) else 'image/png'
                with open(chosen, 'rb') as f:
                    img_bytes = f.read()
                self.send_response(200)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(img_bytes)))
                self.send_header('Cache-Control', 'public, max-age=86400')
                self.end_headers()
                self.wfile.write(img_bytes)
                return

        self.send_error(404, "Not Found")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length) if length > 0 else b'{}'
        try:
            payload = json.loads(body.decode('utf-8'))
        except Exception:
            payload = {}

        if path == "/api/book":
            new_text = payload.get("text", "")
            fname = payload.get("file", active_md_file)
            if fname and fname != active_md_file:
                set_active_md(fname)
            try:
                engine.save_content(new_text)
                self._send_json({"ok": True, "active_file": active_md_file})
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
            return

        elif path == "/api/files/select":
            target_type = payload.get("type", "md")
            filename = payload.get("file", "")
            if target_type == "md":
                ok, res = set_active_md(filename)
                if ok:
                    self._send_json({
                        "ok": True,
                        "active_file": active_md_file,
                        "active_pdf": active_pdf_file,
                        "text": engine.load_content()
                    })
                else:
                    self._send_json({"ok": False, "error": res})
            elif target_type == "pdf":
                ok, res = set_active_pdf(filename)
                if ok:
                    info = get_pdf_info(active_pdf_file)
                    self._send_json({
                        "ok": True,
                        "active_pdf": active_pdf_file,
                        "pages": info.get("pages", 0)
                    })
                else:
                    self._send_json({"ok": False, "error": res})
            return

        elif path == "/api/files/upload":
            filename = payload.get("name", "").strip()
            content = payload.get("content", "")
            if not filename:
                self._send_json({"ok": False, "error": "Имя файла не указано"})
                return
            filename = os.path.basename(filename)
            if not filename.lower().endswith(('.md', '.markdown', '.txt')):
                filename += ".md"
            file_path = os.path.join(BASE_DIR, filename)
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(content)
                set_active_md(filename)
                self._send_json({
                    "ok": True,
                    "active_file": active_md_file,
                    "active_pdf": active_pdf_file,
                    "text": engine.load_content(),
                    "message": f"Файл {filename} успешно загружен"
                })
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
            return

        elif path == "/api/files/new":
            filename = payload.get("name", "").strip()
            if not filename:
                self._send_json({"ok": False, "error": "Имя файла не указано"})
                return
            filename = os.path.basename(filename)
            if not filename.lower().endswith(('.md', '.markdown', '.txt')):
                filename += ".md"
            file_path = os.path.join(BASE_DIR, filename)
            try:
                if not os.path.exists(file_path):
                    doc_title = os.path.splitext(filename)[0].replace('_', ' ').title()
                    initial_content = f"# {doc_title}\n\nНачните редактирование документа здесь...\n"
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(initial_content)
                set_active_md(filename)
                self._send_json({
                    "ok": True,
                    "active_file": active_md_file,
                    "active_pdf": active_pdf_file,
                    "text": engine.load_content(),
                    "message": f"Файл {filename} создан"
                })
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
            return

        elif path == "/api/compile":
            target_md = payload.get("file", active_md_file)
            target_pdf = payload.get("pdf", None)
            success, msg, pages, out_pdf = compile_book_pdf(target_md, target_pdf)
            self._send_json({"ok": success, "message": msg, "pages": pages, "pdf_file": out_pdf})
            return

        elif path == "/api/pdf/extract":
            imgs = extract_images_from_pdf()
            self._send_json({"ok": True, "count": len(imgs), "images": imgs})
            return

        elif path == "/api/apply_patch":
            search_str = payload.get("search", "")
            replace_str = payload.get("replace", "")
            if search_str:
                applied, msg = engine.apply_single_patch(search_str, replace_str)
                self._send_json({"ok": applied, "message": msg})
            else:
                patch_block = payload.get("patch_block", "")
                applied, logs = engine.extract_and_apply_patches(patch_block)
                self._send_json({"ok": (applied > 0), "message": "\n".join(logs)})
            return

        elif path == "/api/chat":
            model = payload.get("model", "qwen2.5:3b")
            messages = payload.get("messages", [])
            try:
                # Отправляем в LLM
                reply = llm_client.stream_chat(model, messages)

                # Проверяем наличие блоков замены в ответе
                existing_patches = engine.extract_patches(reply)
                if not existing_patches:
                    # Если нейросеть не сформировала блок замены, но запрос пользователя был командой на замену
                    last_user_msg = ""
                    for m in reversed(messages):
                        if m.get("role") == "user":
                            last_user_msg = m.get("content", "").strip()
                            break

                    replace_patterns = [
                        r'(?:замени(?:ть|те)?|поменяй(?:те)?|исправь(?:те)?|сделай(?:те)? замену)\s+(?:в тексте\s+)?(?:слово\s+|фразу\s+|фрагмент\s+)?["\'«](.+?)["\'»]\s+на\s+["\'«](.+?)["\'»]',
                        r'(?:замени(?:ть|те)?|поменяй(?:те)?|исправь(?:те)?|сделай(?:те)? замену)\s+(?:в тексте\s+)?(?:слово\s+|фразу\s+|фрагмент\s+)?(\S+)\s+на\s+(\S+)'
                    ]
                    for pat in replace_patterns:
                        m_match = re.search(pat, last_user_msg, re.IGNORECASE)
                        if m_match:
                            s_term = m_match.group(1).strip()
                            r_term = m_match.group(2).strip()
                            content = engine.load_content()
                            if s_term in content or s_term.lower() in content.lower():
                                if s_term not in content:
                                    idx = content.lower().find(s_term.lower())
                                    if idx != -1:
                                        s_term = content[idx : idx + len(s_term)]
                                patch_block = (
                                    f"\n\n```replace\n<<<SEARCH\n{s_term}\n===\n{r_term}\n>>>\n```\n\n"
                                    f"Вы подтверждаете замену «{s_term}» на «{r_term}» в тексте книги? "
                                    f"(Нажмите кнопку «Подтвердить и заменить» ниже или ответьте «Да» / «Подтверждаю»)"
                                )
                                reply = reply + patch_block
                                break

                self._send_json({"ok": True, "reply": reply})
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
            return

        self.send_error(404, "Not Found")

def run_server():
    server_address = (HOST, PORT)
    httpd = HTTPServer(server_address, StudioRequestHandler)
    print(f"=================================================")
    print(f"  Ousterhout Book Studio Web Server")
    print(f"  Доступно по адресу: http://localhost:{PORT}")
    print(f"  Внешний доступ:     http://{HOST}:{PORT}")
    print(f"=================================================")
    httpd.serve_forever()

if __name__ == "__main__":
    run_server()
