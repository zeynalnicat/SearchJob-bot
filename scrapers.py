"""
Scrapers for hellojob.az and jobs.glorri.az.

Strategy: download the public "latest vacancies" listing pages (few requests,
cached), then filter them locally by the user's keyword. This avoids guessing
each site's internal search URL and keeps load on the sites very low.

Run this file directly to test the parsers:  python scrapers.py
"""
import asyncio
import logging
import re
import unicodedata
from time import time
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; VacancyBot/1.0; personal project)",
    "Accept-Language": "az,en;q=0.8",
}

CACHE_TTL = 600  # seconds: each listing page is downloaded at most once per 10 min
HELLOJOB_BASE = "https://www.hellojob.az"
HELLOJOB_PAGES = 3  # ~80 vacancies per page
GLORRI_BASE = "https://jobs.glorri.az"

_cache: dict[str, tuple[float, list[dict]]] = {}

# ---------------------------------------------------------------- helpers

_AZ = str.maketrans({"ə": "e", "ı": "i", "ö": "o", "ü": "u", "ş": "s", "ç": "c", "ğ": "g"})
NOISE = {"premium", "pro", "frilans", "yarim-ştat", "yarim stat", "tecrubeci"}


def normalize(text: str) -> str:
    """Lowercase and strip Azerbaijani diacritics so 'satis' matches 'Satış'."""
    text = text.lower().translate(_AZ)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip()


def _clean_strings(tag) -> list[str]:
    out = []
    for s in tag.stripped_strings:
        s = s.strip()
        if len(s) < 2 or s in {"●", "•"}:  # drops single-letter logo initials
            continue
        if normalize(s) in NOISE:
            continue
        out.append(s)
    return out


def _title_company(strings: list[str]) -> tuple[str, str]:
    """
    Cards usually read: [company (logo alt)] title company salary ...
    or:                  title company salary ...
    If the first string reappears later, it is the company name.
    """
    if not strings:
        return "", ""
    looks_like_data = re.compile(r"^\d|AZN|Razılaşma|əvvəl|Dünən|Bu gün|baxış", re.I)
    if len(strings) >= 2 and strings[0] in strings[1:]:
        return strings[1], strings[0]
    title = strings[0]
    company = strings[1] if len(strings) > 1 and not looks_like_data.search(strings[1]) else ""
    return title, company


def _find(pattern: str, text: str, group: int = 1) -> str:
    m = re.search(pattern, text, re.I)
    return m.group(group).strip() if m else ""


RELATIVE_DATE = r"(Bu gün|Dünən|\d+ gün əvvəl|\d+ saat əvvəl|\d{2}-\d{2}-\d{4})"


async def _get_html(client: httpx.AsyncClient, url: str) -> str:
    r = await client.get(url)
    r.raise_for_status()
    return r.text


# ---------------------------------------------------------------- hellojob.az


def parse_hellojob(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    jobs, seen = [], set()
    for a in soup.find_all("a", href=True):
        url = urljoin(HELLOJOB_BASE, a["href"]).split("#")[0]
        path = urlparse(url).path
        if not re.match(r"^/vakansiya/[^/]+$", path) or url in seen:
            continue
        strings = _clean_strings(a)
        if len(strings) < 2:
            continue
        seen.add(url)
        title, company = _title_company(strings)
        full = " ".join(strings)
        jobs.append(
            {
                "title": title,
                "company": company,
                "location": "",
                "salary": _find(r"(\d[\d\s]*(?:-\s*\d[\d\s]*)?\s*AZN|Razılaşma ilə)", full),
                "date": _find(RELATIVE_DATE, full),
                "url": url,
                "source": "hellojob.az",
            }
        )
    return jobs


async def fetch_hellojob() -> list[dict]:
    jobs = []
    async with httpx.AsyncClient(timeout=20, headers=HEADERS, follow_redirects=True) as client:
        for page in range(1, HELLOJOB_PAGES + 1):
            html = await _get_html(client, f"{HELLOJOB_BASE}/vakansiyalar?page={page}")
            jobs.extend(parse_hellojob(html))
            await asyncio.sleep(0.7)  # be polite
    return jobs


# ---------------------------------------------------------------- jobs.glorri.az


def parse_glorri(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    jobs, seen = [], set()
    for a in soup.find_all("a", href=True):
        url = urljoin(GLORRI_BASE, a["href"]).split("?")[0].split("#")[0]
        path = urlparse(url).path
        if not re.match(r"^/vacancies/[^/]+/[^/]+$", path) or url in seen:
            continue
        strings = _clean_strings(a)
        strings = [s for s in strings if normalize(s) != "muraciet et"]
        if len(strings) < 2:  # carousel buttons only contain "Müraciət et"
            continue
        seen.add(url)
        title, company = _title_company(strings)
        full = " ".join(a.stripped_strings)
        jobs.append(
            {
                "title": title,
                "company": company,
                "location": _find(r"●\s*([^\d●]+?)\s+" + RELATIVE_DATE, full),
                "salary": "",
                "date": _find(RELATIVE_DATE, full),
                "url": url,
                "source": "glorri.az",
            }
        )
    return jobs


async def fetch_glorri() -> list[dict]:
    async with httpx.AsyncClient(timeout=20, headers=HEADERS, follow_redirects=True) as client:
        html = await _get_html(client, GLORRI_BASE + "/")
    return parse_glorri(html)


# ---------------------------------------------------------------- public API

SOURCES = {"hellojob.az": fetch_hellojob, "glorri.az": fetch_glorri}


async def _cached(name: str) -> list[dict]:
    hit = _cache.get(name)
    if hit and time() - hit[0] < CACHE_TTL:
        return hit[1]
    jobs = await SOURCES[name]()
    _cache[name] = (time(), jobs)
    return jobs


async def search(keyword: str, limit: int = 8) -> tuple[list[dict], list[str]]:
    """Return (matching vacancies, names of sources that failed)."""
    names = list(SOURCES)
    results = await asyncio.gather(*(_cached(n) for n in names), return_exceptions=True)

    tokens = normalize(keyword).split()
    per_source, failed = [], []
    for name, res in zip(names, results):
        if isinstance(res, Exception):
            logging.error("%s failed: %r", name, res)
            failed.append(name)
            continue
        matches = [
            j for j in res
            if all(t in normalize(f"{j['title']} {j['company']}") for t in tokens)
        ]
        per_source.append(matches)

    # interleave so both sites are represented
    merged = []
    for i in range(max((len(m) for m in per_source), default=0)):
        for m in per_source:
            if i < len(m):
                merged.append(m[i])
    return merged[:limit], failed


# ---------------------------------------------------------------- self-test


async def _main():
    logging.basicConfig(level=logging.INFO)
    for name, fn in SOURCES.items():
        jobs = await fn()
        print(f"\n=== {name}: {len(jobs)} vacancies parsed ===")
        for j in jobs[:8]:
            print(j)


if __name__ == "__main__":
    asyncio.run(_main())