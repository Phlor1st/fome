"""Собирает docs/*.docx из docs/src/*.md через pandoc.

Нужны pandoc и python-docx (только для оформления шаблона):
    uv run --no-project --with python-docx python docs/build_docs.py

Формулы в Markdown пишутся в LaTeX — pandoc превращает их в формулы Word.
"""

import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

DOCS = Path(__file__).resolve().parent
SOURCES = {
    "manual.md": "Руководство пользователя.docx",
    "validation.md": "Проверка расчёта.docx",
}

FONT = "Calibri"
DARK = RGBColor(0x1F, 0x2A, 0x44)
GRAY = RGBColor(0x55, 0x5B, 0x66)


def set_font(style, name=FONT, size=None, bold=None, italic=None, color=None):
    style.font.name = name
    rpr = style.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), name)
    for theme_attr in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
        fonts.attrib.pop(qn(theme_attr), None)
    if size is not None:
        style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold
    if italic is not None:
        style.font.italic = italic
    if color is not None:
        style.font.color.rgb = color


def get_style(document, name, kind=WD_STYLE_TYPE.PARAGRAPH):
    try:
        return document.styles[name]
    except KeyError:
        return document.styles.add_style(name, kind)


# Порядок дочерних элементов задан схемой OOXML; Word не открывает файл с нарушенным порядком
TBL_PR_ORDER = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize", "tblStyleColBandSize",
                "tblW", "jc", "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout", "tblCellMar",
                "tblLook", "tblCaption", "tblDescription"]
P_PR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
              "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
              "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
              "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc",
              "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle",
              "rPr", "sectPr", "pPrChange"]


def insert_ordered(parent, element, order):
    """Вставляет element в parent на место, положенное по схеме."""
    name = element.tag.split("}")[1]
    for old in parent.findall(qn(f"w:{name}")):
        parent.remove(old)
    later = set(order[order.index(name) + 1:])
    for index, child in enumerate(parent):
        if child.tag.split("}")[1] in later:
            parent.insert(index, element)
            return
    parent.append(element)


def table_borders(style):
    """Тонкие серые линии у таблиц pandoc (стиль «Table») и жирная шапка."""
    tbl_pr = style.element.find(qn("w:tblPr"))
    if tbl_pr is None:
        tbl_pr = OxmlElement("w:tblPr")
        style.element.append(tbl_pr)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:color"), "A6ADB8")
        borders.append(element)
    insert_ordered(tbl_pr, borders, TBL_PR_ORDER)
    margins = OxmlElement("w:tblCellMar")
    for edge, width in (("left", "80"), ("right", "80")):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:w"), width)
        element.set(qn("w:type"), "dxa")
        margins.append(element)
    insert_ordered(tbl_pr, margins, TBL_PR_ORDER)

    for old in style.element.findall(qn("w:tblStylePr")):
        style.element.remove(old)
    first_row = OxmlElement("w:tblStylePr")
    first_row.set(qn("w:type"), "firstRow")
    rpr = OxmlElement("w:rPr")
    rpr.append(OxmlElement("w:b"))
    first_row.append(rpr)
    tcpr = OxmlElement("w:tcPr")
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), "E8ECF2")
    tcpr.append(shading)
    first_row.append(tcpr)
    style.element.append(first_row)


def build_reference(path):
    default = subprocess.run(
        ["pandoc", "-o", str(path), "--print-default-data-file", "reference.docx"], check=True
    )
    document = Document(path)
    for section in document.sections:
        section.page_width, section.page_height = Cm(21.0), Cm(29.7)
        section.left_margin = section.right_margin = Cm(2.0)
        section.top_margin = section.bottom_margin = Cm(2.0)
        section.header_distance = section.footer_distance = Cm(1.25)
        section.gutter = Cm(0)

    for name in ("Normal", "Body Text", "First Paragraph", "Compact"):
        style = get_style(document, name)
        set_font(style, size=11)
        style.paragraph_format.space_after = Pt(4 if name == "Compact" else 6)
        style.paragraph_format.line_spacing = 1.1

    for name, size, before in (("Heading 1", 16, 16), ("Heading 2", 13, 12), ("Heading 3", 11.5, 10)):
        style = get_style(document, name)
        set_font(style, size=size, bold=True, color=DARK)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.keep_with_next = True

    title = get_style(document, "Title")
    set_font(title, size=22, bold=True, color=DARK)
    title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    title.paragraph_format.space_after = Pt(2)
    subtitle = get_style(document, "Subtitle")
    set_font(subtitle, size=12, bold=False, italic=False, color=GRAY)
    subtitle.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    subtitle.paragraph_format.space_after = Pt(14)

    for name in ("Image Caption", "Table Caption", "Caption"):
        style = get_style(document, name)
        set_font(style, size=9.5, italic=True, color=GRAY)
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style.paragraph_format.space_after = Pt(10)
    for name in ("Captioned Figure", "Figure"):
        style = get_style(document, name)
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(6)

    code = get_style(document, "Source Code")
    set_font(code, name="Consolas", size=9.5)
    code.paragraph_format.space_after = Pt(6)
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), "F2F4F7")
    insert_ordered(code.element.get_or_add_pPr(), shading, P_PR_ORDER)
    set_font(get_style(document, "Verbatim Char", WD_STYLE_TYPE.CHARACTER), name="Consolas", size=10)

    table_borders(get_style(document, "Table", WD_STYLE_TYPE.TABLE))
    document.save(path)
    return default


def keep_tables_together(path):
    """Таблица не рвётся между страницами и не отрывается от строки «…:» над ней."""
    document = Document(path)
    for table in document.tables:
        rows = table.rows
        for index, row in enumerate(rows):
            tr_pr = row._tr.get_or_add_trPr()
            if tr_pr.find(qn("w:cantSplit")) is None:
                tr_pr.insert(0, OxmlElement("w:cantSplit"))
            if index < len(rows) - 1:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        paragraph.paragraph_format.keep_with_next = True
        previous = table._tbl.getprevious()
        if previous is not None and previous.tag == qn("w:p"):
            text = "".join(previous.itertext()).strip()
            if text.endswith(":"):
                p_pr = previous.find(qn("w:pPr"))
                if p_pr is None:
                    p_pr = OxmlElement("w:pPr")
                    previous.insert(0, p_pr)
                insert_ordered(p_pr, OxmlElement("w:keepNext"), P_PR_ORDER)
    document.save(path)


def main():
    with tempfile.TemporaryDirectory() as temp:
        reference = Path(temp) / "reference.docx"
        build_reference(reference)
        for source, target in SOURCES.items():
            out = DOCS / target
            subprocess.run(
                [
                    "pandoc", str(DOCS / "src" / source),
                    "-o", str(out),
                    "--reference-doc", str(reference),
                    "--resource-path", str(DOCS / "src"),
                ],
                check=True,
            )
            keep_tables_together(out)
            print(f"{out.name}: {out.stat().st_size // 1024} КБ")


if __name__ == "__main__":
    main()
