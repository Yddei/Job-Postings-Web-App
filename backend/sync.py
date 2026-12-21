"""Import public listings, replacing only complete successful board snapshots."""
import csv
import logging
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from urllib.parse import quote
from .providers import greenhouse, lever, ashby, smartrecruiters

from .database import replace_board

ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger("uvicorn.error")


ADAPTERS = {
    "greenhouse": greenhouse.listings,
    "lever": lever.listings,
    "lever_eu": partial(lever.listings, eu=True),
    "ashby": ashby.listings,
    "smartrecruiters": smartrecruiters.listings,
}


def read_boards(path):
    boards = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            token = (row.get("board_token") or row.get("greenhouse_board") or "").strip()
            if not token:
                continue
            provider = row.get("provider", "greenhouse").strip().lower()
            if provider not in ADAPTERS or ":" in token:
                raise ValueError(f"Invalid provider or token for {row['company']}")
            # Bare keys preserve existing Greenhouse caches.
            key = token if provider == "greenhouse" else f"{provider}:{token}"
            if key in boards:
                raise ValueError(f"Duplicate board: {key}")
            boards[key] = row["company"]
    return boards


def fetch_board(item):
    key, company = item
    provider, sep, token = key.partition(":")
    if not sep:
        provider, token = "greenhouse", key
    try:
        jobs = {}
        for job in ADAPTERS[provider](quote(token, safe="")):
            job_id = str(job[0])
            if not job[0] or not job[1] or not job[3] or job_id in jobs:
                raise ValueError(f"Invalid or repeated posting {job_id}")
            jobs[job_id] = (job_id, *job[1:])
        return key, company, list(jobs.values()), None
    except Exception as exc:
        LOG.warning("Refresh failed for %s (%s): %s", company, provider, exc)
        return key, company, [], str(exc) or type(exc).__name__


def refresh(connect, path=ROOT / "data/companies.csv"):
    boards = read_boards(path)
    if not boards:
        LOG.warning("No configured boards")
        return
    LOG.info("Refreshing %d boards", len(boards))
    with connect() as db:
        for token, in db.execute("SELECT token FROM boards").fetchall():
            if token not in boards:
                db.execute("DELETE FROM jobs WHERE board=?", (token,))
                db.execute("DELETE FROM boards WHERE token=?", (token,))
    with ThreadPoolExecutor(max_workers=5) as pool:
        for result in pool.map(fetch_board, boards.items()):
            try:
                with connect() as db:
                    replace_board(db, *result)
                if not result[3]:
                    LOG.info("%s: %d listings", result[1], len(result[2]))
            except Exception:
                LOG.exception("Could not save %s", result[1])
