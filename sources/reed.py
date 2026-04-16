"""
Reed adapter — https://www.reed.co.uk/developers/jobseeker
Requires REED_API_KEY environment variable.
Reed uses HTTP Basic Auth: API key as username, empty password.

If key is not configured, this adapter returns an empty list and logs a warning.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import httpx

from config import settings
from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)

API_URL = "https://www.reed.co.uk/api/1.0/search"


async def fetch(request: SearchRequest) -> list[JobPost]:
    if not settings.reed_api_key:
        logger.warning("reed: REED_API_KEY not set — skipping")
        return []

    params: dict[str, Any] = {
        "keywords": request.search_term.replace(" OR ", " "),
        "resultsToTake": 100,
        "resultsToSkip": 0,
    }

    if request.is_remote:
        params["distanceFromLocation"] = 0
        # Reed doesn't have a pure remote filter; "remote" in keyword is the best approach
        params["keywords"] = f"remote {params['keywords']}"

    if request.job_type == "contract":
        params["permanent"] = "false"
        params["contract"] = "true"

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                API_URL,
                params=params,
                auth=(settings.reed_api_key, ""),
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.error("reed fetch failed: %s", exc)
        return []

    jobs_raw: list[dict] = data.get("results", [])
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
        raw.get("employerName", ""),
        raw.get("locationName", ""),
        raw.get("jobDescription", ""),
    ]).lower()
    return any(term in haystack for term in terms)


def _to_job_post(raw: dict[str, Any]) -> JobPost | None:
    try:
        date_posted = None
        if raw.get("date"):
            try:
                date_posted = datetime.strptime(raw["date"], "%d/%m/%Y").date()
            except ValueError:
                try:
                    date_posted = datetime.fromisoformat(raw["date"]).date()
                except ValueError:
                    pass

        job_id = raw.get("jobId", "")
        job_url = f"https://www.reed.co.uk/jobs/{job_id}" if job_id else raw.get("jobUrl", "")

        return JobPost(
            title=raw.get("jobTitle", "Unknown"),
            company=raw.get("employerName", "Unknown"),
            location=raw.get("locationName", "UK"),
            is_remote="remote" in raw.get("jobTitle", "").lower()
                      or "remote" in raw.get("jobDescription", "").lower(),
            job_type="contract" if raw.get("contract") else "fulltime" if raw.get("permanent") else None,
            salary_min=_to_int(raw.get("minimumSalary")),
            salary_max=_to_int(raw.get("maximumSalary")),
            currency="GBP",
            description=raw.get("jobDescription"),
            job_url=job_url,
            source="reed",
            date_posted=date_posted,
            tags=[],
        )
    except Exception as exc:
        logger.warning("reed: could not parse job — %s", exc)
        return None


def _to_int(value: Any) -> int | None:
    try:
        return int(float(value)) if value is not None else None
    except (ValueError, TypeError):
        return None
