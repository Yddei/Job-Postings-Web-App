import asyncio
from contextlib import asynccontextmanager, contextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, URL

from .database import initialize, search
from .providers import smartrecruiters
from .sync import LOG, ROOT, refresh

FRONTEND = ROOT / "frontend"
engine = create_engine(URL.create("sqlite", database=str(ROOT / "data/jobs.sqlite3")),
                       connect_args={"check_same_thread": False, "timeout": 15})


@contextmanager
def connect():
    with engine.connect() as connection:
        db = connection.connection.driver_connection
        with db:
            yield db


async def update(app):
    while True:
        app.state.refreshing = True
        try:
            await asyncio.to_thread(refresh, connect)
        except Exception:
            LOG.exception("Job refresh failed")
        finally:
            app.state.refreshing = False
        await asyncio.sleep(6 * 3600)


@asynccontextmanager
async def lifespan(app):
    with connect() as db:
        initialize(db)
    app.state.refreshing = True
    task = asyncio.create_task(update(app))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        engine.dispose()


app = FastAPI(title="Job Post", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/", include_in_schema=False)
@app.get("/results", include_in_schema=False)
def home():
    return FileResponse(FRONTEND / "index.html")


@app.get("/search")
def listings(role: str = Query(min_length=1, max_length=120),
             location: str = Query("", max_length=120), page: int = Query(1, ge=1)):
    if not role.strip():
        raise HTTPException(400, "Enter a job role")
    LOG.info("Searching role=%r location=%r page=%s", role, location or "all", page)
    with connect() as db:
        db.execute("BEGIN")
        result = search(db, role, location, page)
    LOG.info("Found %d jobs", result["total"])
    return {**result, "refreshing": app.state.refreshing}


@app.get("/smartrecruiters/details")
def posting_details(token: str, job_id: str):
    key = ("smartrecruiters:" + token, job_id)
    with connect() as db:
        row = db.execute("SELECT url, description FROM jobs WHERE board=? AND id=?", key).fetchone()
    if not row:
        raise HTTPException(404, "Unknown posting")
    if row[1]:
        return {"url": row[0], "description": row[1]}
    try:
        data = smartrecruiters.details(token, job_id)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        LOG.warning("Posting details unavailable: %s", exc)
        raise HTTPException(502, "Posting details unavailable") from exc
    data["url"] = data["url"] or row[0]
    with connect() as db:
        db.execute("UPDATE jobs SET url=?, description=? WHERE board=? AND id=?",
                   (data["url"], data["description"], *key))
    return data
