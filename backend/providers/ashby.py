from html import escape
from . import array, get_json, locations


def listings(token):
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}")
    for job in array(data["jobs"]):
        if job.get("isListed") is False:
            continue
        extra = [loc.get("location") for loc in job.get("secondaryLocations") or []]
        place = locations(job.get("location"), *extra)
        url = job["jobUrl"]
        html = job.get("descriptionHtml") or escape(job.get("descriptionPlain") or "")
        yield job.get("id") or url, job["title"], place, url, html
