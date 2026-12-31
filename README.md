# Job Post

Find job, via API or boolean web search (LangSearch).

## Server

From the project root in Windows PowerShell, stop any previous local server with Ctrl+C and run

```powershell
.\scripts\start.ps1
```

The script creates a virtual environment if needed, installs dependencies, and starts Uvicorn.

## Web App

Open http://127.0.0.1:8080/ or http://127.0.0.1:8080/docs for the API.
For subsequent runs use `.\.venv\Scripts\python.exe server.py`.

## Desktop client

Start the web server with .\scripts\start.ps1. If it is already running on
127.0.0.1 port 8080, reuse it. In a second PowerShell window at the project root run

```powershell
.\.venv\Scripts\python.exe -m pip install -r desktop_frontend/requirements.txt
.\.venv\Scripts\python.exe desktop_frontend/main.py
```

## Layout

See the [Mermaid architecture diagram](architecture.mmd) for the job search, desktop CV workflow and local data stores.

- `backend/main.py` serves FastAPI routes, manages SQLAlchemy connections and runs the refresh task.
- `backend/sync.py` retrieves boards in parallel.
- `backend/database.py` stores board snapshots and queries SQLite.
- `data/companies.csv` configures boards. Only rows with a provider and board_token are imported.
- `data/jobs.sqlite3` is created on startup. Keep this directory writable and persistent.
- `frontend/` contains the homepage, React search bar and results view.
- `tests/` contains offline tests. Run `python -m unittest discover -s tests -v`.

## Boolean web search

To set boolean searches, set `LANGSEARCH_API_KEY` in the `.env`.

LangSearch enforces account-wide limits. See the [LangSearch API guide](https://docs.langsearch.com/reference/search-api-guide) and [plan limits](https://langsearch.com/pricing).

## Job board configuration

Set both provider and board_token in data/companies.csv. The token is the employer's public board identifier, with its original capitalization. Leave both fields blank to skip an employer.

| provider | Example board_token | Retrieval |
| --- | --- | --- |
| greenhouse | stripe | Jobs with content |
| lever | palantir | Global API with skip and limit |
| lever_eu | Company site identifier | EU API with skip and limit |
| ashby | ramp | Listed postings and secondary locations |
| smartrecruiters | Visa | Public postings with offset and limit |

The API applies role, location and page to the combined SQLite results. For SmartRecruiters, the browser requests the description on selection and the server caches it until the next successful board refresh. Provider job IDs may be strings. Identify a posting by provider, board_token and id together. Startup automatically migrates the older numeric job ID column.

### Convert CV (Desktop Client)

*Remove private information from the Master CV before upload.* Requires Codex CLI.