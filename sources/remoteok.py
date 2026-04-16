"""
RemoteOK adapter — https://remoteok.com/api
Public API, no authentication required.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)

API_URL = "https://remoteok.com/api"
HEADERS = {"User-Agent": "job-aggregator/1.0 (personal use)"}


async def fetch(request: SearchRequest) -> list[JobPost]:
    try:
        async with httpx.AsyncClient(timeout=15, headers=HEADERS) as client:
            resp = await client.get(API_URL)
            resp.raise_for_status()
            data: list[dict] = resp.json()
    except Exception as exc:
        logger.error("remoteok fetch failed: %s", exc)
        return []

    # First element is a metadata object, not a job — skip it
    jobs_raw = [item for item in data if isinstance(item, dict) and item.get("id")]

    results: list[JobPost] = []
    search_terms = [t.strip().lower() for t in request.search_term.replace(" OR ", "|").split("|")]

    for raw in jobs_raw:
        if not _matches(raw, search_terms):
            continue
        job = _to_job_post(raw)
        if job:
            results.append(job)

    return results


def _matches(raw: dict[str, Any], terms: list[str]) -> bool:
    haystack = " ".join([
        raw.get("position", ""),
        raw.get("company", ""),
        " ".join(raw.get("tags", [])),
        raw.get("description", ""),
    ]).lower()
    return any(term in haystack for term in terms)


def _to_job_post(raw: dict[str, Any]) -> JobPost | None:
    try:
        date_posted = None
        if raw.get("date"):
            try:
                date_posted = datetime.fromisoformat(
                    raw["date"].replace("Z", "+00:00")
                ).date()
            except ValueError:
                pass

        return JobPost(
            title=raw.get("position", "Unknown"),
            company=raw.get("company", "Unknown"),
            location=raw.get("location") or "Remote",
            is_remote=True,
            job_type="contract" if raw.get("contract") else None,
            salary_min=_parse_salary(raw.get("salary_min")),
            salary_max=_parse_salary(raw.get("salary_max")),
            currency="USD",
            description=raw.get("description"),
            job_url=raw.get("url") or f"https://remoteok.com/remote-jobs/{raw.get('id')}",
            source="remoteok",
            date_posted=date_posted,
            tags=[str(t) for t in raw.get("tags", [])],
        )
    except Exception as exc:
        logger.warning("remoteok: could not parse job %s — %s", raw.get("id"), exc)
        return None


def _parse_salary(value: Any) -> int | None:
    try:
        return int(value) if value else None
    except (ValueError, TypeError):
        return None
