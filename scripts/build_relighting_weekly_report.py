"""Six effect-only cases from saved workbench outputs; no new inference."""
from pathlib import Path
import hashlib
import json
import sys
from io import BytesIO

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/reports/2026-11-20"
sys.path.insert(0, str(ROOT / "logs/weekly-relighting-20261120/python-packages"))

from docx import Document
from docx.shared import Mm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm

NAMES = {"ic_light": "IC-Light", "livelight": "LiveLight", "qwen_image_2_1": "Qwen Image 2.1"}
CASE_TITLES = ["右上方橙色光", "左上方蓝色光", "左下方紫色光", "人物 C · 夜景暖光背景", "人物 i3 · 晴天沙滩背景", "人物 i3 · 蓝紫霓虹背景"]
FONT = "Microsoft YaHei"


def font_run(run, size=10, bold=False, color="203548"):
    run.font.name = FONT
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT)
    run.font.size = Pt(size); run.bold = bold; run.font.color.rgb = RGBColor.from_string(color)


def paragraph(parent, text, size=10, bold=False, center=False, after=5):
    p = parent.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.1
    if center: p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font_run(p.add_run(text), size, bold)
    return p


def image_size(path, max_width, max_height):
    with Image.open(path) as image: width, height = image.size
    factor = min(max_width / width, max_height / height)
    return width * factor, height * factor


def word_image(path):
    with Image.open(path) as image:
        if image.format in {"PNG", "JPEG"}: return str(path)
        # Word does not accept WebP; lossless container conversion preserves pixels.
        stream = BytesIO(); image.save(stream, format="PNG"); stream.seek(0)
        return stream


def image_table(doc, items, image_height, max_image_width):
    table = doc.add_table(rows=2, cols=len(items))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for column in table.columns: column.width = Mm(180 / len(items))
    for index, (label, path) in enumerate(items):
        for cell in (table.cell(0, index), table.cell(1, index)):
            cell.width = Mm(180 / len(items))
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = table.cell(0, index).paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(6)
        font_run(p.add_run(label), 10.5, True)
        p = table.cell(1, index).paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1
        width, height = image_size(path, max_image_width, image_height)
        p.add_run().add_picture(word_image(path), width=Mm(width), height=Mm(height))
    for row in table.rows:
        no_split = OxmlElement("w:cantSplit"); row._tr.get_or_add_trPr().append(no_split)
    paragraph(doc, "", 3, after=4)


def make_docx(cases):
    doc = Document(); section = doc.sections[0]
    section.page_width = Mm(210); section.page_height = Mm(297)
    section.top_margin = Mm(18); section.bottom_margin = Mm(16)
    section.left_margin = section.right_margin = Mm(15)
    section.header_distance = Mm(8); section.footer_distance = Mm(8)
    style = doc.styles["Normal"]
    style.font.name = FONT; style.font.size = Pt(10)
    style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT)
    header = section.header.paragraphs[0]
    font_run(header.add_run("重打光效果对比  |  2026-11-20"), 9, color="607080")
    footer = section.footer.paragraphs[0]; footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    font_run(footer.add_run("测平台已有生成结果  ·  "), 8, color="607080")
    field = OxmlElement("w:fldSimple"); field.set(qn("w:instr"), "PAGE"); footer._p.append(field)
    for index, case in enumerate(cases):
        if index: doc.add_page_break()
        light = index < 3
        paragraph(doc, "任务一｜灯光移动与颜色变化" if light else "任务二｜背景改变", 18, True, after=8)
        paragraph(doc, f"案例 {index % 3 + 1} / 3　{CASE_TITLES[index]}", 13, True, after=8)
        if light:
            paragraph(doc, "同一原图，分别展示三种不同光源位置与颜色的效果。", 9.5, after=8)
            image_table(doc, [("原图", case["source"])], 52, 65)
        else:
            image_table(doc, [("原图", case["source"]), ("目标背景", case["background"])], 52, 75)
        paragraph(doc, "生成效果", 11, True, after=6)
        image_table(doc, [(name, case["outputs"][method]["path"]) for method, name in NAMES.items()], 91, 57)
        if not light:
            paragraph(doc, "注：LiveLight 展示的是前景与目标背景预合成后，再进行重打光的结果。", 8.5, after=0)
    doc.core_properties.title = "重打光效果对比"
    doc.core_properties.subject = "IC-Light、LiveLight、Qwen Image 2.1；两类任务各三个案例"
    doc.core_properties.author = ""
    path = OUT / "重打光.docx"; doc.save(path)
    return path


def make_pdf(cases):
    """Companion visual proof using the same image sizes, captions and page order."""
    pdfmetrics.registerFont(TTFont("ReportCN", str(ROOT / "src/web/static/fonts/noto-sans-sc.ttf")))
    path = OUT / "重打光-预览.pdf"
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle("重打光效果对比")
    def text(value, x, y, size=10, centered=False, color="#203548"):
        pdf.setFillColor(color); pdf.setFont("ReportCN", size)
        (pdf.drawCentredString if centered else pdf.drawString)(x * mm, (297-y) * mm, value)
    def images(items, top, max_width, max_height):
        slot = 180 / len(items)
        for index, (label, path) in enumerate(items):
            center = 15 + slot * (index + .5)
            text(label, center, top, 10.5, True)
            width, height = image_size(path, max_width, max_height)
            pdf.drawImage(str(path), (center-width/2)*mm, (297-top-4-height)*mm, width=width*mm, height=height*mm)
    for index, case in enumerate(cases):
        light = index < 3
        text("重打光效果对比  |  2026-11-20", 15, 11, 9, color="#607080")
        text("任务一｜灯光移动与颜色变化" if light else "任务二｜背景改变", 15, 27, 18)
        text(f"案例 {index % 3 + 1} / 3　{CASE_TITLES[index]}", 15, 39, 13)
        if light:
            text("同一原图，分别展示三种不同光源位置与颜色的效果。", 15, 49, 9.5)
        inputs = [("原图", case["source"])] + ([] if light else [("目标背景", case["background"])])
        images(inputs, 61, 65 if light else 75, 52)
        text("生成效果", 15, 130, 11)
        images([(name, case["outputs"][method]["path"]) for method, name in NAMES.items()], 141, 57, 91)
        if not light:
            text("注：LiveLight 为前景与目标背景预合成后，再进行重打光的结果。", 15, 242, 8.5)
        text(f"测平台已有生成结果  ·  {index + 1} / 6", 152, 286, 8, color="#607080")
        pdf.showPage()
    pdf.save()
    return path


if __name__ == "__main__":
    cases = json.loads((OUT / "sources.json").read_text())
    assert len(cases) == 6
    manifest = []
    for index, case in enumerate(cases):
        paths = [case["source"], *[output["path"] for output in case["outputs"].values()]]
        if case["background"]: paths.append(case["background"])
        manifest.append({"case": case["case_id"], "title": CASE_TITLES[index], "files": [
            {"path": path, "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()} for path in paths]})
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(make_docx(cases))
    print(make_pdf(cases))
