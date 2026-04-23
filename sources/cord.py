"""
Cord adapter — https://cord.com
Public JSON API, no authentication required.
Endpoint: GET /api/v2/public/search (paginated, 12 items/page)
Detail:   GET /api/v2/public/position/{listingID}
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

import httpx

from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)

BASE_URL = "https://cord.com"
SEARCH_URL = f"{BASE_URL}/api/v2/public/search"
DETAIL_URL = f"{BASE_URL}/api/v2/public/position"
PAGE_SIZE = 12  # Cord's fixed page size
HEADERS = {"User-Agent": "job-aggregator/1.0 (personal use)"}


async def fetch(request: SearchRequest) -> list[JobPost]:
    search_terms = [t.strip().lower() for t in request.search_term.replace(" OR ", "|").split("|")]
    results: list[JobPost] = []

    try:
        async with httpx.AsyncClient(timeout=15, headers=HEADERS) as client:
            for term in search_terms:
                jobs = await _fetch_term(client, term, request)
                results.extend(jobs)
                await asyncio.sleep(0.5)  # polite delay between term searches
    except Exception as exc:
        logger.error("cord fetch failed: %s", exc)

    # Deduplicate by listingID across terms
    seen: set[str] = set()
    unique: list[JobPost] = []
    for job in results:
        if job.job_url not in seen:
            seen.add(job.job_url)
            unique.append(job)

    return unique


async def _fetch_term(
    client: httpx.AsyncClient,
    term: str,
    request: SearchRequest,
) -> list[JobPost]:
    results: list[JobPost] = []
    page = 0

    while True:
        params: dict[str, Any] = {
            "jobTitle": term,
            "remoteWorking": "remote",
            "jobType": "Contract",
            "page": page,
        }

        try:
            resp = await client.get(SEARCH_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning("cord: search page %d failed for %r — %s", page, term, exc)
            break

        listings = data.get("data", {}).get("values", [])
        if not listings:
            break

        for listing in listings:
            # Optionally fetch description from detail endpoint
            listing_id = listing.get("listingID")
            description = await _fetch_description(client, listing_id) if listing_id else None

            job = _to_job_post(listing, description)
            if job:
                results.append(job)
            await asyncio.sleep(0.2)  # polite delay per detail fetch

        # Fewer than PAGE_SIZE means last page
        if len(listings) < PAGE_SIZE:
            break
        page += 1

    return results


async def _fetch_description(client: httpx.AsyncClient, listing_id: int) -> str | None:
    try:
        resp = await client.get(f"{DETAIL_URL}/{listing_id}")
        resp.raise_for_status()
        data = resp.json()
        # Description lives at data.data.description or similar path
        return (
            data.get("data", {}).get("description")
            or data.get("data", {}).get("jobDescription")
            or None
        )
    except Exception as exc:
        logger.debug("cord: detail fetch failed for listing %s — %s", listing_id, exc)
        return None


def _to_job_post(raw: dict[str, Any], description: str | None) -> JobPost | None:
    try:
        date_posted = None
        if raw.get("datePosted"):
            try:
                date_posted = datetime.fromisoformat(
                    raw["datePosted"].replace("Z", "+00:00")
                ).date()
            except ValueError:
                pass

        salary_min = _to_int(raw.get("salaryMin"))
        salary_max = _to_int(raw.get("salaryMax"))
        currency = raw.get("currency") or "GBP"

        remote_list: list[str] = raw.get("remote", [])
        is_remote = "remote" in [r.lower() for r in remote_list]

        location = raw.get("locationCity") or raw.get("companyLocation") or "Remote"

        listing_id = raw.get("listingID")
        job_url = f"{BASE_URL}/jobs/{listing_id}" if listing_id else ""

        skills: list[str] = raw.get("primarySkills", [])

        return JobPost(
            title=raw.get("position", "Unknown"),
            company=raw.get("companyName", "Unknown"),
            location=location,
            is_remote=is_remote,
            job_type="contract",
            salary_min=salary_min,
            salary_max=salary_max,
            currency=currency,
            description=description,
            job_url=job_url,
            source="cord",
            date_posted=date_posted,
            tags=skills,
        )
    except Exception as exc:
        logger.warning("cord: could not parse listing — %s", exc)
        return None


def _to_int(val: Any) -> int | None:
    try:
        return int(float(val)) if val is not None else None
    except (TypeError, ValueError):
        return None
