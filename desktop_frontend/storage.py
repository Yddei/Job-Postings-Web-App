"""Local-only storage and first-page rendering for the desktop client."""
import os
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pypdfium2 as pdfium
from docx import Document
from lxml.etree import XMLSyntaxError
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "agents/private/master.sqlite3"
LIMIT = 20 * 1024 * 1024


class PreviewError(Exception):
    """Safe message for a failed local conversion."""


def office_path() -> str:
    for base in (ROOT / ".venv", Path(os.environ.get("ProgramFiles", "C:/Program Files"))):
        path = base / "LibreOffice/program/soffice.exe"
        if path.is_file():
            return str(path)
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if not binary:
        raise PreviewError("Install LibreOffice to create a local PDF preview.")
    return binary


def to_pdf(data: bytes) -> bytes:
    """Convert an isolated copy with a fresh, noninteractive LibreOffice profile."""
    try:
        with ZipFile(BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 5 * LIMIT:
                raise ValueError("Oversized Word package")
            if any(name.lower().endswith("vbaproject.bin") for name in archive.namelist()):
                raise ValueError("Macros are not supported")
        document = Document(BytesIO(data))
        for part in document.part.package.parts:
            for rel in part.rels.values():
                if rel.is_external and not rel.reltype.endswith("/hyperlink"):
                    raise PreviewError("Embed linked images and external files in the DOCX first.")
    except (BadZipFile, XMLSyntaxError, KeyError, RuntimeError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid DOCX") from exc
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        source = folder / "master.docx"
        source.write_bytes(data)
        try:
            result = subprocess.run(
                [office_path(), "-env:UserInstallation=" + (folder / "profile").as_uri(),
                 "--headless", "--norestore", "--convert-to", "pdf:writer_pdf_Export",
                 "--outdir", str(folder), str(source)],
                timeout=90, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as exc:
            raise PreviewError("PDF conversion timed out. Please retry.") from exc
        pdf = source.with_suffix(".pdf")
        if result.returncode or not pdf.is_file() or not 0 < pdf.stat().st_size <= 5 * LIMIT:
            raise PreviewError("LibreOffice could not create the PDF. Check the DOCX and retry.")
        return pdf.read_bytes()


def render(data: bytes, index: int = 0) -> QImage:
    with pdfium.PdfDocument(data) as document:
        page = document[index]
        scale = 2200 / max(page.get_size())
        bitmap = page.render(scale=scale, rev_byteorder=True)
        pixels = bytes(bitmap.buffer)
        image = QImage(pixels, bitmap.width, bitmap.height,
                       bitmap.stride, QImage.Format.Format_RGB888).copy()
        if image.isNull():
            raise ValueError("Invalid page")
        image.setText("pages", str(len(document)))
        return image


def master(database: Path, source: Path | None = None, index: int = 0) -> tuple[str, QImage]:
    """Keep legacy previews readable and replace both files in one transaction."""
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=5)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS master (
            id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, pdf BLOB NOT NULL, docx BLOB)""")
        if "docx" not in {col[1] for col in db.execute("PRAGMA table_info(master)")}:
            db.execute("ALTER TABLE master ADD COLUMN docx BLOB")
        if source is None:
            row = db.execute("SELECT name, pdf FROM master WHERE id=1").fetchone()
            return (row[0], render(row[1], index)) if row else ("", QImage())
        if source.suffix.lower() != ".docx":
            raise ValueError("Expected a Word document")
        with source.open("rb") as file:
            data = file.read(LIMIT + 1)
        if not data or len(data) > LIMIT:
            raise ValueError("Invalid size")
        pdf = to_pdf(data)
        image = render(pdf)
        db.execute("""INSERT INTO master (id, name, pdf, docx) VALUES (1, ?, ?, ?)
                      ON CONFLICT(id) DO UPDATE SET name=excluded.name, pdf=excluded.pdf,
                      docx=excluded.docx""", (source.name, pdf, data))
        return source.name, image


class MasterWorker(QThread):
    loaded = Signal(str, QImage)
    failed = Signal(str)

    def __init__(self, source: Path | None, database: Path, index: int = 0) -> None:
        super().__init__()
        self.source = source
        self.database = database
        self.index = index

    def run(self) -> None:
        try:
            self.loaded.emit(*master(self.database, self.source, self.index))
        except PreviewError as exc:
            self.failed.emit(str(exc))
        except (sqlite3.Error, OSError):
            self.failed.emit("Could not access the CV file or local database.")
        except (pdfium.PdfiumError, ValueError, IndexError, ArithmeticError, RuntimeError):
            self.failed.emit("Choose a readable, unlocked DOCX up to 20 MiB.")

CONTACTS = ("Full name", "Email", "Phone", "Location", "LinkedIn", "Website")


def profile(database: Path, values: dict[str, str] | None = None) -> dict[str, str]:
    """Only the desktop form and local Word exporter use this table."""
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS contact (field TEXT PRIMARY KEY, value TEXT NOT NULL)")
        if values is not None:
            db.executemany("INSERT OR REPLACE INTO contact VALUES (?, ?)",
                           [(key, values.get(key, "").strip()) for key in CONTACTS])
        return dict(db.execute("SELECT field, value FROM contact"))


def master_text(database: Path) -> dict:
    import hashlib

    with closing(sqlite3.connect(database, timeout=5)) as db:
        row = db.execute("SELECT pdf FROM master WHERE id=1").fetchone()
    if not row:
        raise ValueError("Missing PDF")
    lines = []
    with pdfium.PdfDocument(row[0]) as pdf:
        for page in pdf:
            with closing(page.get_textpage()) as text:
                body = text.get_text_bounded()
            if not body.strip():
                raise ValueError("Unreadable PDF page")
            lines.extend(line.strip() for line in body.splitlines() if line.strip())
    return {"master_revision": hashlib.sha256(row[0]).hexdigest(),
            "paragraphs": {f"p{i:03}": line for i, line in enumerate(lines)}}

