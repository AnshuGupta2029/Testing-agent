# Autonomous testing agent (MVP)

    python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    playwright install chromium
    uvicorn app:app --env-file .env.example

Open http://127.0.0.1:8000 and start with the prefilled `/demo` URL.

AI journeys are optional: put a key for any OpenAI-compatible API in `.env.example` (or a copy of it).
Without a key, rule-based planning still runs.

Safety: run locally only (there is no login). Non-GET requests are blocked unless you allow
submissions. Risky labels (pay, delete and so on) are skipped, but that is a word filter, so use a test
environment. Credentials stay in memory, so retesting a login after a restart is not possible.

Limits: 8 pages, 50 tests, 7 minutes (top of `agent.py`).

Not in this version: React/Tailwind, OpenCV screenshot comparison, PostgreSQL.
Visual checks use page geometry. Heuristics can give false positives, so check the evidence.
