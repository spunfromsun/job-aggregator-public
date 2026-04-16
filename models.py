from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, HttpUrl, field_validator


class JobPost(BaseModel):
    title: str
    company: str
    location: str
    is_remote: bool = False
    job_type: Optional[str] = None          # fulltime, contract, parttime, internship
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    currency: Optional[str] = None
    description: Optional[str] = None
    job_url: str                             # primary dedup key
    source: str                              # remoteok | jobicy | remotive | adzuna | reed
    date_posted: Optional[date] = None
    tags: list[str] = []

    @field_validator("job_type", mode="before")
    @classmethod
    def normalise_job_type(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        mapping = {
            "full_time": "fulltime",
            "full-time": "fulltime",
            "part_time": "parttime",
            "part-time": "parttime",
            "permanent": "fulltime",
            "contract": "contract",
            "contractor": "contract",
            "internship": "internship",
            "intern": "internship",
        }
        return mapping.get(v.lower().strip(), v.lower().strip())

    @property
    def salary_display(self) -> str:
        if self.salary_min is None and self.salary_max is None:
            return ""
        currency = self.currency or "USD"
        if self.salary_min and self.salary_max:
            return f"${self.salary_min:,}–${self.salary_max:,} {currency}"
        if self.salary_min:
            return f"${self.salary_min:,}+ {currency}"
        return f"up to ${self.salary_max:,} {currency}"


class SearchRequest(BaseModel):
    search_term: str
    location: Optional[str] = "remote"
    job_type: Optional[str] = "contract"
    is_remote: bool = True
    hours_old: Optional[int] = 24
    sources: list[str] = ["remoteok", "jobicy", "remotive", "adzuna", "reed"]
    keyword_blocklist: list[str] = []
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None


class SearchMeta(BaseModel):
    total: int
    sources: dict[str, int]
    run_at: datetime


class SearchResponse(BaseModel):
    jobs: list[JobPost]
    meta: SearchMeta
