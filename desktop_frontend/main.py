"""Desktop client for the local Job Post web server."""
import json
import sqlite3
import sys
from uuid import uuid4
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, QUrl, QUrlQuery, QTimer
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QApplication, QGridLayout, QMessageBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

if __package__:
    from .storage import DATABASE, ROOT, CONTACTS, MasterWorker, profile
    from .conversion import Conversion
else:
    from storage import DATABASE, ROOT, CONTACTS, MasterWorker, profile
    from conversion import Conversion

CENTER = Qt.AlignmentFlag.AlignCenter
MINT = "#b3f4d4"
DARK = "#10261e"
PATHS = {
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6",
    "location": "M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
    "arrow": "M4 12h16m-7-7 7 7-7 7",
    "upload": "M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",
    "file": "M5 2h9l5 5v15H5zM14 2v6h5M9 12h6M9 16h4",
}

STYLE = """
QWidget { background: transparent; color: #f6f6f7; font: 16px 'Segoe UI'; }
#window { background: #101113; }
#sidebar { background: #17191c; border-left: 1px solid #303338; }
#title { font-size: 44px; font-weight: 600; }
#bar { background: #202225; border: 1px solid #383b40; border-radius: 35px; }
#divider { background: #414348; }
#hint { color: #a4a8b0; }
#heading { font-size: 21px; font-weight: 600; }
#badge { background: #20332e; border-radius: 32px; }
QPushButton { background: #b3f4d4; color: #10261e; border: none;
              border-radius: 22px; font-size: 15px; font-weight: 600; }
#brand { font-size: 28px; font-weight: 600; }
#card, #article { background: #191b1e; border: 1px solid #303338; border-radius: 18px; }
#selected { background: #1c2c28; border: 1px solid #86c6af; border-radius: 18px; }
#company { color: #b3f4d4; font-size: 14px; }
#meta { color: #aab1ba; font-size: 14px; }
#role { font-weight: 600; }
#jobTitle { font-size: 27px; font-weight: 600; }
#copy { font-size: 15px; color: #c9cdd2; }
QScrollBar:vertical { width: 8px; background: transparent; }
QScrollBar::handle:vertical { background: #44484d; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
#go { border-radius: 24px; }
#personal { color: white; background: #202225; border: 1px solid #383b40; border-radius: 7px; padding: 5px 9px; font-size: 14px; }
#personal:focus { border-color: #86c6af; }
#progress { color: #b3f4d4; font-size: 14px; }
#convert { background: white; color: #101113; }
QLineEdit { border: none; selection-background-color: #356350; }
#convert:disabled { background: white; color: #63676c; }
#nav { background: #25282d; color: white; border-radius: 14px; padding: 5px 13px; }
#nav:disabled { color: #777; }
#brand { background: transparent; color: white; }
#card:hover { background: #232629; }
"""


def symbol(name: str, color: str = "#a4a8b0", size: int = 21) -> QSvgWidget:
    svg = QSvgWidget()
    svg.setFixedSize(size, size)
    svg.load(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
             f'<path fill="none" stroke="{color}" stroke-width="1.7" '
             f'stroke-linecap="round" stroke-linejoin="round" d="{PATHS[name]}"/></svg>'.encode())
    return svg


def button(icon: str, text: str = "") -> QPushButton:
    control = QPushButton()
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    layout = QHBoxLayout(control)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(symbol(icon, DARK), alignment=CENTER)
    if text:
        control.setAccessibleName(text)
        label = QLabel(text)
        label.setStyleSheet("color: #10261e; font-size: 15px; font-weight: 600")
        layout.addWidget(label)
        layout.setContentsMargins(22, 0, 22, 0)
        control.setFixedSize(160, 44)
    else:
        control.setObjectName("go")
        control.setAccessibleName("Search jobs")
        control.setFixedSize(48, 48)
    return control


class PastePanel(QWidget):
    LIMIT = 40000

    def __init__(self, start: Callable) -> None:
        super().__init__()
        self.setMaximumWidth(720)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Or paste a job description", objectName="hint"))
        self.editor = QPlainTextEdit(objectName="personal")
        self.editor.setAccessibleName("Job description")
        self.editor.setPlaceholderText("Include the company, job title and requirements…")
        self.editor.setMinimumHeight(85)
        self.editor.setMaximumHeight(170)
        layout.addWidget(self.editor)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.count = QLabel(objectName="meta")
        actions.addWidget(self.count)
        actions.addStretch()
        self.open_file = nav("Open Word file", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.output_path)))
        self.open_file.hide()
        actions.addWidget(self.open_file)
        self.button = QPushButton("Convert CV", objectName="convert")
        self.button.setFixedSize(130, 44)
        actions.addWidget(self.button)
        self.notice = QLabel(objectName="progress")
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.editor.textChanged.connect(self.validate)
        self.validate()
        self.button.clicked.connect(lambda: start(
            dict(id=f"paste-{uuid4().hex}", company="", title="Pasted JD"),
            self.button, self.editor.toPlainText().strip()))

    def validate(self) -> None:
        text = self.editor.toPlainText()
        self.notice.hide()
        self.open_file.hide()
        self.count.setText(f"{len(text):,} / {self.LIMIT:,}")
        self.button.setText("Convert CV")
        self.button.setEnabled(bool(text.strip()) and len(text) <= self.LIMIT)


def search_panel(bar: QFrame, paste: PastePanel) -> QWidget:
    panel = QWidget()
    stack = QVBoxLayout(panel)
    stack.setContentsMargins(36, 0, 36, 0)
    stack.setSpacing(18)
    stack.addStretch(44)
    title = QLabel(f'Job Post<span style="color:{MINT}">.</span>', objectName="title")
    stack.addWidget(title, alignment=CENTER)
    stack.addWidget(bar)
    stack.addWidget(paste)
    stack.addStretch(56)
    return panel


def search_bar(submit: Callable, results: bool = False) -> QFrame:
    bar = QFrame(objectName="bar")
    bar.setFixedHeight(60 if results else 70)
    if results:
        bar.setStyleSheet("#bar { border-radius: 30px; }")
    bar.setMaximumWidth(720)
    row = QHBoxLayout(bar)
    padding = 5 if results else 10
    row.setContentsMargins(26, padding, padding, padding)
    row.setSpacing(12)
    row.addWidget(symbol("search"))
    role = QLineEdit(placeholderText="Job role", objectName="roleInput")
    location = QLineEdit(placeholderText="All locations", objectName="locationInput")
    go = button("arrow")

    def search() -> None:
        if role.text().strip():
            submit(role.text().strip(), location.text().strip())
        else:
            role.setFocus()
            role.setPlaceholderText("Enter a job role")

    for field in (role, location):
        field.setMaxLength(120)
        field.returnPressed.connect(search)
    go.clicked.connect(search)
    row.addWidget(role, 4)
    divider = QFrame(objectName="divider")
    divider.setFixedSize(1, 30)
    row.addWidget(divider)
    row.addSpacing(4)
    row.addWidget(symbol("location"))
    row.addWidget(location, 3)
    row.addWidget(go)
    return bar


class CoverPreview(QLabel):
    def __init__(self) -> None:
        super().__init__()
        self.setAlignment(CENTER)
        self.setMinimumSize(1, 1)
        self.original = QPixmap()

    def display(self, image: QImage) -> None:
        self.original = QPixmap.fromImage(image)
        if self.original.isNull():
            self.setText("Unable to preview this PDF.")
        else:
            self.fit_page()

    def fit_page(self) -> None:
        self.setPixmap(self.original.scaled(
            self.size(), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self.original.isNull():
            self.fit_page()


class JobCard(QPushButton):
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit_text()

    def fit_text(self) -> None:
        self.ensurePolished()
        self.setFixedHeight(max(110, self.layout().heightForWidth(self.width() - 2) + 2))


def listing(job: dict, kind: str) -> QWidget:
    company, role, location = job["company"], job["title"], job["location"] or "Location unspecified"
    frame = QFrame(objectName=kind) if kind == "summary" else JobCard(objectName=kind)
    layout = QVBoxLayout(frame)
    article = kind == "summary"
    inset = 0 if article else 18
    layout.setContentsMargins(inset, inset, inset, inset)
    layout.setSpacing(7)
    for text, style in [(company, "company"), (role, "jobTitle" if article else "role"),
                        (location, "meta")]:
        label = QLabel(objectName=style)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setText(text)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        label.setMinimumWidth(1)
        label.setWordWrap(True)
        layout.addWidget(label)
    return frame


def scroll_pane(content: QWidget) -> QScrollArea:
    pane = QScrollArea()
    pane.setFrameShape(QFrame.Shape.NoFrame)
    pane.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    pane.setWidgetResizable(True)
    pane.setWidget(content)
    return pane


def nav(text: str, action: Callable) -> QPushButton:
    control = QPushButton(text, objectName="nav")
    control.clicked.connect(action)
    return control


class Sidebar(QFrame):
    def __init__(self, database: Path) -> None:
        super().__init__(objectName="sidebar")
        self.database = database
        self.setMinimumWidth(320)
        stack = QVBoxLayout(self)
        stack.setContentsMargins(18, 18, 18, 12)
        stack.setSpacing(7)
        info = QHBoxLayout()
        info.addWidget(QLabel("Personal information", objectName="heading"))
        info.addStretch()
        self.save_note = QLabel("Optional", objectName="meta")
        info.addWidget(self.save_note)
        stack.addLayout(info)
        grid = QGridLayout()
        stack.addLayout(grid)
        self.fields = {}
        try:
            values = profile(database)
            self.loaded_profile = True
        except sqlite3.Error:
            self.loaded_profile = False
            values = {}
            self.save_note.setText("Load failed")
        for i, key in enumerate(CONTACTS):
            label = "GitHub" if key == "Website" else key
            field = QLineEdit(objectName="personal", placeholderText=label)
            field.setAccessibleName(label)
            field.setToolTip(label)
            field.setMaxLength(200)
            field.setText(values.get(key, ""))
            field.editingFinished.connect(self.save)
            grid.addWidget(field, i // 2, i % 2)
            self.fields[key] = field
        stack.addSpacing(5)
        header = QHBoxLayout()
        header.addWidget(QLabel("Master CV", objectName="heading"))
        header.addStretch()
        self.replace = nav("Replace", self.choose)
        self.replace.hide()
        header.addWidget(self.replace)
        stack.addLayout(header)
        self.name = QLabel(objectName="meta")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        file_row = QHBoxLayout()
        file_row.addWidget(self.name, 1)
        self.name.setMinimumWidth(1)
        self.page = 0
        self.previous = nav("‹", lambda: self.load(index=self.page - 1))
        self.next = nav("›", lambda: self.load(index=self.page + 1))
        self.previous.setAccessibleName("Previous PDF page")
        self.next.setAccessibleName("Next PDF page")
        self.counter = QLabel(objectName="meta")
        for widget in (self.previous, self.counter, self.next):
            widget.hide()
            file_row.addWidget(widget)
        stack.addLayout(file_row)
        self.preview = CoverPreview()
        self.preview.hide()
        stack.addWidget(self.preview, 1)
        self.empty = QWidget()
        layout = QVBoxLayout(self.empty)
        layout.setSpacing(18)
        layout.addStretch(4)
        badge = QFrame(objectName="badge")
        badge.setFixedSize(64, 64)
        QVBoxLayout(badge).addWidget(symbol("file", MINT, 32), alignment=CENTER)
        layout.addWidget(badge, alignment=CENTER)
        layout.addWidget(QLabel("No CV uploaded yet", objectName="hint"), alignment=CENTER)
        self.upload = button("upload", "Upload a CV")
        self.upload.setToolTip("Choose a Word document (.docx)")
        self.upload.clicked.connect(self.choose)
        layout.addWidget(self.upload, alignment=CENTER)
        layout.addStretch(6)
        stack.addWidget(self.empty, 1)
        self.status = QLabel(objectName="meta")
        self.status.setWordWrap(True)
        stack.addWidget(self.status)
        footer = QLabel("Remove private information from your DOCX before uploading. "
                        "Convert CV sends the PDF text to Codex. These optional fields stay local.", objectName="meta")
        footer.setWordWrap(True)
        footer.setMinimumWidth(1)
        stack.addWidget(footer)
        self.load()

    def save(self) -> bool:
        if not self.loaded_profile:
            return False
        try:
            profile(self.database, {k: field.text() for k, field in self.fields.items()})
        except sqlite3.Error:
            self.save_note.setText("Save failed")
            return False
        self.save_note.setText("Saved locally")
        return True

    def choose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose master CV (.docx)", "", "Word documents (*.docx)")
        if path:
            self.load(Path(path))

    def load(self, source: Path | None = None, index: int = 0) -> None:
        self.setEnabled(False)
        self.status.setText("Creating PDF preview…" if source else "Loading CV…")
        self.worker = MasterWorker(source, self.database, index)
        self.worker.loaded.connect(self.display)
        self.worker.failed.connect(self.status.setText)
        self.worker.finished.connect(self.ready)
        self.worker.start()

    def ready(self) -> None:
        self.setEnabled(True)

    def display(self, name: str, image: QImage) -> None:
        self.status.clear()
        if name:
            self.page = self.worker.index
            pages = int(image.text("pages"))
            self.counter.setText(f"{self.page + 1} / {pages}")
            self.previous.setEnabled(self.page > 0)
            self.next.setEnabled(self.page + 1 < pages)
            for widget in (self.previous, self.counter, self.next):
                widget.setVisible(pages > 1)
            self.empty.hide()
            self.replace.show()
            self.name.setText(self.name.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, 270))
            self.preview.show()
            self.preview.display(image)
            self.status.setText("DOCX and PDF saved locally" if name.lower().endswith(".docx")
                                else "Existing PDF · Replace with a DOCX to save both formats")


class ListingText(HTMLParser):
    """Extract plain text without loading resources or interpreting links."""
    def __init__(self) -> None:
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in ("script", "style", "iframe", "template"):
            self.hidden += 1
        elif tag in ("br", "li", "div", "p", "h1", "h2", "h3", "h4"):
            self.parts.append("\n• " if tag == "li" else "\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "iframe", "template"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def description(job: dict, message: str = "", start: Callable | None = None) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 16, 0)
    layout.setSpacing(14)
    layout.addWidget(listing(job, "summary"))
    actions = QHBoxLayout()
    layout.addLayout(actions)
    url = QUrl(job.get("url") or "", QUrl.ParsingMode.StrictMode)
    link = QPushButton("View posting ↗")
    link.setFixedSize(158, 44)
    link.setEnabled(bool(url.isValid() and url.scheme() == "https" and url.host() and not url.userInfo()))
    link.clicked.connect(lambda: QDesktopServices.openUrl(url))
    actions.addWidget(link)
    convert = QPushButton("Convert CV", objectName="convert")
    convert.setFixedSize(150, 44)
    convert.setEnabled(bool(start and not message and job.get("description", "").strip()))
    if start:
        convert.clicked.connect(lambda: start(job, convert, copy.text()))
    actions.addWidget(convert)
    actions.addStretch()
    if not message and not convert.isEnabled():
        layout.addWidget(QLabel("A job description is required to convert.", objectName="meta"))
    rule = QFrame(objectName="divider")
    rule.setFixedHeight(1)
    layout.addWidget(rule)
    parser = ListingText()
    parser.feed(job.get("description") or "")
    parser.close()
    copy = QLabel(objectName="copy")
    copy.setTextFormat(Qt.TextFormat.PlainText)
    copy.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    copy.setMinimumWidth(1)
    copy.setWordWrap(True)
    lines = "".join(parser.parts).splitlines()
    copy.setText(message or "\n\n".join(line.strip() for line in lines if line.strip())
                 or "See the original posting for details.")
    layout.addWidget(copy)
    layout.addStretch()
    return page


def valid_job(job: object) -> bool:
    fields = ("company", "title", "location", "url", "description")
    if not isinstance(job, dict) or not all(isinstance(job.get(k), str) for k in fields):
        return False
    return job.get("provider") != "smartrecruiters" or (
        isinstance(job.get("board_token"), str) and isinstance(job.get("id"), (str, int))
    )


class Results(QWidget):
    def __init__(self, home: Callable, start: Callable) -> None:
        super().__init__()
        self.start = start
        self.network = QNetworkAccessManager(self)
        self.pending = {}
        self.retry = QTimer(self, singleShot=True)
        self.retry.timeout.connect(lambda: self.fetch(1))
        stack = QVBoxLayout(self)
        stack.setContentsMargins(20, 12, 20, 12)
        stack.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(14)
        self.home_button = nav("← Home", home)
        self.home_button.setToolTip("Back to search, paste a job description or manage your master CV")
        header.addWidget(self.home_button)
        brand = QPushButton("Job Post.", objectName="brand")
        brand.setToolTip("Back to search and Master CV")
        brand.clicked.connect(home)
        header.addWidget(brand)
        self.bar = search_bar(self.search, results=True)
        header.addWidget(self.bar, 1)
        stack.addLayout(header)
        navigation = QHBoxLayout()
        self.status = QLabel(objectName="meta")
        navigation.addWidget(self.status, 1)
        self.previous = nav("Previous", lambda: self.fetch(self.page - 1))
        self.next = nav("Next", lambda: self.fetch(self.page + 1))
        navigation.addWidget(self.previous)
        navigation.addWidget(self.next)
        stack.addLayout(navigation)
        self.notice = QLabel(objectName="progress")
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setWordWrap(True)
        self.notice.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.notice.hide()
        stack.addWidget(self.notice)
        self.open_file = nav("Open Word file", self.open_output)
        self.open_file.hide()
        navigation.addWidget(self.open_file)
        panes = QHBoxLayout()
        panes.setSpacing(14)
        stack.addLayout(panes, 1)
        self.cards = scroll_pane(QWidget())
        panes.addWidget(self.cards, 36)
        article = QFrame(objectName="article")
        body = QVBoxLayout(article)
        body.setContentsMargins(25, 20, 10, 16)
        self.detail = scroll_pane(QWidget())
        body.addWidget(self.detail)
        panes.addWidget(article, 64)

    def open_output(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.output_path))

    def cancel(self, endpoint: str) -> None:
        reply = self.pending.pop(endpoint, None)
        if reply:
            reply.abort()

    def request(self, endpoint: str, params: dict, done: Callable) -> None:
        self.cancel(endpoint)
        url = QUrl("http://127.0.0.1:8080/" + endpoint)
        query = QUrlQuery()
        for key, value in params.items():
            query.addQueryItem(key, bytes(QUrl.toPercentEncoding(str(value))).decode())
        url.setQuery(query)
        request = QNetworkRequest(url)
        request.setTransferTimeout(30000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        reply = self.network.get(request)
        self.pending[endpoint] = reply

        def complete() -> None:
            reply.deleteLater()
            if self.pending.get(endpoint) is not reply:
                return
            del self.pending[endpoint]
            data = None
            if reply.error() == QNetworkReply.NetworkError.NoError:
                try:
                    data = json.loads(bytes(reply.readAll()))
                except ValueError:
                    pass
            done(data if isinstance(data, dict) else {})

        reply.finished.connect(complete)

    def search(self, role: str, location: str) -> None:
        self.role, self.location = role, location
        self.bar.findChild(QLineEdit, "roleInput").setText(role)
        self.bar.findChild(QLineEdit, "locationInput").setText(location)
        self.fetch(1)

    def fetch(self, page: int) -> None:
        self.retry.stop()
        self.cancel("smartrecruiters/details")
        self.previous.hide()
        self.next.hide()
        self.cards.setWidget(QWidget())
        self.detail.setWidget(QWidget())
        self.status.setText("Searching job boards…")
        self.request("search", dict(role=self.role, location=self.location, page=page), self.populate)

    def populate(self, data: dict) -> None:
        jobs = data.get("jobs")
        if (not isinstance(jobs, list) or not all(valid_job(job) for job in jobs)
                or not all(isinstance(data.get(k), int) for k in ("page", "pages", "total"))):
            self.status.setText("Search unavailable. Start server.py on port 8080 and try again.")
            return
        if not jobs:
            if data.get("refreshing"):
                self.status.setText("Updating listings… Retrying shortly.")
                self.retry.start(4000)
            else:
                self.status.setText("No matching jobs." if data.get("synced") else "No listings available yet.")
            return
        self.page = data["page"]
        pages = data["pages"]
        noun = "job" if data["total"] == 1 else "jobs"
        self.status.setText(f"{data['total']} {noun} · Page {self.page} of {pages}")
        self.previous.setVisible(pages > 1)
        self.next.setVisible(pages > 1)
        self.previous.setEnabled(self.page > 1)
        self.next.setEnabled(self.page < pages)
        content = QWidget()
        rows = QVBoxLayout(content)
        rows.setContentsMargins(0, 0, 8, 0)
        rows.setSpacing(10)
        self.buttons = []
        for job in jobs:
            card = listing(job, "card")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.clicked.connect(lambda checked=False, j=job, c=card: self.select(j, c))
            rows.addWidget(card)
            self.buttons.append(card)
        rows.addStretch()
        self.cards.setWidget(content)
        for card in self.buttons:
            card.fit_text()
        self.cards.verticalScrollBar().setValue(0)
        self.select(jobs[0], self.buttons[0])

    def select(self, job: dict, selected: QPushButton) -> None:
        self.cancel("smartrecruiters/details")
        for card in self.buttons:
            card.setObjectName("selected" if card is selected else "card")
            card.style().polish(card)
        self.detail.verticalScrollBar().setValue(0)
        if job.get("provider") == "smartrecruiters" and not job.get("description"):
            self.detail.setWidget(description(job, "Loading description…"))

            def show(data: dict) -> None:
                if isinstance(data.get("description"), str):
                    job["description"] = data["description"]
                    if isinstance(data.get("url"), str):
                        job["url"] = data["url"]
                self.detail.setWidget(description(job, start=self.start))

            self.request("smartrecruiters/details", dict(token=job["board_token"], job_id=job["id"]), show)
        else:
            self.detail.setWidget(description(job, start=self.start))


class Window(QStackedWidget):
    def __init__(self, database: Path = DATABASE) -> None:
        super().__init__(objectName="window")
        self.setWindowTitle("Job Post")
        self.setStyleSheet(STYLE)
        self.resize(1200, 720)
        self.setMinimumSize(760, 440)
        home = QWidget()
        self.addWidget(home)
        self.results = Results(self.home, self.convert)
        self.running = False
        self.animation = QTimer(self, interval=400)
        self.animation.timeout.connect(self.animate)
        self.addWidget(self.results)
        row = QHBoxLayout(home)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.bar = search_bar(self.search)
        self.paste = PastePanel(self.convert)
        self.feedback = self.results
        row.addWidget(search_panel(self.bar, self.paste), 11)
        self.sidebar = Sidebar(database)
        row.addWidget(self.sidebar, 9)
        QApplication.instance().aboutToQuit.connect(self.wait_for_save)

    def convert(self, job: dict, control: QPushButton, text: str) -> None:
        if self.running:
            return
        self.feedback = self.paste if control is self.paste.button else self.results
        if not self.sidebar.isEnabled() or self.sidebar.preview.original.isNull():
            self.notify("Please upload a master CV on the home screen first.")
            return
        if not self.sidebar.save():
            self.notify("Could not save personal information. Check the local database.")
            return
        self.running = True
        self.trigger = control
        self.trigger.setEnabled(False)
        self.trigger.setText("Working…")
        self.feedback.open_file.hide()
        self.bar.setEnabled(False)
        self.paste.editor.setReadOnly(True)
        self.sidebar.setEnabled(False)
        self.results.setEnabled(False)
        self.job_title = job["title"]
        self.dots = 0
        self.stage("Preparing CV")
        self.animation.start()
        payload = {key: job.get(key, "") for key in ("id", "company", "title", "location")}
        payload["description"] = text
        self.task = Conversion(self.sidebar.database, payload)
        self.task.progress.connect(self.stage)
        self.task.failed.connect(self.failure)
        self.task.saved.connect(self.success)
        self.task.finished.connect(self.done)
        self.task.start()

    def notify(self, text: str) -> None:
        self.feedback.notice.setText(text)
        self.feedback.notice.show()

    def stage(self, text: str) -> None:
        self.activity = text
        self.animate()

    def animate(self) -> None:
        self.dots = self.dots % 3 + 1
        self.notify(self.activity + "." * self.dots)

    def failure(self, message: str) -> None:
        self.animation.stop()
        self.trigger.setText("Convert CV")
        self.trigger.setEnabled(True)
        self.notify(message[:220])
        if len(message) > 220 or "prompt injection" in message:
            dialog = QMessageBox(self)
            dialog.setWindowTitle("Conversion stopped")
            dialog.setTextFormat(Qt.TextFormat.PlainText)
            dialog.setText("No document was exported. See details below.")
            dialog.setDetailedText(message)
            dialog.exec()

    def success(self, path: str) -> None:
        self.animation.stop()
        self.trigger.setText("✓ Converted")
        self.feedback.output_path = path
        self.feedback.open_file.show()
        self.notify(f"Word file saved in output/ for {self.job_title}.")

    def done(self) -> None:
        self.running = False
        self.bar.setEnabled(True)
        self.paste.editor.setReadOnly(False)
        self.sidebar.setEnabled(True)
        self.results.setEnabled(True)

    def closeEvent(self, event) -> None:
        if self.running:
            event.ignore()
            self.notify("Please wait for the current conversion to finish.")
            return
        self.sidebar.save()
        super().closeEvent(event)

    def wait_for_save(self) -> None:
        self.sidebar.worker.wait()
        if self.running:
            self.task.wait()

    def search(self, role: str, location: str) -> None:
        self.sidebar.save()
        self.setCurrentWidget(self.results)
        self.results.search(role, location)

    def home(self) -> None:
        self.results.retry.stop()
        for endpoint in list(self.results.pending):
            self.results.cancel(endpoint)
        for field in self.bar.findChildren(QLineEdit):
            field.setText(self.results.bar.findChild(QLineEdit, field.objectName()).text())
        self.setCurrentIndex(0)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    (ROOT / "output").mkdir(exist_ok=True)
    screen = Window()
    screen.show()
    sys.exit(app.exec())

