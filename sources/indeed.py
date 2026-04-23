"""
Indeed adapter — via python-jobspy (https://github.com/cullenwatson/JobSpy)
scrape_jobs() is synchronous; we wrap it in run_in_executor to avoid
blocking the FastAPI event loop.

NOTE: job_type and hours_old are mutually exclusive in JobSpy's Indeed scraper.
We use job_type="contract" + is_remote=True. If you need hours_old filtering
instead, swap to the hours_old param and remove job_type/is_remote.
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import date
from functools import partial
from typing import Any

from models import JobPost, SearchRequest

logger = logging.getLogger(__name__)


async def fetch(request: SearchRequest) -> list[JobPost]:
    try:
        from jobspy import scrape_jobs  # type: ignore[import]
    except ImportError:
        logger.error("indeed: python-jobspy is not installed — run: pip install python-jobspy")
        return []

    search_terms = [t.strip() for t in request.search_term.replace(" OR ", "|").split("|")]
    results: list[JobPost] = []

    loop = asyncio.get_event_loop()

    for term in search_terms:
        fn = partial(
            scrape_jobs,
            site_name=["indeed"],
            search_term=term,
            location=request.location or "remote",
            job_type="contract",
            is_remote=True,
            results_wanted=25,
            country_indeed="USA",
            description_format="markdown",
            verbose=0,
        )
        try:
            df = await loop.run_in_executor(None, fn)
        except Exception as exc:
            logger.error("indeed: scrape_jobs failed for term %r — %s", term, exc)
            continue

        if df is None or df.empty:
            continue

        # Replace pandas NaN with None for safe serialisation
        df = df.where(df.notna(), None)

        for _, row in df.iterrows():
            job = _row_to_job_post(row)
            if job:
                results.append(job)

    # Deduplicate by URL across terms
    seen: set[str] = set()
    unique: list[JobPost] = []
    for job in results:
        if job.job_url not in seen:
            seen.add(job.job_url)
            unique.append(job)

    return unique


def _row_to_job_post(row: Any) -> JobPost | None:
    try:
        job_url = row.get("job_url") or ""
        if not job_url:
            return None

        # Build location string from nested location object or plain string
        location_val = row.get("location")
        if isinstance(location_val, dict):
            parts = [location_val.get("city"), location_val.get("state"), location_val.get("country")]
            location = ", ".join(p for p in parts if p) or "Remote"
        elif isinstance(location_val, str):
            location = location_val
        else:
            location = "Remote"

        # Salary
        salary_min = _to_int(row.get("min_amount"))
        salary_max = _to_int(row.get("max_amount"))
        currency = row.get("currency") or "USD"

        # Date posted — JobSpy returns a date object or None
        date_posted = row.get("date_posted")
        if date_posted and not isinstance(date_posted, date):
            try:
                date_posted = date_posted.date() if hasattr(date_posted, "date") else None
            except Exception:
                date_posted = None

        description = row.get("description") or None
        if isinstance(description, float) and math.isnan(description):
            description = None

        return JobPost(
            title=row.get("title") or "Unknown",
            company=row.get("company") or "Unknown",
            location=location,
            is_remote=bool(row.get("is_remote")),
            job_type="contract",
            salary_min=salary_min,
            salary_max=salary_max,
            currency=currency,
            description=description,
            job_url=str(job_url),
            source="indeed",
            date_posted=date_posted if isinstance(date_posted, date) else None,
            tags=[],
        )
    except Exception as exc:
        logger.warning("indeed: could not parse row — %s", exc)
        return None


def _to_int(val: Any) -> int | None:
    try:
        if val is None:
            return None
        f = float(val)
        if math.isnan(f):
            return None
        return int(f)
    except (TypeError, ValueError):
        return None
