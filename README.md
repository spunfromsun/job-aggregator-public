# Job Aggregator

A self-hosted job aggregation microservice that pulls listings from multiple remote-friendly job boards, deduplicates them, filters to contract/remote roles, and pushes new results into a Notion database — orchestrated by n8n on a daily schedule.

## Architecture

```
n8n (scheduler + orchestrator)
        │
        ▼  POST /search
FastAPI microservice  ──── fan-out ────▶  RemoteOK
        │                               ├─ Jobicy
        │                               ├─ Remotive
        │                               ├─ Adzuna
        │                               ├─ Reed
        │                               ├─ Himalayas
        │                               ├─ ai-jobs.net
        │                               ├─ Cord
        │                               └─ Indeed (via JobSpy)
        │
        ├── Rule-based filter (job_type, is_remote, hours_old, salary, blocklist)
        ├── SQLite deduplication (7-day rolling window)
        │
        ▼
Notion database (full page template per job)
```

## Features

- **9 job board sources** — 5 public APIs (RemoteOK, Jobicy, Remotive, Himalayas, Cord), 2 API-key sources (Adzuna, Reed), 1 scraper (ai-jobs.net), 1 via JobSpy (Indeed)
- **Concurrent fan-out** — all sources fetched in parallel via `asyncio.gather`
- **Rule-based filtering** — job type, remote flag, `hours_old` window, salary range, keyword blocklist
- **7-day SQLite deduplication** — jobs already seen are never re-sent to Notion
- **Dynamic search config** — all search parameters passed at runtime from n8n (no hardcoded keywords)
- **Structured Notion pages** — each job creates a full Notion page with properties + a pre-filled body template (notes, interview log, hiring manager info)
- **Systemd service** — runs as a persistent background service on the VPS
- **Health endpoint** — `GET /health` for uptime monitoring

## Tech Stack

| Component | Technology |
|---|---|
| Microservice | Python 3.11, FastAPI, uvicorn |
| HTTP client | httpx (async) |
| HTML scraping | BeautifulSoup4 |
| Indeed scraping | python-jobspy |
| Deduplication | aiosqlite (SQLite) |
| Orchestration | n8n (self-hosted, Docker) |
| Destination | Notion API |
| Hosting | VPS (Ubuntu), systemd |

## Setup

### 1. Clone and install

```bash
git clone https://github.com/<your-username>/job-aggregator.git
cd job-aggregator
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env and fill in your API keys
```

API keys required:
- **Adzuna** — free at [developer.adzuna.com](https://developer.adzuna.com/signup)
- **Reed** — free at [reed.co.uk/developers](https://www.reed.co.uk/developers)

The other 7 sources (RemoteOK, Jobicy, Remotive, Himalayas, Cord, ai-jobs.net, Indeed) require no API keys.

### 3. Run

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

### 4. Deploy as systemd service (Linux/VPS)

```bash
sudo cp job_aggregator.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable job_aggregator
sudo systemctl start job_aggregator
```

## API

### `POST /search`

```json
{
  "search_term": "AI Engineer OR Data Scientist OR AI automation",
  "location": "remote",
  "job_type": "contract",
  "is_remote": true,
  "hours_old": 24,
  "sources": ["remoteok", "jobicy", "remotive", "adzuna", "reed", "himalayas", "aijobs", "cord", "indeed"],
  "keyword_blocklist": [],
  "salary_min": null,
  "salary_max": null
}
```

Response:
```json
{
  "jobs": [
    {
      "title": "Senior AI Engineer",
      "company": "Acme Corp",
      "location": "Worldwide",
      "is_remote": true,
      "job_type": "contract",
      "salary_min": 120000,
      "salary_max": 160000,
      "currency": "USD",
      "description": "...",
      "job_url": "https://...",
      "source": "himalayas",
      "date_posted": "2026-04-23",
      "tags": ["AI", "Python"]
    }
  ],
  "meta": {
    "total": 12,
    "sources": {"himalayas": 3, "remoteok": 5, "indeed": 4},
    "run_at": "2026-04-23T08:00:00Z"
  }
}
```

### `GET /health`

```json
{"status": "ok"}
```

## Sources

| Source | Type | Auth | Notes |
|---|---|---|---|
| RemoteOK | Public JSON API | None | |
| Jobicy | Public JSON API | None | |
| Remotive | Public JSON API | None | |
| Himalayas | Public JSON API | None | Contractor filter, worldwide |
| Cord | Public JSON API | None | UK-focused, contract filter |
| ai-jobs.net | HTML scraper | None | BeautifulSoup, topic-based |
| Adzuna | REST API | App ID + Key | Global coverage |
| Reed | REST API | API Key | UK-focused |
| Indeed | Scraper (JobSpy) | None | Personal use only |

## n8n Workflow

The included `job_aggregator.service` systemd file runs the microservice. The n8n workflow:

1. **Schedule Trigger** — daily at 8am
2. **Set node** — search parameters (term, sources, hours_old, etc.)
3. **HTTP Request** — `POST http://<vps-ip>:8000/search`
4. **IF node** — check `total > 0`
5. **Code node** — split jobs array into individual items
6. **Notion node** — create a database page per job with full property mapping and body template

## Project Structure

```
job-aggregator/
├── main.py                  # FastAPI app — POST /search, GET /health
├── models.py                # Pydantic schemas: JobPost, SearchRequest, SearchResponse
├── dedup.py                 # SQLite 7-day rolling dedup
├── filters.py               # Rule-based filtering (job_type, remote, hours_old, salary, blocklist)
├── config.py                # Loads .env settings via pydantic-settings
├── requirements.txt
├── job_aggregator.service   # systemd unit file
├── .env.example             # Template — no real keys
└── sources/
    ├── remoteok.py
    ├── jobicy.py
    ├── remotive.py
    ├── himalayas.py
    ├── aijobs.py
    ├── cord.py
    ├── adzuna.py
    ├── reed.py
    └── indeed.py
```

## License

MIT
