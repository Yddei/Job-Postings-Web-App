# Job Post

From the project root in Windows PowerShell, stop any previous local server with Ctrl+C and run

```powershell
.\scripts\start.ps1
```

The script creates a virtual environment if needed, installs dependencies, and starts Uvicorn.
Open http://127.0.0.1:8080/ or http://127.0.0.1:8080/docs for the API.
For subsequent runs use `.\.venv\Scripts\python.exe server.py`.

## Layout

- `backend/main.py` serves FastAPI routes, manages SQLAlchemy connections and runs the refresh task.
- `backend/sync.py` retrieves boards in parallel.
- `backend/database.py` stores board snapshots and queries SQLite.
- `data/companies.csv` configures boards. Only rows with a provider and board_token are imported.
- `data/jobs.sqlite3` is created on startup. Keep this directory writable and persistent.
- `frontend/` contains the homepage, React search bar and results view.
- `tests/` contains offline tests. Run `python -m unittest discover -s tests -v`.

## Search and refresh

Example query: `/search?role=software+engineer&location=Singapore&page=2`.
The response includes jobs with descriptions, total, page, pages, page_size, synced, failed and refreshing.
Omit location for all locations. Pages contain up to ten jobs. Page numbers above the available range resolve to the final page.

Run one Uvicorn worker. It refreshes on startup and six hours after each refresh completes.
Searches read SQLite, including during refresh. A failed board retains its previous snapshot.
A successful empty response removes that board's listings. Removing a token removes its jobs on the next refresh when at least one token remains configured.
The initial import requires network access to the configured job boards. React and Tailwind load from CDNs.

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
