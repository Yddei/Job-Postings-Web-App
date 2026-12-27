# Desktop frontend

Follow [the project guidelines](../agents/GUIDELINES.md) and [conversion workflow](../agents/WORKFLOW.md).

- Keep the PySide6 client separate from the public static files. Use the existing FastAPI search routes. Run PDF processing and conversion off the UI thread.
- Save optional contact details and the uploaded DOCX and its locally rendered PDF in SQLite. Show the PDF with page navigation and remind users to remove private information from the uploaded document.
- Only the Convert CV action starts Codex. Render listing text and security findings as plain text. Keep private JSON in agents/private/runs/. Only the local exporter merges contacts with approved content and writes to output/.
