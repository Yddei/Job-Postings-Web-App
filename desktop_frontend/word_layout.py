"""Local Word layout for reviewed CV blocks."""
import re
from pathlib import Path
from urllib.parse import urlsplit

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Mm, Pt, RGBColor

ACCENT = "136358"
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
YEAR = r"(?:19|20)\d{2}"
DATE = rf"(?:(?:\d{{1,2}}\s+)?{MONTH}\.?[, ]+{YEAR}|(?:0?[1-9]|1[0-2])[/.-]{YEAR}|{YEAR})"
PERIOD = re.compile(rf"(?<!\w){DATE}(?:\s*(?:[-–—]|to)\s*(?:{DATE}|Present|Current|Ongoing|Now))?(?!\w)", re.I)


def output_path(folder: Path, name: str, company: str, title: str) -> Path:
    parts = []
    for value in (name, company, title):
        clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', value)
        parts.append(" ".join(clean.split())[:55].strip(" ."))
    stem = " ".join(filter(None, parts)) or "CV"
    if re.match(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", stem, re.I):
        stem = "_" + stem
    target = folder / (stem + ".docx")
    number = 2
    while target.exists():
        target = folder / f"{stem} ({number}).docx"
        number += 1
    return target


def add_profile(paragraph, label: str, value: str) -> None:
    """Only use branded labels for the matching profile host."""
    value = value.strip()
    if re.fullmatch(r"@?[A-Za-z0-9_-]+", value):
        base = "github.com/" if label == "GitHub" else "www.linkedin.com/in/"
        value = base + value.lstrip("@")
    url = value if "://" in value else "https://" + value
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        valid = (parsed.scheme in ("https", "http") and "." in host and not parsed.username
                 and not parsed.password and not parsed.port and not re.search(r"[\s\\]", url))
    except ValueError:
        valid = False
    if not valid:
        paragraph.add_run(value)
        return
    domain = label.lower() + ".com"
    display = label if host == domain or host.endswith("." + domain) else value
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True))
    run = paragraph.add_run(display)
    run.underline = True
    run.font.color.rgb = RGBColor.from_string(ACCENT)
    link.append(run._r)
    paragraph._p.append(link)


def split_period(text: str) -> tuple[str, str]:
    """Move only standalone or edge dates, preserving dates in prose."""
    for match in PERIOD.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        if before and before[-1] not in " \t([|,–—-":
            continue
        if after and after[0] not in " \t)]|,–—-":
            continue
        left = before.rstrip(" \t([|,–—-")
        right = after.lstrip(" \t)]|,–—-")
        if not left or not right:
            return left or right, match.group()
    return text, ""


def section_heading(doc, text: str) -> None:
    heading = doc.add_heading(text, level=1)
    heading.runs[0].font.color.rgb = RGBColor.from_string(ACCENT)
    heading.paragraph_format.space_before = Pt(7)
    heading.paragraph_format.space_after = Pt(3)
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in {"val": "single", "sz": "6", "space": "2", "color": ACCENT}.items():
        bottom.set(qn("w:" + key), value)
    borders.append(bottom)
    heading._p.get_or_add_pPr().insert_element_before(borders, "w:spacing", "w:ind")


def build_document(contacts: dict, blocks: list):
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(14)
    section.top_margin = section.bottom_margin = Mm(17)
    width = section.page_width - section.left_margin - section.right_margin
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(2)
    normal.paragraph_format.line_spacing = 1.05
    if contacts.get("Full name"):
        title = doc.add_heading(contacts["Full name"], level=0)
        title.paragraph_format.space_after = Pt(3)
    details = [contacts[k] for k in ("Email", "Phone", "Location") if contacts.get(k)]
    profiles = [("LinkedIn", contacts.get("LinkedIn")), ("GitHub", contacts.get("Website"))]
    if details or any(value for _, value in profiles):
        contact = doc.add_paragraph("   |   ".join(details))
        for label, value in profiles:
            if value:
                if contact.text:
                    contact.add_run("   |   ")
                add_profile(contact, label, value)

    previous = None
    for block in blocks:
        text = block.text.strip()
        if block.kind == "heading":
            section_heading(doc, text)
            previous = None
            continue
        if block.kind == "bullet":
            doc.add_paragraph(text, style="List Bullet")
            previous = None
            continue
        bold = block.kind == "subheading"
        body, date = split_period(text) if bold or PERIOD.fullmatch(text) else (text, "")
        if not body and previous is not None:
            paragraph = previous
        else:
            paragraph = doc.add_paragraph()
            if body:
                paragraph.add_run(body).bold = bold
            if bold:
                paragraph.paragraph_format.keep_with_next = True
                paragraph.paragraph_format.space_after = Pt(1)
        if date:
            paragraph.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
            paragraph.add_run("\t" + date).bold = False
        previous = paragraph if bold and not date else None
    return doc
