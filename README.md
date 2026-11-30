# Florida Court Scraper API

Standalone HTTP API for searching supported court portals and downloading case documents.

## Setup

Use Python 3.10 or newer. From this directory, create and activate a virtual environment, then install dependencies:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` only when you need to change listener settings or provide optional county portal credentials / CAPTCHA service access. Keep `.env` private; it is excluded by `.gitignore`.

## Run

```powershell
python -m florida_api.server
```

The API listens on `http://127.0.0.1:8500` by default. Open `/docs` for the interactive API, `/health` for the health check, and `/api/counties` for supported county aliases. Submit a case to `POST /api/scrape/florida` with `case_id` and `county`; downloaded documents are written under `downloaded_files/` by default.

Court portal access, browser availability, and county-specific account requirements can affect scrape results. The `client.py` script provides a small command-line client, for example `python florida_api/client.py --action health`.
