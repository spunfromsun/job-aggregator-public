"""
Job Aggregator — FastAPI microservice
Entry point: POST /search
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

import dedup
import filters
from models import JobPost, SearchRequest, SearchMeta, SearchResponse
from sources import adzuna, aijobs, cord, himalayas, indeed, jobicy, remoteok, remotive, reed

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Job Aggregator",
    description="Aggregates remote job listings from multiple sources into a unified feed.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # n8n runs on the same VPS; restrict this if exposed publicly
    allow_methods=["*"],
    allow_headers=["*"],
)

SOURCE_MAP = {
    "remoteok": remoteok.fetch,
    "jobicy": jobicy.fetch,
    "remotive": remotive.fetch,
    "adzuna": adzuna.fetch,
    "reed": reed.fetch,
    "himalayas": himalayas.fetch,
    "aijobs": aijobs.fetch,
    "cord": cord.fetch,
    "indeed": indeed.fetch,
}


@app.on_event("startup")
async def startup() -> None:
    purged = await dedup.purge_expired()
    logger.info("Startup: purged %d expired dedup records", purged)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/search", response_model=SearchResponse)
async def search(request: SearchRequest) -> SearchResponse:
    # Validate requested sources
    unknown = [s for s in request.sources if s not in SOURCE_MAP]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown sources: {unknown}")

    logger.info(
        "Search request — term=%r  sources=%s  job_type=%s  hours_old=%s",
        request.search_term,
        request.sources,
        request.job_type,
        request.hours_old,
    )

    # Fan out to all requested sources concurrently
    tasks = {source: SOURCE_MAP[source](request) for source in request.sources}
    raw_results: dict[str, list[JobPost]] = {}

    fetched = await asyncio.gather(*tasks.values(), return_exceptions=True)
    for source, result in zip(tasks.keys(), fetched):
        if isinstance(result, Exception):
            logger.error("Source %s raised an exception: %s", source, result)
            raw_results[source] = []
        else:
            raw_results[source] = result  # type: ignore[assignment]

    # Flatten all jobs
    all_jobs: list[JobPost] = [job for jobs in raw_results.values() for job in jobs]

    # Apply rule-based filters
    filtered = filters.apply(all_jobs, request)

    # Deduplicate against 7-day seen store
    urls = [j.job_url for j in filtered]
    new_urls = set(await dedup.filter_new(urls))
    new_jobs = [j for j in filtered if j.job_url in new_urls]

    # Mark new jobs as seen
    await dedup.mark_seen(list(new_urls))

    # Build per-source counts for meta
    source_counts: dict[str, int] = {s: 0 for s in request.sources}
    for job in new_jobs:
        source_counts[job.source] = source_counts.get(job.source, 0) + 1

    logger.info(
        "Search complete — %d new jobs from %d total (after filter+dedup)",
        len(new_jobs),
        len(all_jobs),
    )

    return SearchResponse(
        jobs=new_jobs,
        meta=SearchMeta(
            total=len(new_jobs),
            sources=source_counts,
            run_at=datetime.now(timezone.utc),
        ),
    )
