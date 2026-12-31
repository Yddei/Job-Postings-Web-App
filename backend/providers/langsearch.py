import json
import re
from collections import deque
from http.client import HTTPException as HTTPClientError, HTTPSConnection
from math import ceil
from threading import Lock
from time import monotonic
from typing import Annotated, Callable
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, StrictInt

MAX_RESPONSE_BYTES = 64 * 1024
REQUESTS_PER_SECOND = 5
TOKENS_PER_MINUTE = 1_000_000
DEFAULT_DOMAINS = "job-boards.greenhouse.io,jobs.lever.co,jobs.ashbyhq.com,careers.smartrecruiters.com"
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
TOKEN = re.compile(r'"[^"]*"|[()]|[^\s()"]+|"')
OPERATORS = {"AND", "OR", "NOT"}
Predicate = Callable[[str], bool]


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    domains: str = Field(default=DEFAULT_DOMAINS, max_length=1500)
    count: int = Field(default=10, ge=1, le=20)


class Usage(BaseModel):
    input_tokens: Annotated[StrictInt, Field(ge=0)]
    output_tokens: Annotated[StrictInt, Field(ge=0)]


class SearchUnavailable(Exception):
    pass


class SearchLimited(Exception):
    def __init__(self, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.retry_after = retry_after


def parse_domains(value: str) -> list[str]:
    domains = list(dict.fromkeys(part.strip().lower() for part in value.split(",")))
    if not 1 <= len(domains) <= 10 or any(
        len(domain) > 253 or not DOMAIN.fullmatch(domain) for domain in domains
    ):
        raise ValueError("Enter up to 10 comma-separated domains without URLs or paths.")
    return domains


def compile_query(query: str) -> Predicate:
    tokens = deque(TOKEN.findall(query))
    if not 1 <= len(tokens) <= 100:
        raise ValueError("Enter a Boolean query with up to 100 terms and operators.")

    def peek() -> str:
        return tokens[0] if tokens else ""

    def atom() -> Predicate:
        token = tokens.popleft() if tokens else ""
        if token == "NOT":
            operand = atom()
            return lambda text: not operand(text)
        if token == "(":
            group = expression()
            if peek() != ")":
                raise ValueError("Close the parenthesized group.")
            tokens.popleft()
            return group
        if token in OPERATORS or token == ")" or not token.strip('" ').strip():
            raise ValueError("Enter a term or quoted phrase where an operand is required.")
        term = " ".join(token.strip('"').casefold().split())
        pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)")
        return lambda text: pattern.search(text) is not None

    def conjunction() -> Predicate:
        parts = [atom()]
        while peek() not in {"", "OR", ")"}:
            if peek() == "AND":
                tokens.popleft()
            parts.append(atom())
        return lambda text: all(part(text) for part in parts)

    def expression() -> Predicate:
        parts = [conjunction()]
        while peek() == "OR":
            tokens.popleft()
            parts.append(conjunction())
        return lambda text: any(part(text) for part in parts)

    predicate = expression()
    if tokens:
        raise ValueError("Remove the unmatched closing parenthesis.")
    return predicate


class SearchBudget:
    def __init__(self):
        self.lock = Lock()
        self.requests: deque[float] = deque()
        self.usage: deque[tuple[float, int]] = deque()
        self.reserved = 0

    def start(self, reservation: int) -> None:
        with self.lock:
            now = monotonic()
            while self.requests and self.requests[0] <= now - 1:
                self.requests.popleft()
            while self.usage and self.usage[0][0] <= now - 60:
                self.usage.popleft()
            if len(self.requests) >= REQUESTS_PER_SECOND:
                raise SearchLimited("Search is limited to 5 requests per second.", 1)
            if sum(tokens for _, tokens in self.usage) + self.reserved + reservation > TOKENS_PER_MINUTE:
                wait = max(1, ceil(self.usage[0][0] + 60 - now)) if self.usage else 1
                raise SearchLimited("The local LangSearch token budget is temporarily full.", wait)
            self.requests.append(now)
            self.reserved += reservation

    def finish(self, reservation: int, tokens: int) -> None:
        with self.lock:
            self.reserved -= reservation
            self.usage.append((monotonic(), tokens))


budget = SearchBudget()


def request_search(key: str, payload: bytes) -> dict:
    connection = HTTPSConnection("api.langsearch.com", timeout=12)
    try:
        connection.request("POST", "/v1/web-search", payload, {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        })
        response = connection.getresponse()
        if response.status == 429:
            retry = response.getheader("Retry-After", "")
            seconds = int(retry) if re.fullmatch(r"[0-9]{1,9}", retry) else None
            raise SearchLimited("LangSearch has reached an account limit. Check your usage.", seconds)
        if response.status in {401, 403}:
            raise SearchUnavailable("LangSearch rejected the server credentials or account access.")
        if response.status != 200:
            raise SearchUnavailable("LangSearch is temporarily unavailable.")
        body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise SearchUnavailable("LangSearch returned a response that exceeded the size limit.")
        return json.loads(body)
    except (OSError, HTTPClientError, ValueError) as exc:
        raise SearchUnavailable("Could not read the LangSearch response.") from exc
    finally:
        connection.close()


def matched_results(pages: list, domains: list[str], matches: Predicate) -> list[dict[str, str]]:
    results = []
    seen = set()
    for page in pages:
        if not isinstance(page, dict):
            continue
        url, title, snippet = page.get("url"), page.get("name"), page.get("snippet") or ""
        if not all(isinstance(value, str) for value in (url, title, snippet)):
            continue
        if any(char.isspace() or ord(char) < 32 or char == "\\" for char in url):
            continue
        try:
            parsed = urlsplit(url)
            host = parsed.hostname or ""
            port = parsed.port
        except ValueError:
            continue
        if (parsed.scheme not in {"http", "https"} or parsed.username is not None
                or port not in {None, 80 if parsed.scheme == "http" else 443}
                or not any(host == domain or host.endswith("." + domain) for domain in domains)):
            continue
        normalized = "\n".join(" ".join(field.casefold().split()) for field in (title, snippet))
        if url not in seen and matches(normalized):
            results.append({"url": url, "title": title, "snippet": snippet, "domain": host})
            seen.add(url)
    return results


def search(key: str, query: str, domains: list[str], count: int, matches: Predicate) -> dict:
    payload = json.dumps({"query": query, "count": count, "includeDomains": domains}).encode()
    # Reserve conservatively against the bounded response and reconcile with provider metering.
    reservation = MAX_RESPONSE_BYTES + len(payload)
    budget.start(reservation)
    tokens = reservation
    try:
        data = request_search(key, payload)
        try:
            usage = Usage.model_validate(data["usage"])
            tokens = usage.input_tokens + usage.output_tokens
            pages = data["data"]["webPages"]["value"]
            if not isinstance(pages, list):
                raise TypeError
        except (KeyError, TypeError, ValueError) as exc:
            raise SearchUnavailable("LangSearch returned an unexpected response.") from exc
        pages = pages[:count]
        return {"results": matched_results(pages, domains, matches), "candidates": len(pages),
                "usage": usage.model_dump()}
    except SearchLimited:
        tokens = 0
        raise
    finally:
        budget.finish(reservation, tokens)
