"""
Himalayas adapter — https://himalayas.app/jobs/api
Public JSON API, no authentication required.
Docs / OpenAPI spec: https://himalayas.app/docs/openapi.json
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import httpx

from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)

API_URL = "https://himalayas.app/jobs/api/search"
HEADERS = {"User-Agent": "job-aggregator/1.0 (personal use)"}
PAGE_SIZE = 20  # Himalayas hard cap per request


async def fetch(request: SearchRequest) -> list[JobPost]:
    search_terms = [t.strip().lower() for t in request.search_term.replace(" OR ", "|").split("|")]
    results: list[JobPost] = []

    try:
        async with httpx.AsyncClient(timeout=15, headers=HEADERS) as client:
            page = 1
            while True:
                params: dict[str, Any] = {
                    "q": request.search_term.replace(" OR ", " "),
                    "employment_type": "Contractor",
                    "worldwide": "true",
                    "sort": "recent",
                    "page": page,
                }
                resp = await client.get(API_URL, params=params)
                if resp.status_code == 429:
                    logger.warning("himalayas: rate limited (429), stopping pagination")
                    break
                resp.raise_for_status()
                data = resp.json()

                jobs_raw: list[dict] = data.get("jobs", [])
                if not jobs_raw:
                    break

                for raw in jobs_raw:
                    if not _matches(raw, search_terms):
                        continue
                    job = _to_job_post(raw)
                    if job:
                        results.append(job)

                # Himalayas returns up to PAGE_SIZE per page; fewer means last page
                if len(jobs_raw) < PAGE_SIZE:
                    break
                page += 1

    except Exception as exc:
        logger.error("himalayas fetch failed: %s", exc)

    return results


def _matches(raw: dict[str, Any], terms: list[str]) -> bool:
    haystack = " ".join([
        raw.get("title", ""),
        raw.get("companyName", ""),
        raw.get("excerpt", ""),
        " ".join(raw.get("category", [])),
    ]).lower()
    return any(term in haystack for term in terms)


def _to_job_post(raw: dict[str, Any]) -> JobPost | None:
    try:
        date_posted = None
        if raw.get("pubDate"):
            try:
                date_posted = datetime.fromisoformat(
                    raw["pubDate"].replace("Z", "+00:00")
                ).date()
            except ValueError:
                pass

        salary_min = _to_int(raw.get("minSalary"))
        salary_max = _to_int(raw.get("maxSalary"))

        restrictions = raw.get("locationRestrictions") or []
        location = ", ".join(restrictions) if restrictions else "Worldwide"

        return JobPost(
            title=raw.get("title", "Unknown"),
            company=raw.get("companyName", "Unknown"),
            location=location,
            is_remote=True,
            job_type="contract",
            salary_min=salary_min,
            salary_max=salary_max,
            currency=raw.get("currency") or "USD",
            description=raw.get("excerpt") or raw.get("description"),
            job_url=raw.get("applicationLink", ""),
            source="himalayas",
            date_posted=date_posted,
            tags=raw.get("category", []),
        )
    except Exception as exc:
        logger.warning("himalayas: could not parse job — %s", exc)
        return None


def _to_int(val: Any) -> int | None:
    try:
        return int(float(val)) if val is not None else None
    except (TypeError, ValueError):
        return None
