"""
Rule-based post-processing filters applied after source adapters return results.
All filters are opt-in based on what the caller includes in SearchRequest.
"""

from __future__ import annotations

from datetime import date, timedelta

from models import JobPost, SearchRequest


def apply(jobs: list[JobPost], request: SearchRequest) -> list[JobPost]:
    """Apply all configured filters in sequence. Returns filtered list."""
    jobs = _filter_by_hours_old(jobs, request)
    jobs = _filter_by_job_type(jobs, request)
    jobs = _filter_by_salary(jobs, request)
    jobs = _filter_by_blocklist(jobs, request)
    jobs = _filter_empty_urls(jobs)
    return jobs


def _filter_by_hours_old(jobs: list[JobPost], request: SearchRequest) -> list[JobPost]:
    if not request.hours_old:
        return jobs
    cutoff = date.today() - timedelta(days=max(1, request.hours_old // 24))
    result = []
    for job in jobs:
        # If we have no date, give it the benefit of the doubt and include it
        if job.date_posted is None or job.date_posted >= cutoff:
            result.append(job)
    return result


def _filter_by_job_type(jobs: list[JobPost], request: SearchRequest) -> list[JobPost]:
    if not request.job_type:
        return jobs
    target = request.job_type.lower().strip()
    result = []
    for job in jobs:
        # Include if job_type matches OR if source didn't provide a job_type
        if job.job_type is None or job.job_type == target:
            result.append(job)
    return result


def _filter_by_salary(jobs: list[JobPost], request: SearchRequest) -> list[JobPost]:
    result = []
    for job in jobs:
        if request.salary_min and job.salary_max is not None:
            if job.salary_max < request.salary_min:
                continue
        if request.salary_max and job.salary_min is not None:
            if job.salary_min > request.salary_max:
                continue
        result.append(job)
    return result


def _filter_by_blocklist(jobs: list[JobPost], request: SearchRequest) -> list[JobPost]:
    if not request.keyword_blocklist:
        return jobs
    blocklist = [kw.lower().strip() for kw in request.keyword_blocklist]
    result = []
    for job in jobs:
        haystack = f"{job.title} {job.description or ''}".lower()
        if not any(blocked in haystack for blocked in blocklist):
            result.append(job)
    return result


def _filter_empty_urls(jobs: list[JobPost]) -> list[JobPost]:
    return [j for j in jobs if j.job_url and j.job_url.startswith("http")]
