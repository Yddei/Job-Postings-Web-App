# Job Post

From the project root in Windows PowerShell, stop any previous local server with Ctrl+C and run

```powershell
.\scripts\start.ps1
```

The script creates a virtual environment if needed, installs dependencies, and starts Uvicorn.
Open http://127.0.0.1:8080/ or http://127.0.0.1:8080/docs for the API.
For subsequent runs use `.\.venv\Scripts\python.exe server.py`.

## Layout

See the [Mermaid architecture diagram](architecture.mmd) for the job search, desktop CV workflow and local data stores.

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

## Boolean web search

Set `LANGSEARCH_API_KEY` in the project-root `.env` file and start or restart the server with `.\scripts\start.ps1`.
The server loads that file at startup. A value already set in the server's environment takes precedence.

Choose **Boolean web search** in the search mode dropdown beside the web search bar. Enter a query and submit it to call LangSearch. **Job boards** is the default and searches the local database. Greenhouse, Lever, Ashby and SmartRecruiters are prefilled in Boolean mode. You can replace them with up to 10 comma-separated domains.

Try `("data analyst" OR "business analyst") AND Singapore NOT internship`. Adjacent terms mean AND. NOT binds first, then AND, then OR. Parentheses override precedence.
LangSearch retrieves candidates with its domain filter. Job Post applies the Boolean expression to the returned titles and snippets, so matching pages outside the candidate set may be missed.

`POST /api/web-search` accepts a JSON body with `query`, optional comma-separated `domains`, and optional `count` (default 10, maximum 20). The response includes matching links, the number of candidates checked, and input and output token usage. The web UI requests 10 candidates per search.

The single server worker applies a rolling limit of five requests per second and budgets 1,000,000 tokens per rolling minute. It reserves capacity before sending each request and reconciles it with LangSearch's reported usage. LangSearch enforces account-wide limits, including usage from other clients and its daily allowance. See the [LangSearch API guide](https://docs.langsearch.com/reference/search-api-guide) and [plan limits](https://langsearch.com/pricing).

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

## Desktop client

Start the web server with .\scripts\start.ps1. If it is already running on
127.0.0.1 port 8080, reuse it. In a second PowerShell window at the project root run

```powershell
.\.venv\Scripts\python.exe -m pip install -r desktop_frontend/requirements.txt
.\.venv\Scripts\python.exe desktop_frontend/main.py
```

The desktop app uses the same search and posting detail endpoints as the website.
Choose **Boolean** inside its search bar to search with LangSearch. Leaving the domains field blank uses the default job board domains. Results show snippets and link to their sources.
Click Job Post to return to the master CV. Upload or replace a DOCX up to 20 MiB.
The app uses local LibreOffice to generate a PDF. Install LibreOffice in its
standard Windows location, place it in .venv/LibreOffice or put soffice on PATH.
The desktop app saves the original DOCX, its filename and the PDF together in
agents/private/master.sqlite3. Use the arrows to preview additional pages.
Older PDF uploads remain readable until replaced with a DOCX. The database is local to this project checkout and
unencrypted. Anyone with access to the file can read the CV. Search sends the
role, location and page in Job boards mode, or the query and any custom domains
in Boolean mode. The six optional contact fields save
locally when you leave a field. Clear a field to omit it from future exports.

### Convert CV

On the desktop home screen, search for a listing or paste a plain-text job description
below the search bar (up to 40,000 characters). Include the employer and role in
the pasted text. Select **Convert CV** to use the same master CV and review workflow.
Pasting skips the search server. The home screen shows progress and **Open Word file**
after export. Pasted jobs use "Pasted JD" in the filename.

Use a recent Codex CLI with ChatGPT sign-in. Check with `codex login status`.
Run `codex login` if needed. The desktop runner expects the native executable or
the Windows npm distribution. Search and PDF preview work without signing in.

Remove private information from the DOCX before upload. The app does not redact
PDF contents. Convert CV sends selectable text from every page and the posting
to Codex for analysis, editing and review. Each stage uses your Codex allowance.
The runner removes API key variables, requires ChatGPT login, disables shell
tools and web search, and runs in read-only mode. It never puts the contact
form values in prompts. This is a local desktop application, not a separate OS
security boundary.

One conversion runs at a time. Each stage has a ten-minute timeout. The app
keeps JSON inputs and results in `agents/private/runs/<run_id>/`. Suspected
injection or blocked review stops export. Check the message before retrying.
Python verifies the reviewer handoff, adds saved details locally and writes
`output/<Name> <Company> <Job Role>.docx` using a new A4 layout. Blank fields are omitted and repeated filenames get a numbered suffix. Review the file before sharing.
SQLite, run data and exports are unencrypted and ignored by Git. Protect the
checkout and remove any copies you no longer need.
