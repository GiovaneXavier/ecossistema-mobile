# -*- coding: utf-8 -*-
"""
Consolida ARCHITECTURE.md, INTEGRATION_GUIDE.md e BUILD_CICD.md em um unico
documento Word corporativo: Especificacao_Credencial_Digital.docx

- Capa com titulo, data e classificacao interna
- Rodape centralizado de confidencialidade em TODAS as paginas
- Sumario (campo TOC do Word, auto-atualizavel)
- Estilos: Calibri (texto) / Consolas (codigo), H1/H2/H3, tabelas e
  blocos de codigo formatados
"""
import os
import re
import sys
from datetime import datetime

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

# ------------------------------------------------------------------ constantes
ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "Especificacao_Credencial_Digital.docx")

BODY_FONT = "Calibri"
CODE_FONT = "Consolas"
ACCENT = RGBColor(0x14, 0x28, 0xA0)        # azul Samsung
DARK = RGBColor(0x33, 0x33, 0x33)
GREY = RGBColor(0x80, 0x80, 0x80)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
CODE_CLR = RGBColor(0xA1, 0x1C, 0x4A)
HEADER_FILL = "1428A0"
CODE_FILL = "F4F4F4"
CENTER = WD_ALIGN_PARAGRAPH.CENTER

CHAPTERS = [
    ("Capitulo 1 - Arquitetura do Ecossistema", "ARCHITECTURE.md"),
    ("Capitulo 2 - Guia de Integracao e Contratos", "INTEGRATION_GUIDE.md"),
    ("Capitulo 3 - Pipeline de Build e CI/CD", "BUILD_CICD.md"),
]

MESES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]

INLINE_RE = re.compile(
    r'(\*\*.+?\*\*)'                 # 1: negrito
    r'|(`[^`]+?`)'                   # 2: codigo inline
    r'|(\[[^\]]+?\]\([^)]*?\))'      # 3: link
    r'|(\*[^*\n]+?\*)'               # 4: italico
)


# ------------------------------------------------------------------ low-level XML helpers
def _shd(fill):
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill)
    return shd


def shade_cell(cell, fill):
    cell._tc.get_or_add_tcPr().append(_shd(fill))


def shade_paragraph(p, fill):
    p._p.get_or_add_pPr().append(_shd(fill))


def box_paragraph(p, color='CCCCCC', sz=4):
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    for edge in ('top', 'left', 'bottom', 'right'):
        e = OxmlElement('w:' + edge)
        e.set(qn('w:val'), 'single')
        e.set(qn('w:sz'), str(sz))
        e.set(qn('w:space'), '6')
        e.set(qn('w:color'), color)
        pBdr.append(e)
    pPr.append(pBdr)


# ------------------------------------------------------------------ inline runs
def _run(paragraph, text, bold, italic, color, size, font, code=False):
    if text == '':
        return
    run = paragraph.add_run(text)
    run.bold = bold
    run.italic = italic
    run.font.name = font
    if size:
        run.font.size = size
    if code:
        run.font.color.rgb = CODE_CLR
    elif color is not None:
        run.font.color.rgb = color


def add_runs(paragraph, text, base_bold=False, base_italic=False,
             base_color=None, base_size=None, base_font=BODY_FONT):
    pos = 0
    for m in INLINE_RE.finditer(text):
        if m.start() > pos:
            _run(paragraph, text[pos:m.start()], base_bold, base_italic,
                 base_color, base_size, base_font)
        bold_t, code_t, link_t, ital_t = m.group(1), m.group(2), m.group(3), m.group(4)
        if bold_t is not None:
            _run(paragraph, bold_t[2:-2], True, base_italic, base_color, base_size, base_font)
        elif code_t is not None:
            _run(paragraph, code_t[1:-1], base_bold, base_italic, base_color, base_size, CODE_FONT, code=True)
        elif link_t is not None:
            mm = re.match(r'\[(.+?)\]\((.*?)\)', link_t)
            label = mm.group(1) if mm else link_t
            _run(paragraph, label, base_bold, base_italic, base_color, base_size, base_font)
        elif ital_t is not None:
            _run(paragraph, ital_t[1:-1], base_bold, True, base_color, base_size, base_font)
        pos = m.end()
    if pos < len(text):
        _run(paragraph, text[pos:], base_bold, base_italic, base_color, base_size, base_font)


# ------------------------------------------------------------------ block builders
def add_md_heading(doc, text, word_level):
    p = doc.add_heading(level=word_level)
    add_runs(p, text)
    return p


def add_paragraph_md(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(6)
    add_runs(p, text)
    return p


def add_blockquote(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.3)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    shade_paragraph(p, "EEF1FB")
    # barra lateral esquerda
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    left = OxmlElement('w:left')
    left.set(qn('w:val'), 'single')
    left.set(qn('w:sz'), '18')
    left.set(qn('w:space'), '8')
    left.set(qn('w:color'), HEADER_FILL)
    pBdr.append(left)
    pPr.append(pBdr)
    add_runs(p, text, base_italic=True, base_color=DARK)
    return p


def add_code_block(doc, code_lines):
    while code_lines and code_lines[-1].strip() == '':
        code_lines.pop()
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.left_indent = Inches(0.08)
    shade_paragraph(p, CODE_FILL)
    box_paragraph(p)
    for i, ln in enumerate(code_lines):
        run = p.add_run()
        run.font.name = CODE_FONT
        run.font.size = Pt(8.5)
        if i > 0:
            run.add_break()
        run.add_text(ln)
    return p


def add_bullet(doc, text, level):
    style = 'List Bullet 2' if level >= 1 else 'List Bullet'
    try:
        p = doc.add_paragraph(style=style)
    except KeyError:
        p = doc.add_paragraph(style='List Bullet')
    add_runs(p, text)
    return p


def add_number(doc, text, level):
    style = 'List Number 2' if level >= 1 else 'List Number'
    try:
        p = doc.add_paragraph(style=style)
    except KeyError:
        p = doc.add_paragraph(style='List Number')
    add_runs(p, text)
    return p


def add_check(doc, text, checked):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.3)
    p.paragraph_format.space_after = Pt(2)
    box = p.add_run(("☑  " if checked else "☐  "))
    box.font.name = BODY_FONT
    box.font.size = Pt(11)
    box.font.color.rgb = ACCENT if checked else DARK
    add_runs(p, text)
    return p


def split_row(line):
    line = line.strip()
    if line.startswith('|'):
        line = line[1:]
    if line.endswith('|'):
        line = line[:-1]
    cells = re.split(r'(?<!\\)\|', line)
    return [c.strip().replace('\\|', '|') for c in cells]


def is_sep_row(cells):
    return len(cells) > 0 and all(re.match(r'^:?-{2,}:?$', c.strip()) for c in cells if c.strip() != '') \
        and any(c.strip() for c in cells)


def add_table(doc, rows):
    header = rows[0]
    body = rows[1:]
    ncol = len(header)
    table = doc.add_table(rows=1, cols=ncol)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    hdr_cells = table.rows[0].cells
    for j in range(ncol):
        cell = hdr_cells[j]
        cell.text = ''
        shade_cell(cell, HEADER_FILL)
        add_runs(cell.paragraphs[0], header[j], base_bold=True,
                 base_color=WHITE, base_size=Pt(10))
    for row in body:
        cells = table.add_row().cells
        for j in range(ncol):
            txt = row[j] if j < len(row) else ''
            cell = cells[j]
            cell.text = ''
            add_runs(cell.paragraphs[0], txt, base_size=Pt(10))
    return table


# ------------------------------------------------------------------ markdown engine
def render_markdown(doc, text):
    lines = text.split('\n')
    n = len(lines)
    i = 0
    while i < n:
        raw = lines[i]
        stripped = raw.strip()

        # bloco de codigo
        if stripped.startswith('```'):
            code = []
            i += 1
            while i < n and not lines[i].strip().startswith('```'):
                code.append(lines[i])
                i += 1
            i += 1
            add_code_block(doc, code)
            continue

        # linha em branco
        if stripped == '':
            i += 1
            continue

        # cabecalho
        hm = re.match(r'^(#{1,6})\s+(.*)$', stripped)
        if hm:
            level = len(hm.group(1))
            htext = hm.group(2).strip()
            if level == 1:        # titulo do arquivo: substituido pelo titulo do capitulo
                i += 1
                continue
            add_md_heading(doc, htext, min(level, 4))
            i += 1
            continue

        # regua horizontal
        if re.match(r'^(-{3,}|\*{3,}|_{3,})$', stripped):
            i += 1
            continue

        # tabela
        if stripped.startswith('|'):
            buf = []
            while i < n and lines[i].strip().startswith('|'):
                buf.append(lines[i])
                i += 1
            rows = [split_row(r) for r in buf]
            rows = [r for r in rows if not is_sep_row(r)]
            if rows:
                add_table(doc, rows)
                doc.add_paragraph().paragraph_format.space_after = Pt(2)
            continue

        # blockquote
        if stripped.startswith('>'):
            q = []
            while i < n and lines[i].strip().startswith('>'):
                q.append(re.sub(r'^\s*>\s?', '', lines[i]).strip())
                i += 1
            add_blockquote(doc, ' '.join(x for x in q if x != ''))
            continue

        # checkbox
        m = re.match(r'^(\s*)[-*]\s+\[([ xX])\]\s+(.*)$', raw)
        if m:
            add_check(doc, m.group(3), m.group(2).lower() == 'x')
            i += 1
            continue

        # lista ordenada
        m = re.match(r'^(\s*)(\d+)\.\s+(.*)$', raw)
        if m:
            add_number(doc, m.group(3), len(m.group(1)) // 2)
            i += 1
            continue

        # lista nao ordenada
        m = re.match(r'^(\s*)[-*]\s+(.*)$', raw)
        if m:
            add_bullet(doc, m.group(2), len(m.group(1)) // 2)
            i += 1
            continue

        # paragrafo normal
        add_paragraph_md(doc, stripped)
        i += 1


# ------------------------------------------------------------------ documento
def configure_styles(doc):
    normal = doc.styles['Normal']
    normal.font.name = BODY_FONT
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(6)
    for lvl, sz in [(1, 18), (2, 14), (3, 12), (4, 11)]:
        st = doc.styles['Heading %d' % lvl]
        st.font.name = BODY_FONT
        st.font.size = Pt(sz)
        st.font.bold = True
        st.font.color.rgb = ACCENT
        st.paragraph_format.space_before = Pt(12 if lvl <= 2 else 8)
        st.paragraph_format.space_after = Pt(4)


def enable_update_fields(doc):
    try:
        settings = doc.settings.element
        upd = OxmlElement('w:updateFields')
        upd.set(qn('w:val'), 'true')
        settings.append(upd)
    except Exception:
        pass


def build_cover(doc):
    d = datetime.now()
    data_str = "%d de %s de %d" % (d.day, MESES[d.month - 1], d.year)

    for _ in range(3):
        doc.add_paragraph()

    p = doc.add_paragraph()
    p.alignment = CENTER
    r = p.add_run("DOCUMENTO INTERNO  -  CONFIDENCIAL")
    r.bold = True
    r.font.size = Pt(12)
    r.font.color.rgb = ACCENT

    doc.add_paragraph()

    p = doc.add_paragraph()
    p.alignment = CENTER
    r = p.add_run("Especificacao Tecnica e Guia de Integracao")
    r.bold = True
    r.font.size = Pt(26)
    r.font.color.rgb = ACCENT

    p = doc.add_paragraph()
    p.alignment = CENTER
    r = p.add_run("Ecossistema Credencial Digital")
    r.bold = True
    r.font.size = Pt(20)
    r.font.color.rgb = DARK

    for _ in range(6):
        doc.add_paragraph()

    for txt, bold, size, color in [
        ("Samsung Research Brazil (SRBR)", True, 13, DARK),
        ("Data: " + data_str, False, 12, DARK),
        ("Versao 1.0  -  Distribuicao interna", False, 11, GREY),
    ]:
        p = doc.add_paragraph()
        p.alignment = CENTER
        r = p.add_run(txt)
        r.bold = bold
        r.font.size = Pt(size)
        r.font.color.rgb = color


def add_toc(doc):
    title = doc.add_paragraph()
    r = title.add_run("Sumario")
    r.bold = True
    r.font.size = Pt(18)
    r.font.color.rgb = ACCENT
    title.paragraph_format.space_after = Pt(8)

    p = doc.add_paragraph()
    run = p.add_run()
    fld_begin = OxmlElement('w:fldChar')
    fld_begin.set(qn('w:fldCharType'), 'begin')
    instr = OxmlElement('w:instrText')
    instr.set(qn('xml:space'), 'preserve')
    instr.text = 'TOC \\o "1-3" \\h \\z \\u'
    fld_sep = OxmlElement('w:fldChar')
    fld_sep.set(qn('w:fldCharType'), 'separate')
    placeholder = OxmlElement('w:t')
    placeholder.text = "Sumario: clique aqui e pressione F9 (ou Atualizar Campo) no Word para gerar."
    fld_end = OxmlElement('w:fldChar')
    fld_end.set(qn('w:fldCharType'), 'end')
    r_el = run._r
    r_el.append(fld_begin)
    r_el.append(instr)
    r_el.append(fld_sep)
    r_el.append(placeholder)
    r_el.append(fld_end)


def set_footer(doc):
    for section in doc.sections:
        footer = section.footer
        footer.is_linked_to_previous = False
        p = footer.paragraphs[0]
        p.text = ''
        p.alignment = CENTER
        r = p.add_run("CONFIDENTIAL - Samsung Research Brazil (SRBR) - Internal Use Only")
        r.font.size = Pt(8)
        r.font.color.rgb = GREY


def read_md(fname):
    with open(os.path.join(ROOT, fname), 'r', encoding='utf-8') as f:
        return f.read()


def main():
    doc = Document()
    configure_styles(doc)
    enable_update_fields(doc)

    build_cover(doc)
    doc.add_page_break()

    add_toc(doc)
    doc.add_page_break()

    for idx, (title, fname) in enumerate(CHAPTERS):
        if idx > 0:
            doc.add_page_break()
        add_md_heading(doc, title, 1)
        render_markdown(doc, read_md(fname))

    set_footer(doc)
    doc.save(OUT)
    print("OK -> " + OUT)


if __name__ == "__main__":
    main()
