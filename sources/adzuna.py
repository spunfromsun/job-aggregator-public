"""
Adzuna adapter — https://developer.adzuna.com
Requires ADZUNA_APP_ID and ADZUNA_API_KEY environment variables.
Free tier: 250 requests/month.

If keys are not configured, this adapter returns an empty list and logs a warning.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import httpx

from config import settings
from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)

API_BASE = "https://api.adzuna.com/v1/api/jobs"
# Adzuna requires a country code in the URL path.
# "gb" covers the most remote/international roles alongside "us".
COUNTRIES = ["us", "gb"]


async def fetch(request: SearchRequest) -> list[JobPost]:
    if not settings.adzuna_app_id or not settings.adzuna_api_key:
        logger.warning("adzuna: ADZUNA_APP_ID or ADZUNA_API_KEY not set — skipping")
        return []

    results: list[JobPost] = []

    async with httpx.AsyncClient(timeout=15) as client:
        for country in COUNTRIES:
            jobs = await _fetch_country(client, country, request)
            results.extend(jobs)

    # Deduplicate across countries by URL
    seen: set[str] = set()
    unique: list[JobPost] = []
    for job in results:
        if job.job_url not in seen:
            seen.add(job.job_url)
            unique.append(job)

    return unique


async def _fetch_country(
    client: httpx.AsyncClient, country: str, request: SearchRequest
) -> list[JobPost]:
    params: dict[str, Any] = {
        "app_id": settings.adzuna_app_id,
        "app_key": settings.adzuna_api_key,
        "results_per_page": 50,
        "what": request.search_term.replace(" OR ", " "),
        "content-type": "application/json",
        "sort_by": "date",
    }

    if request.is_remote:
        params["what_and"] = "remote"

    if request.job_type and request.job_type == "contract":
        params["contract"] = 1

    url = f"{API_BASE}/{country}/search/1"

    try:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        logger.error("adzuna [%s] fetch failed: %s", country, exc)
        return []

    jobs_raw: list[dict] = data.get("results", [])
    return [j for j in (_to_job_post(raw, country) for raw in jobs_raw) if j]


def _to_job_post(raw: dict[str, Any], country: str) -> JobPost | None:
    try:
        date_posted = None
        if raw.get("created"):
            try:
                date_posted = datetime.fromisoformat(
                    raw["created"].replace("Z", "+00:00")
                ).date()
            except ValueError:
                pass

        location_parts: list[str] = raw.get("location", {}).get("area", [])
        location = ", ".join(location_parts[-2:]) if location_parts else country.upper()

        currency = "GBP" if country == "gb" else "USD"

        return JobPost(
            title=raw.get("title", "Unknown"),
            company=raw.get("company", {}).get("display_name", "Unknown"),
            location=location,
            is_remote="remote" in raw.get("title", "").lower()
                      or "remote" in raw.get("description", "").lower(),
            job_type="contract" if raw.get("contract_type") == "contract" else None,
            salary_min=_to_int(raw.get("salary_min")),
            salary_max=_to_int(raw.get("salary_max")),
            currency=currency,
            description=raw.get("description"),
            job_url=raw.get("redirect_url", ""),
            source="adzuna",
            date_posted=date_posted,
            tags=[raw.get("category", {}).get("label", "")],
        )
    except Exception as exc:
        logger.warning("adzuna: could not parse job — %s", exc)
        return None


def _to_int(value: Any) -> int | None:
    try:
        return int(float(value)) if value is not None else None
    except (ValueError, TypeError):
        return None
