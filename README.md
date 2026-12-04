# SignalWatch

Portfolio project by Sanjeev Kumar, a 2026 computer science graduate. SignalWatch is a small misinformation analysis desk: paste a claim, a URL, or an image, and the app returns a verdict, a risk score, the signals behind that score, and any matching fact-check rows it can find.

It is an explainable prototype. It is not a production fact-checker, and this repository does not report accuracy, users, or a deployment.

## Problem

Online claims move faster than a person can check them one by one. The useful question is not only "true or false?" but which signals fired: sensational wording, a known weak source, a contradicting fact check, a mismatched image, or several posts that look like the same story. SignalWatch keeps those signals in one place and shows its working.

## Features

- Text, URL, or image input. URLs are fetched only when the address is public HTTP(S); private and link-local targets are rejected, including after a redirect.
- A local heuristic that always runs without API keys. It combines linguistic cues, a hand-maintained source list, and evidence stance. Thumbs-up and thumbs-down votes rescale those three weights slightly for later local scores.
- An optional Groq / LangGraph agent (Llama 3.3 by default) that may search fact checks, the web, and a domain tool, then submit a verdict. If the key is missing or the agent fails, the local heuristic is used and the result says so. A failure is not labeled "Likely False".
- Fact-check lookup through the Google Fact Check Tools API when `GOOGLE_FACT_CHECK_API_KEY` is set. Otherwise a bundled keyword index of a few published fact checks is used, and the UI marks those rows as a bundled index.
- Optional Gemini claim extraction, explanations, image-context notes, and embeddings. Without a Gemini key, extraction is a local sentence split, explanations are rule-based, images are stored as "analysis unavailable" and do not change the score, and clustering uses TF-IDF.
- A starter domain classifier (TLS, RDAP, and lexical features) used only when the agent calls that tool. It is fit on 12 hand-written rows in `backend/services/domain_reputation.py`. The local path uses the source list instead.
- Claim clusters and 1-hour, 6-hour, and 24-hour counts from SQLite timestamps.
- A viral-propagation number from a fixed formula in `backend/services/asm.py`. It is not fit to observed spread.
- Persistent anonymous feedback, CSV and JSON export, and a server-sent event stream. The feed and early-warning pages reload when that stream reports a change.
- A Flask interface on port 5000 and a FastAPI service on port 8080, with `/health/live`, `/health/ready`, and interactive API docs at `/docs`.

## Architecture

```mermaid
flowchart LR
  user[Browser] --> flask[Flask UI :5000]
  flask --> api[FastAPI :8080]
  api --> ingest[Text, public URL, or image]
  ingest --> claim[Claim extraction]
  claim --> route{Groq key set?}
  route -->|yes| agent[LangGraph agent]
  route -->|no or agent error| local[Local heuristic]
  agent --> groq[Groq chat model]
  agent --> tools[Fact check, web search, domain tool]
  local --> signals[Language, source list, evidence stance]
  local --> index[Google Fact Check API or bundled index]
  agent --> db[(SQLite)]
  local --> db
  db --> flask
```

## Stack

- Python 3.12 (the version CI installs these dependency pins on)
- FastAPI and Uvicorn for the API
- Flask and Jinja2 for the server-rendered UI
- SQLite
- Optional: Groq via LangGraph, Google Gemini, Google Fact Check Tools
- scikit-learn TF-IDF for offline clustering
- XGBoost only for the starter domain classifier

## Project structure

```text
backend/
  main.py                  API routes
  config.py                Environment variables
  database.py              SQLite schema and migrations
  seed.py                  Optional illustrative rows
  services/
    analysis.py            Agent or local heuristic, then storage
    agent.py               LangGraph investigator
    veracity.py            Local risk score and feedback weights
    retriever.py           Fact-check API and bundled index
    ingestion.py           Cleanup and public-URL fetch
    claim_extractor.py     Gemini or sentence fallback
    explainer.py           Gemini or rule-based highlights
    clustering.py          Cosine clusters, embeddings or TF-IDF
    domain_reputation.py   Starter domain classifier
    multimodal.py          Gemini image context, or an explicit unavailable result
    asm.py                 Viral-propagation formula
frontend/
  app.py                   Flask UI and API client
  templates/               Jinja pages
  static/                  CSS and browser scripts
tests/
  unit/                    Scoring, API, and safety tests
  e2e/                     Browser flows against a stubbed agent
  run_tests.py             Starts both servers and runs the e2e suite
.github/workflows/ci.yml   Lint, unit tests, and e2e
.env.example               Documented configuration
requirements.txt
requirements-dev.txt
```

## Setup

Create a virtual environment and install dependencies.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` only on your machine. None of the API keys are required. Leave them blank to use the local heuristic, the bundled fact-check index, and TF-IDF clustering. `backend/config.py` reads the repository-root `.env` first, then `backend/.env` for any keys that are still empty. Do not commit `.env`, SQLite files, or logs.

`SEED_DEMO_DATA` defaults to false. Set it to `true` only if you want the hand-written example claims in `backend/seed.py` loaded into an empty database. Those rows are illustrations for the UI, not a sample of real incidents.

## Run

In one terminal, from the repository root:

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8080
```

In a second terminal, with the same virtual environment:

```bash
python frontend/app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). API docs are at [http://127.0.0.1:8080/docs](http://127.0.0.1:8080/docs). Health checks are `/health/live` and `/health/ready` on port 8080.

The Flask app waits up to 90 seconds for `/analyze`, which is enough for a short agent run. The local path returns without calling a model.

## Usage

Submit a claim in the browser, or call the API directly:

```bash
curl -s -X POST http://127.0.0.1:8080/analyze \
  -H 'Content-Type: application/json' \
  -d '{"text":"COVID-19 vaccines cause infertility in women."}'
```

The JSON includes `verdict`, `overall_risk`, `confidence`, `viral_propagation_risk`, `analysis_mode` (`local_heuristic` or `agent`), `metrics`, `evidence`, and `evidence_note` when the evidence needs a caveat.

Other routes:

- `GET /feed?verdict=Suspicious` and `GET /trending`
- `GET /stats`
- `POST /feedback/{post_id}` with `{"vote": 1, "voter_token": "at-least-8-chars"}`. `vote` must be `1` or `-1`.
- `GET /export/csv` and `GET /export/json`
- `GET /events` for server-sent refresh notifications

A blank URL is ignored. Sending no text, URL, or image returns 400. Text longer than 10,000 characters returns 422. Images must be JPEG, PNG, or WebP and at most 5 MB.

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -m "not e2e" -q
python tests/run_tests.py
```

`pytest -m "not e2e"` covers the heuristic, URL rejection, health checks, exports, and feedback without API keys or a network. `python tests/run_tests.py` starts both servers. That harness stubs the agent in `tests/e2e/run_backend.py`, so the end-to-end verdicts are the stub's keyword rules, not a benchmark.

GitHub Actions (`.github/workflows/ci.yml`) runs Ruff, the unit tests, and that end-to-end harness on Python 3.12.

## Limitations and future work

- No evaluation set is checked in, so this README does not quote precision, recall, or agreement with fact-checkers.
- The local score is a weighted sum of three hand-built signals, optionally nudged by stored votes. Sensational wording can raise the score of a true warning, and calm wording can lower the score of a false claim.
- The bundled fact-check index only matches a few keyword sets. A claim outside that list gets a neutral evidence score unless a Google Fact Check key is configured.
- The source list is a short hand-maintained map, not a crawl of the web. Unknown domains stay at 0.5.
- The domain classifier has 12 synthetic training rows. Treat its score as a demo of the feature pipeline.
- The viral-propagation number is a formula of risk, confidence, and source credibility. It does not observe shares or impressions.
- Clustering is a greedy cosine threshold. Embeddings are used only when Gemini embeddings succeed; otherwise the distance is TF-IDF.
- Feedback changes future local weights. It does not edit an agent verdict that was already returned, and it does not retrain a model.
- SQLite is a single file. There is no account system; the voter token is a browser-generated id.
- URL fetching depends on the target site. A failed fetch does not by itself produce a verdict when the user also supplied text.

Reasonable next steps are a labeled evaluation set with published scores, a larger source list with a stated license, and a review queue before anything is treated as a public warning.

## License

No license file is included. Ask the author before reusing the code.
