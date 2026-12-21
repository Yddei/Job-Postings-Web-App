from html import unescape
from . import array, get_json


def listings(token):
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
    for job in array(data["jobs"]):
        yield (job["id"], job["title"], (job.get("location") or {}).get("name") or "",
               job["absolute_url"], unescape(job.get("content") or ""))
