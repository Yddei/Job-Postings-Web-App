"""Public board adapters yield (external ID, title, location, URL, HTML)."""
import json
from urllib.request import urlopen


def get_json(url):
    with urlopen(url, timeout=20) as response:
        return json.load(response)


def array(value):
    if not isinstance(value, list):
        raise ValueError("Expected a list of job postings")
    return value


def locations(*values):
    return ", ".join(dict.fromkeys(v.strip() for v in values if v and v.strip()))
