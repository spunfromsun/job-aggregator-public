"""
Remotive adapter — https://remotive.com/api/remote-jobs
Public API, no authentication required.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import httpx

from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)

API_URL = "https://remotive.com/api/remote-jobs"
HEADERS = {"User-Agent": "job-aggregator/1.0 (personal use)"}


async def fetch(request: SearchRequest) -> list[JobPost]:
    # Remotive supports ?search= and ?category= params
    params: dict[str, Any] = {
        "search": request.search_term.replace(" OR ", " "),
        "limit": 100,
    }

    try:
        async with httpx.AsyncClient(timeout=15, headers=HEADERS) as client:
            resp = await client.get(API_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.error("remotive fetch failed: %s", exc)
        return []

    jobs_raw: list[dict] = data.get("jobs", [])
    search_terms = [t.strip().lower() for t in request.search_term.replace(" OR ", "|").split("|")]

    results: list[JobPost] = []
    for raw in jobs_raw:
        if not _matches(raw, search_terms):
            continue
        job = _to_job_post(raw)
        if job:
            results.append(job)

    return results


def _matches(raw: dict[str, Any], terms: list[str]) -> bool:
    haystack = " ".join([
        raw.get("title", ""),
        raw.get("company_name", ""),
        raw.get("category", ""),
        raw.get("candidate_required_location", ""),
        raw.get("description", ""),
    ]).lower()
    return any(term in haystack for term in terms)


def _to_job_post(raw: dict[str, Any]) -> JobPost | None:
    try:
        date_posted = None
        if raw.get("publication_date"):
            try:
                date_posted = datetime.fromisoformat(
                    raw["publication_date"].replace("Z", "+00:00")
                ).date()
            except ValueError:
                pass

        salary_min, salary_max = _parse_salary(raw.get("salary"))

        tags = raw.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]

        return JobPost(
            title=raw.get("title", "Unknown"),
            company=raw.get("company_name", "Unknown"),
            location=raw.get("candidate_required_location") or "Remote",
            is_remote=True,
            job_type=raw.get("job_type"),
            salary_min=salary_min,
            salary_max=salary_max,
            currency=None,
            description=raw.get("description"),
            job_url=raw.get("url", ""),
            source="remotive",
            date_posted=date_posted,
            tags=[str(t) for t in tags if t],
        )
    except Exception as exc:
        logger.warning("remotive: could not parse job — %s", exc)
        return None


def _parse_salary(salary_str: Any) -> tuple[int | None, int | None]:
    """Attempt to extract min/max integers from a salary string like '$80,000 - $100,000'."""
    if not salary_str or not isinstance(salary_str, str):
        return None, None
    import re
    numbers = re.findall(r"\d[\d,]*", salary_str)
    clean = [int(n.replace(",", "")) for n in numbers]
    if len(clean) >= 2:
        return clean[0], clean[1]
    if len(clean) == 1:
        return clean[0], None
    return None, None
