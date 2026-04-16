"""
Jobicy adapter — https://jobicy.com/api/v2/remote-jobs
Public API, no authentication required.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import httpx

from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)

API_URL = "https://jobicy.com/api/v2/remote-jobs"
HEADERS = {"User-Agent": "job-aggregator/1.0 (personal use)"}


async def fetch(request: SearchRequest) -> list[JobPost]:
    # Jobicy supports ?tag= and ?industry= query params
    # We use the first search term as the tag query for best results
    primary_term = request.search_term.split(" OR ")[0].strip()

    params: dict[str, Any] = {
        "count": 50,
        "tag": primary_term,
    }

    try:
        async with httpx.AsyncClient(timeout=15, headers=HEADERS) as client:
            resp = await client.get(API_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.error("jobicy fetch failed: %s", exc)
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
        raw.get("jobTitle", ""),
        raw.get("companyName", ""),
        raw.get("jobIndustry", ""),
        raw.get("jobType", ""),
        raw.get("jobDescription", ""),
    ]).lower()
    return any(term in haystack for term in terms)


def _to_job_post(raw: dict[str, Any]) -> JobPost | None:
    try:
        date_posted = None
        if raw.get("pubDate"):
            try:
                date_posted = datetime.strptime(raw["pubDate"], "%Y-%m-%d %H:%M:%S").date()
            except ValueError:
                pass

        salary_min, salary_max, currency = _parse_salary(raw.get("annualSalaryMin"), raw.get("annualSalaryMax"), raw.get("salaryCurrency"))

        return JobPost(
            title=raw.get("jobTitle", "Unknown"),
            company=raw.get("companyName", "Unknown"),
            location=raw.get("jobGeo") or "Remote",
            is_remote=True,
            job_type=raw.get("jobType"),
            salary_min=salary_min,
            salary_max=salary_max,
            currency=currency,
            description=raw.get("jobDescription"),
            job_url=raw.get("url", ""),
            source="jobicy",
            date_posted=date_posted,
            tags=_parse_tags(raw.get("jobIndustry")),
        )
    except Exception as exc:
        logger.warning("jobicy: could not parse job — %s", exc)
        return None


def _parse_salary(
    min_val: Any, max_val: Any, currency: Any
) -> tuple[int | None, int | None, str | None]:
    def to_int(v: Any) -> int | None:
        try:
            return int(float(v)) if v else None
        except (ValueError, TypeError):
            return None

    return to_int(min_val), to_int(max_val), str(currency) if currency else None


def _parse_tags(industry: Any) -> list[str]:
    if not industry:
        return []
    if isinstance(industry, list):
        flat = []
        for item in industry:
            if isinstance(item, list):
                flat.extend(str(i) for i in item)
            else:
                flat.append(str(item))
        return flat
    return [str(industry)]
