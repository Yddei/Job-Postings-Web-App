"""SQLite operations. Callers own the connection and transaction."""
import re
import time
from difflib import SequenceMatcher
from functools import lru_cache

PAGE_SIZE = 10
MIN_SIMILARITY = 0.80

WORD_FORMS = {
    "intern": "internship", "interns": "internship", "internships": "internship",
    "engineering": "engineer", "engineers": "engineer",
    "development": "developer", "developers": "developer",
    "grad": "graduate", "graduates": "graduate",
}
ABBREVIATIONS = {
    "swe": "software engineer",
    "sde": "software development engineer",
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "qa": "quality assurance",
    "sre": "site reliability engineer",
    "devops": "development operations",
    "quant": "quantitative",
    "ux": "user experience",
    "ba": "business analyst",
}


def normalized_words(tokens: list[str]) -> list[str]:
    """Expand job terminology identically in queries and titles."""
    words = []
    for token in tokens:
        for word in ABBREVIATIONS.get(token, token).split():
            words.append(WORD_FORMS.get(word, word))
    return words


def initialize(db):
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS boards (
            token TEXT PRIMARY KEY, company TEXT NOT NULL,
            updated INTEGER, error TEXT
        );
        CREATE TABLE IF NOT EXISTS jobs (
            board TEXT NOT NULL, id TEXT NOT NULL,
            title TEXT NOT NULL, location TEXT NOT NULL,
            url TEXT NOT NULL, description TEXT NOT NULL,
            PRIMARY KEY(board, id)
        );
    """)
    if db.execute("PRAGMA table_info(jobs)").fetchall()[1][2] == "INTEGER":
        # UUIDs and large decimal identifiers must survive without numeric conversion.
        db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE jobs_text (
                board TEXT NOT NULL, id TEXT NOT NULL,
                title TEXT NOT NULL, location TEXT NOT NULL,
                url TEXT NOT NULL, description TEXT NOT NULL,
                PRIMARY KEY(board, id)
            );
            INSERT INTO jobs_text SELECT * FROM jobs;
            DROP TABLE jobs;
            ALTER TABLE jobs_text RENAME TO jobs;
            COMMIT;
        """)


def replace_board(db, token, company, jobs, error=None):
    db.execute("""INSERT INTO boards(token, company, error) VALUES (?, ?, ?)
        ON CONFLICT(token) DO UPDATE SET company=excluded.company, error=excluded.error""",
        (token, company, error))
    if error:
        return
    db.execute("DELETE FROM jobs WHERE board=?", (token,))
    db.executemany("INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?)",
                   ((token, *job) for job in jobs))
    db.execute("UPDATE boards SET updated=? WHERE token=?", (int(time.time()), token))


def search(db, role, location="", page=1):
    words = normalized_words(role.casefold().replace("-", " ").split() or role.split())
    if not words:
        raise ValueError("Enter a job role")

    @lru_cache(maxsize=8192)
    def matches_word(word, candidate):
        if word == candidate:
            return True
        if len(word) < 4 or not word.isalnum() or not candidate.isalnum():
            return False
        return SequenceMatcher(None, word, candidate).ratio() >= MIN_SIMILARITY

    def matches_job(title, loc):
        if location not in loc.casefold():
            return False
        tokens = normalized_words(re.findall(r"\.?\w[\w+#]*(?:\.\w+)*", title.casefold()))
        return all(any(matches_word(word, token) for token in tokens) for word in words)

    location = location.strip().casefold()
    if location == "all":
        location = ""
    db.create_function("matches_job", 2, matches_job)
    source = """ FROM jobs j JOIN boards b ON j.board=b.token
                 WHERE matches_job(j.title, j.location)"""
    total = db.execute("SELECT count(*)" + source).fetchone()[0]
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(max(1, page), max(1, pages))
    cursor = db.execute("""SELECT b.company, j.board, j.id, j.title, j.location, j.url, j.description"""
                        + source + " ORDER BY b.company, j.board, length(j.id), j.id LIMIT ? OFFSET ?",
                        (PAGE_SIZE, (page - 1) * PAGE_SIZE))
    names = [field[0] for field in cursor.description]
    jobs = [dict(zip(names, row)) for row in cursor]
    for job in jobs:
        provider, sep, token = job.pop("board").partition(":")
        job["provider"] = provider if sep else "greenhouse"
        job["board_token"] = token if sep else provider
        if not sep and job["id"].isdigit():
            job["id"] = int(job["id"])
    boards = db.execute("SELECT company, updated, error FROM boards").fetchall()
    return dict(jobs=jobs, total=total, page=page, pages=pages, page_size=PAGE_SIZE,
                synced=sum(updated is not None for _, updated, _ in boards),
                failed=[name for name, _, error in boards if error])
