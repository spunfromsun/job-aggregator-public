"""
ai-jobs.net adapter — https://aijobs.net
No public API; uses HTML scraping with BeautifulSoup.
Topic IDs are resolved dynamically at runtime via the autocomplete endpoint.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, timedelta
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)

BASE_URL = "https://aijobs.net"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; job-aggregator/1.0; personal use)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
AUTOCOMPLETE_URL = f"{BASE_URL}/ac/topic/"


async def fetch(request: SearchRequest) -> list[JobPost]:
    search_terms = [t.strip() for t in request.search_term.replace(" OR ", "|").split("|")]
    results: list[JobPost] = []

    try:
        async with httpx.AsyncClient(timeout=15, headers=HEADERS, follow_redirects=True) as client:
            # Resolve topic IDs for each search term dynamically
            topic_ids: list[int] = []
            for term in search_terms:
                ids = await _resolve_topic_ids(client, term)
                topic_ids.extend(ids)
                await asyncio.sleep(0.3)  # polite delay between lookups

            topic_ids = list(dict.fromkeys(topic_ids))  # deduplicate, preserve order

            if not topic_ids:
                logger.warning("aijobs: no topic IDs resolved for search terms %r", search_terms)
                return []

            # Fetch the listing page with all resolved topic IDs
            params: list[tuple[str, Any]] = [("topics", tid) for tid in topic_ids]
            if request.is_remote:
                params.append(("remote", "true"))

            resp = await client.get(BASE_URL + "/", params=params)
            resp.raise_for_status()

            soup = BeautifulSoup(resp.text, "html.parser")
            cards = soup.select("li.d-flex.justify-content-between.position-relative")

            for card in cards:
                job = _parse_card(card)
                if job:
                    results.append(job)

    except Exception as exc:
        logger.error("aijobs fetch failed: %s", exc)

    return results


async def _resolve_topic_ids(client: httpx.AsyncClient, keyword: str) -> list[int]:
    """Call the autocomplete endpoint to map a keyword to topic IDs."""
    try:
        resp = await client.get(AUTOCOMPLETE_URL, params={"q": keyword})
        resp.raise_for_status()
        data = resp.json()
        return [item["pk"] for item in data.get("results", [])]
    except Exception as exc:
        logger.warning("aijobs: topic lookup failed for %r — %s", keyword, exc)
        return []


def _parse_card(card: Tag) -> JobPost | None:
    try:
        # Title and job URL
        title_el = card.select_one("a.font-monospace.fw-bold")
        if not title_el:
            return None
        title = title_el.get_text(strip=True)
        relative_url = title_el.get("href", "")
        job_url = BASE_URL + relative_url if relative_url.startswith("/") else relative_url

        # Company name — typically in a smaller text near the title
        company_el = card.select_one("span.text-muted, a[href^='/company/']")
        company = company_el.get_text(strip=True) if company_el else "Unknown"

        # Location
        location_divs = card.select(".text-end div")
        location = location_divs[1].get_text(strip=True) if len(location_divs) > 1 else "Remote"

        # Remote indicator — green "R" badge
        is_remote = bool(card.select_one("span.text-bg-success"))

        # Salary — first success or secondary badge
        salary_el = card.select_one("span.text-bg-success, span.text-bg-secondary")
        salary_text = salary_el.get_text(strip=True) if salary_el else None
        salary_min, salary_max, currency = _parse_salary(salary_text)

        # Job type — secondary badge text
        job_type_el = card.select_one("span.text-bg-secondary")
        job_type_raw = job_type_el.get_text(strip=True) if job_type_el else None

        # Date posted — relative string like "6h ago", "2d ago"
        posted_el = card.select_one("div.text-muted")
        posted_text = posted_el.get_text(strip=True) if posted_el else None
        date_posted = _parse_relative_date(posted_text)

        return JobPost(
            title=title,
            company=company,
            location=location if location else "Remote",
            is_remote=is_remote,
            job_type=job_type_raw,
            salary_min=salary_min,
            salary_max=salary_max,
            currency=currency,
            description=None,  # description requires a separate detail page fetch
            job_url=job_url,
            source="aijobs",
            date_posted=date_posted,
            tags=[],
        )
    except Exception as exc:
        logger.warning("aijobs: could not parse card — %s", exc)
        return None


def _parse_salary(text: str | None) -> tuple[int | None, int | None, str | None]:
    if not text:
        return None, None, None
    # Detect currency symbol
    currency = None
    if "$" in text:
        currency = "USD"
    elif "£" in text:
        currency = "GBP"
    elif "€" in text:
        currency = "EUR"
    numbers = re.findall(r"\d[\d,]*", text)
    clean = [int(n.replace(",", "")) for n in numbers]
    if len(clean) >= 2:
        return clean[0], clean[1], currency
    if len(clean) == 1:
        return clean[0], None, currency
    return None, None, currency


def _parse_relative_date(text: str | None) -> date | None:
    """Convert strings like '6h ago', '2d ago', '3w ago' to a date."""
    if not text:
        return None
    text = text.lower()
    today = date.today()
    match = re.search(r"(\d+)\s*([hdwm])", text)
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    if unit == "h":
        return today - timedelta(hours=amount)
    if unit == "d":
        return today - timedelta(days=amount)
    if unit == "w":
        return today - timedelta(weeks=amount)
    if unit == "m":
        return today - timedelta(days=amount * 30)
    return None
