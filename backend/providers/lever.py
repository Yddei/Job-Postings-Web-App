from html import escape
from . import array, get_json, locations


def listings(token, eu=False):
    host = "api.eu.lever.co" if eu else "api.lever.co"
    base = f"https://{host}/v0/postings/{token}"
    skip = 0
    limit = 100
    while True:
        page = array(get_json(f"{base}?mode=json&skip={skip}&limit={limit}"))
        for job in page:
            categories = job.get("categories") or {}
            place = locations(categories.get("location"), *(categories.get("allLocations") or []))
            html = job.get("description") or escape(job.get("descriptionPlain") or "")
            for section in job.get("lists") or []:
                html += "<h3>" + escape(section.get("text") or "") + "</h3>"
                html += "<ul>" + (section.get("content") or "") + "</ul>"
            html += job.get("additional") or ""
            yield job["id"], job["text"], place, job["hostedUrl"], html
        skip += len(page)
        if len(page) < limit:
            return
