"""Shared manners for the big job boards (Indeed, LinkedIn, Dice, ClearanceJobs).

These sites have no public API, so JobQuest reads the same public, logged-out pages a visitor sees.
The rules here keep that light: a few searches per scan, a human-ish pause between requests, no
proxies, no CAPTCHA solving, and an immediate back-off the moment a site pushes back.
"""

from __future__ import annotations

import asyncio
import json
import random
import re

import httpx

from .base import SourceError

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)
BROWSER_HEADERS = {
    "user-agent": BROWSER_UA,
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "accept-language": "en-US,en;q=0.9",
}

DELAY = (2.0, 5.0)  # seconds between requests to the same site
DELAY_SCALE = 1.0  # tests set this to 0

# Signs that a page is a bot check rather than the content asked for.
_CHALLENGE = re.compile(
    r"cf-chl|challenge-platform|Just a moment\.\.\.|px-captcha|captcha-delivery|awswaf|"
    r"Request unsuccessful\. Incapsula|/authwall|Verify you are human|unusual traffic",
    re.IGNORECASE,
)


class Blocked(SourceError):
    """The site refused or challenged us. The scanner backs off for hours instead of retrying."""


async def pause(scale: float = 1.0) -> None:
    if DELAY_SCALE:
        await asyncio.sleep(random.uniform(*DELAY) * scale * DELAY_SCALE)


def check(resp: httpx.Response, site: str, expect_html: bool = True) -> None:
    """Raise Blocked for refusals and bot checks, SourceError for other failures."""
    code = resp.status_code
    if code in (403, 429, 999) or (code == 503 and _CHALLENGE.search(resp.text[:5000])):
        raise Blocked(f"{site} is limiting requests right now (HTTP {code}). JobQuest will try again later.")
    if "/authwall" in str(resp.url) or "/checkpoint/" in str(resp.url) or "/login" in resp.url.path:
        raise Blocked(f"{site} asked for a sign-in, so JobQuest is backing off for now.")
    if code >= 400:
        raise SourceError(f"{site} answered HTTP {code}")
    if expect_html and _CHALLENGE.search(resp.text[:20000]) and len(resp.text) < 60000:
        raise Blocked(f"{site} showed a bot check, so JobQuest is backing off for now.")


def json_script(html_text: str, element_id: str) -> object | None:
    """The JSON inside <script id="..." type="application/json">."""
    m = re.search(rf'<script[^>]*id="{re.escape(element_id)}"[^>]*>(.*?)</script>', html_text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def jsonld_job(html_text: str) -> dict | None:
    """The schema.org JobPosting embedded in a job page, if any."""
    for m in re.finditer(r'<script[^>]*type="application/ld(?:\+|&#x2B;)json"[^>]*>(.*?)</script>', html_text, re.S):  # some sites escape the +
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        if isinstance(data, dict):
            items = data.get("@graph") or [data]
        else:
            items = data if isinstance(data, list) else []
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    return None


def next_flight_data(html_text: str) -> str:
    """Next.js app-router pages stream their data as self.__next_f.push([1, "..."]) chunks."""
    parts = []
    for chunk in re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', html_text, re.S):
        try:
            parts.append(json.loads(f'"{chunk}"'))
        except ValueError:
            continue
    return "".join(parts)


def extract_json_after(text: str, marker: str) -> object | None:
    """Decode the JSON value that follows `marker` (e.g. '"jobList":') in a larger blob."""
    at = text.find(marker)
    if at < 0:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text, at + len(marker))
    except ValueError:
        return None
    return value


US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip


def us_state(place: str) -> str | None:
    """'Denver, CO' / 'Colorado' / 'Aurora, Colorado, USA' → 'CO'."""
    names = {v.lower(): k for k, v in US_STATES.items()}
    for part in reversed([p.strip() for p in place.split(",")]):
        if part.upper() in US_STATES:
            return part.upper()
        if part.lower() in names:
            return names[part.lower()]
    return None
