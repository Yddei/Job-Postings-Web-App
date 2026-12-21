from html import escape
from urllib.parse import quote
from . import array, get_json, locations

BASE = "https://api.smartrecruiters.com/v1/companies"


def listings(token):
    offset = 0
    while True:
        data = get_json(f"{BASE}/{token}/postings?destination=PUBLIC&offset={offset}&limit=100")
        page = array(data["content"])
        total = int(data["totalFound"])
        if not page and offset < total:
            raise ValueError("Incomplete SmartRecruiters response")
        for job in page:
            loc = job.get("location") or {}
            country = loc.get("country") or ""
            if country.lower() == "sg":
                country = "Singapore"
            place = locations(loc.get("city"), loc.get("region"), country)
            if loc.get("remote"):
                place = locations("Remote", place)
            key = quote(str(job["id"]), safe="")
            url = job.get("postingUrl") or f"https://jobs.smartrecruiters.com/{token}/{key}"
            yield job["id"], job["name"], place, url, ""
        offset += len(page)
        if offset >= total:
            return


def details(token, job_id):
    url = f"{BASE}/{quote(token, safe='')}/postings/{quote(job_id, safe='')}"
    data = get_json(url)
    sections = data["jobAd"]["sections"]
    html = ""
    for name in ("companyDescription", "jobDescription", "qualifications", "additionalInformation"):
        section = sections.get(name) or {}
        if section.get("title"):
            html += "<h3>" + escape(section["title"]) + "</h3>"
        html += section.get("text") or ""
    return {"url": data.get("postingUrl"), "description": html}
