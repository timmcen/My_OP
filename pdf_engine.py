# -*- coding: utf-8 -*-
"""
pdf_engine.py - Компилятор Markdown в PDF на основе ReportLab и рендерер страниц через PyMuPDF.
"""

import os
import re
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Preformatted, PageBreak, KeepTogether, HRFlowable, Image as RLImage
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from PIL import Image as PILImage
import pymupdf

# Регистрация шрифтов с поддержкой кириллицы (кроссплатформенно: Windows, Linux/Docker, macOS)
FONT_CANDIDATES = {
    'Arial': [
        os.path.join(os.path.dirname(__file__), 'fonts', 'arial.ttf'),
        r'C:\Windows\Fonts\arial.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        '/System/Library/Fonts/Supplemental/Arial.ttf'
    ],
    'Arial-Bold': [
        os.path.join(os.path.dirname(__file__), 'fonts', 'arialbd.ttf'),
        r'C:\Windows\Fonts\arialbd.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
        '/System/Library/Fonts/Supplemental/Arial Bold.ttf'
    ],
    'Arial-Italic': [
        os.path.join(os.path.dirname(__file__), 'fonts', 'ariali.ttf'),
        r'C:\Windows\Fonts\ariali.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf',
        '/System/Library/Fonts/Supplemental/Arial Italic.ttf'
    ],
    'Arial-BoldItalic': [
        os.path.join(os.path.dirname(__file__), 'fonts', 'arialbi.ttf'),
        r'C:\Windows\Fonts\arialbi.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf',
        '/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf'
    ],
    'CourierNew': [
        os.path.join(os.path.dirname(__file__), 'fonts', 'cour.ttf'),
        r'C:\Windows\Fonts\cour.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',
        '/System/Library/Fonts/Supplemental/Courier New.ttf'
    ],
    'CourierNew-Bold': [
        os.path.join(os.path.dirname(__file__), 'fonts', 'courbd.ttf'),
        r'C:\Windows\Fonts\courbd.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf',
        '/System/Library/Fonts/Supplemental/Courier New Bold.ttf'
    ]
}

for name, candidates in FONT_CANDIDATES.items():
    for path in candidates:
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont(name, path))
                break
            except Exception:
                continue


def get_image_flowable(img_path, base_dir, max_width=480, max_height=320, is_formula=False):
    if '?' in img_path:
        img_path = img_path.split('?', 1)[0]
    if not os.path.isabs(img_path):
        img_path = os.path.join(base_dir, img_path)
    if not os.path.exists(img_path):
        return None
    try:
        with PILImage.open(img_path) as im:
            w, h = im.size
    except Exception:
        return None

    if is_formula:
        scale = 1.2
        return RLImage(img_path, width=w * scale, height=h * scale)

    ratio = min(max_width / w, max_height / h, 1.0)
    return RLImage(img_path, width=w * ratio, height=h * ratio)


def compile_markdown_to_pdf(md_path, pdf_path, on_progress=None):
    """
    Компилирует Markdown-файл в форматированный PDF.
    Возвращает (success: bool, message: str, page_count: int).
    """
    if not os.path.exists(md_path):
        return False, f"Исходный файл {md_path} не найден", 0

    base_dir = os.path.dirname(os.path.abspath(md_path))
    flag_icon_path = os.path.join(base_dir, 'images', 'page_37_img_1_xref101.jpeg')

    with open(md_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        leftMargin=54,
        rightMargin=54,
        bottomMargin=54,
        topMargin=54
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'DocTitle', parent=styles['Normal'],
        fontName='Arial-Bold', fontSize=24, leading=30,
        textColor=colors.HexColor('#1a1a1a'), alignment=1, spaceAfter=12
    )
    author_style = ParagraphStyle(
        'DocAuthor', parent=styles['Normal'],
        fontName='Arial-Italic', fontSize=13, leading=18,
        textColor=colors.HexColor('#444444'), alignment=1, spaceAfter=20
    )
    h1_style = ParagraphStyle(
        'H1', parent=styles['Normal'],
        fontName='Arial-Bold', fontSize=17, leading=22,
        textColor=colors.HexColor('#1b365d'), spaceBefore=18, spaceAfter=10, keepWithNext=True
    )
    h2_style = ParagraphStyle(
        'H2', parent=styles['Normal'],
        fontName='Arial-Bold', fontSize=13, leading=17,
        textColor=colors.HexColor('#2c3e50'), spaceBefore=14, spaceAfter=6, keepWithNext=True
    )
    h3_style = ParagraphStyle(
        'H3', parent=styles['Normal'],
        fontName='Arial-Bold', fontSize=11, leading=15,
        textColor=colors.HexColor('#34495e'), spaceBefore=10, spaceAfter=4, keepWithNext=True
    )
    body_style = ParagraphStyle(
        'Body', parent=styles['Normal'],
        fontName='Arial', fontSize=10, leading=14.5,
        textColor=colors.HexColor('#222222'), spaceAfter=7
    )
    bullet_style = ParagraphStyle(
        'Bullet', parent=body_style,
        leftIndent=15, bulletIndent=5, spaceAfter=4
    )
    caption_style = ParagraphStyle(
        'Caption', parent=styles['Normal'],
        fontName='Arial-Italic', fontSize=9, leading=13,
        textColor=colors.HexColor('#555555'), alignment=1, spaceBefore=4, spaceAfter=12
    )
    code_style = ParagraphStyle(
        'CodeStyle', parent=styles['Normal'],
        fontName='CourierNew', fontSize=8.5, leading=11,
        textColor=colors.HexColor('#111111')
    )
    quote_style = ParagraphStyle(
        'QuoteStyle', parent=body_style,
        fontName='Arial-Italic', textColor=colors.HexColor('#2c3e50'),
        leftIndent=18, rightIndent=18, spaceBefore=6, spaceAfter=6
    )
    table_header_style = ParagraphStyle(
        'TH', parent=styles['Normal'],
        fontName='Arial-Bold', fontSize=9, leading=12, textColor=colors.white
    )
    table_cell_style = ParagraphStyle(
        'TD', parent=styles['Normal'],
        fontName='Arial', fontSize=8.5, leading=11, textColor=colors.HexColor('#222222')
    )
    rf_title_style = ParagraphStyle(
        'RFTitle', parent=styles['Normal'],
        fontName='Arial-Bold', fontSize=11, leading=14, textColor=colors.HexColor('#b71c1c'), alignment=1
    )
    rf_text_style = ParagraphStyle(
        'RFText', parent=styles['Normal'],
        fontName='Arial', fontSize=9.5, leading=14, textColor=colors.HexColor('#222222')
    )

    story = []

    def clean_text(t):
        t = t.replace('&', '&amp;')
        t = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', t)
        t = re.sub(r'\*(.*?)\*', r'<i>\1</i>', t)
        t = re.sub(r'`(.*?)`', r'<font face="CourierNew" color="#8e24aa"><b>\1</b></font>', t)
        return t

    in_code_block = False
    code_lines = []
    in_table = False
    table_rows = []

    i = 0
    total_lines = len(lines)
    while i < total_lines:
        if on_progress and i % 50 == 0:
            on_progress(int((i / total_lines) * 80))

        line = lines[i].rstrip('\r\n')

        # Code block
        if line.startswith('```'):
            if in_code_block:
                in_code_block = False
                code_content = '\n'.join(code_lines)
                code_lines = []
                t_code = Table([[Preformatted(code_content, code_style)]], colWidths=[500])
                t_code.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f7f7f9')),
                    ('BOX', (0,0), (-1,-1), 1, colors.HexColor('#e1e4e8')),
                    ('PADDING', (0,0), (-1,-1), 6),
                ]))
                story.append(Spacer(1, 4))
                story.append(t_code)
                story.append(Spacer(1, 6))
            else:
                in_code_block = True
                code_lines = []
            i += 1
            continue

        if in_code_block:
            code_lines.append(line)
            i += 1
            continue

        # Table
        if line.startswith('|'):
            in_table = True
            cols = [c.strip() for c in line.split('|')[1:-1]]
            if not all(set(c).issubset({'-', ':', ' '}) for c in cols):
                table_rows.append(cols)
            i += 1
            continue
        elif in_table:
            in_table = False
            if table_rows:
                flowable_rows = []
                for r_idx, r in enumerate(table_rows):
                    row_cells = []
                    is_head = (r_idx == 0)
                    for cell in r:
                        st = table_header_style if is_head else table_cell_style
                        row_cells.append(Paragraph(clean_text(cell), st))
                    flowable_rows.append(row_cells)
                t_tab = Table(flowable_rows, colWidths=[120, 160, 220])
                t_tab.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1b365d')),
                    ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cccccc')),
                    ('VALIGN', (0,0), (-1,-1), 'TOP'),
                    ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f9f9f9')]),
                    ('PADDING', (0,0), (-1,-1), 5),
                ]))
                story.append(Spacer(1, 6))
                story.append(t_tab)
                story.append(Spacer(1, 8))
                table_rows = []

        if not line.strip():
            i += 1
            continue

        if line.strip() == '<!-- PAGEBREAK -->':
            story.append(PageBreak())
            i += 1
            continue

        if line.strip() in ['---', '***', '___']:
            story.append(Spacer(1, 6))
            story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor('#e0e0e0'), spaceAfter=8))
            i += 1
            continue

        # Images
        img_match = re.match(r'^!\[(.*?)\]\((.*?)\)$', line.strip())
        if img_match:
            alt = img_match.group(1)
            raw_src = img_match.group(2).strip()

            clean_src = raw_src
            custom_w = None
            align_val = 'CENTER'
            if '?' in raw_src:
                clean_src, q_str = raw_src.split('?', 1)
                for part in q_str.split('&'):
                    if '=' in part:
                        k, v = part.split('=', 1)
                        if k == 'w' and v.isdigit():
                            custom_w = int(v)
                        elif k == 'align':
                            v_clean = v.lower().strip()
                            if v_clean in ('left', 'center', 'right'):
                                align_val = v_clean.upper()

            is_formula = 'page_19_img_1' in clean_src or 'Формула' in alt
            is_cover = 'page_1_img_1' in clean_src or 'Обложка' in alt

            if custom_w:
                # Масштабируем по ширине с ограничением листа (макс 500pt на letter)
                calc_w = min(max(custom_w, 80), 500)
                flow_img = get_image_flowable(clean_src, base_dir, max_width=calc_w, max_height=int(calc_w * 1.5))
            elif is_cover:
                flow_img = get_image_flowable(clean_src, base_dir, max_width=320, max_height=420)
            elif is_formula:
                flow_img = get_image_flowable(clean_src, base_dir, is_formula=True)
            else:
                flow_img = get_image_flowable(clean_src, base_dir, max_width=460, max_height=260)

            if flow_img:
                t_img = Table([[flow_img]], colWidths=[500], hAlign=align_val)
                t_img.setStyle(TableStyle([
                    ('ALIGN', (0,0), (-1,-1), align_val),
                    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                    ('PADDING', (0,0), (-1,-1), 2),
                ]))
                story.append(Spacer(1, 6))
                story.append(t_img)
                if alt and not is_formula and not is_cover:
                    c_align = 0 if align_val == 'LEFT' else (2 if align_val == 'RIGHT' else 1)
                    c_style = ParagraphStyle(
                        f'DynamicImgCaption_{i}',
                        parent=caption_style,
                        alignment=c_align
                    )
                    story.append(Paragraph(clean_text(alt), c_style))
                else:
                    story.append(Spacer(1, 6))
            i += 1
            continue

        # Headings
        if line.startswith('# '):
            story.append(Paragraph(clean_text(line[2:]), title_style))
            i += 1
            continue
        if line.startswith('## '):
            story.append(Paragraph(clean_text(line[3:]), h1_style))
            i += 1
            continue
        if line.startswith('### '):
            story.append(Paragraph(clean_text(line[4:]), h2_style))
            i += 1
            continue
        if line.startswith('#### '):
            story.append(Paragraph(clean_text(line[5:]), h3_style))
            i += 1
            continue

        # Red Flags / Quotes
        if line.startswith('> '):
            q_lines = [line[2:]]
            while i + 1 < total_lines and lines[i+1].startswith('> '):
                i += 1
                q_lines.append(lines[i][2:])
            full_q = ' '.join(q_lines)

            is_redflag = 'Тревожный сигнал' in full_q or 'Red Flag' in full_q
            if is_redflag and os.path.exists(flag_icon_path):
                m_rf = re.search(r'Тревожный сигнал:\s*([^>*\n]+)', full_q)
                rf_title = f"Тревожный сигнал: {m_rf.group(1).strip()}" if m_rf else "Тревожный сигнал"
                rf_body = re.sub(r'^\s*🚩?\s*\*{0,2}Тревожный сигнал:[^\*]+\*{0,2}\s*', '', full_q)

                flag_img1 = RLImage(flag_icon_path, width=18, height=18)
                flag_img2 = RLImage(flag_icon_path, width=18, height=18)

                header_table = Table([[flag_img1, Paragraph(clean_text(rf_title), rf_title_style), flag_img2]], colWidths=[22, 434, 22])
                header_table.setStyle(TableStyle([
                    ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                    ('ALIGN', (0,0), (-1,-1), 'CENTER'),
                    ('PADDING', (0,0), (-1,-1), 0),
                ]))

                content_p = Paragraph(clean_text(rf_body), rf_text_style)
                box_table = Table([[header_table], [Spacer(1, 4)], [content_p]], colWidths=[490])
                box_table.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#fdf2f2')),
                    ('BOX', (0,0), (-1,-1), 1.2, colors.HexColor('#e53935')),
                    ('PADDING', (0,0), (-1,-1), 8),
                ]))
                story.append(Spacer(1, 8))
                story.append(box_table)
                story.append(Spacer(1, 8))
            else:
                p_q = Paragraph(clean_text(full_q), quote_style)
                t_q = Table([[p_q]], colWidths=[500])
                t_q.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f0f4f8')),
                    ('BOX', (0,0), (-1,-1), 1, colors.HexColor('#3498db')),
                    ('LEFTPADDING', (0,0), (-1,-1), 10),
                    ('RIGHTPADDING', (0,0), (-1,-1), 10),
                    ('TOPPADDING', (0,0), (-1,-1), 6),
                    ('BOTTOMPADDING', (0,0), (-1,-1), 6),
                ]))
                story.append(Spacer(1, 4))
                story.append(t_q)
                story.append(Spacer(1, 6))
            i += 1
            continue

        # Lists
        if line.strip().startswith(('- ', '* ')):
            bullet_text = line.strip()[2:]
            story.append(Paragraph('• ' + clean_text(bullet_text), bullet_style))
            i += 1
            continue

        m_num = re.match(r'^\s*(\d+)\.\s+(.*)', line)
        if m_num:
            num = m_num.group(1)
            text = m_num.group(2)
            story.append(Paragraph(f'<b>{num}.</b> {clean_text(text)}', bullet_style))
            i += 1
            continue

        story.append(Paragraph(clean_text(line), body_style))
        i += 1

    if in_table and table_rows:
        flowable_rows = []
        for r_idx, r in enumerate(table_rows):
            row_cells = []
            is_head = (r_idx == 0)
            for cell in r:
                st = table_header_style if is_head else table_cell_style
                row_cells.append(Paragraph(clean_text(cell), st))
            flowable_rows.append(row_cells)
        t_tab = Table(flowable_rows, colWidths=[120, 160, 220])
        t_tab.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1b365d')),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cccccc')),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f9f9f9')]),
            ('PADDING', (0,0), (-1,-1), 5),
        ]))
        story.append(t_tab)

    if on_progress:
        on_progress(85)

    try:
        doc.build(story)
        if on_progress:
            on_progress(95)
        
        # Подсчёт итоговых страниц через PyMuPDF
        p_doc = pymupdf.open(pdf_path)
        page_count = len(p_doc)
        p_doc.close()

        if on_progress:
            on_progress(100)
        return True, f"PDF успешно скомпилирован ({page_count} стр.)", page_count
    except Exception as e:
        return False, f"Ошибка при сборке PDF: {e}", 0


def render_pdf_page_image(pdf_path, page_num, dpi=120):
    """
    Рендерит страницу PDF в объект QImage или байты PNG для отображения в GUI.
    Возвращает (bytes_png, width, height).
    """
    if not os.path.exists(pdf_path):
        return None, 0, 0
    try:
        doc = pymupdf.open(pdf_path)
        if page_num < 1 or page_num > len(doc):
            doc.close()
            return None, 0, 0
        page = doc[page_num - 1]
        pix = page.get_pixmap(dpi=dpi)
        png_bytes = pix.tobytes("png")
        w, h = pix.width, pix.height
        doc.close()
        return png_bytes, w, h
    except Exception:
        return None, 0, 0
