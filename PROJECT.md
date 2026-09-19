# Project: Misinformation Analysis System Decoupling

## Architecture
The system is decoupled into a backend API layer and a server-side rendered presentation layer.
- **Backend API (FastAPI)**: Running on `http://127.0.0.1:8080`, exposes endpoints for analysis, stats, feed, trending alerts, feedback voting, and exports. It communicates with database and AI agent services.
- **Frontend Presenter (Flask)**: Running on `http://127.0.0.1:5000`, routes user pages and renders HTML using Jinja2 templates. It calls the FastAPI microservice to fetch and submit data.
- **Data Flow**:
  1. User submits a claim form on Flask UI.
  2. Flask backend receives form, processes optional image/URL, and forwards a JSON request to FastAPI `/analyze`.
  3. FastAPI runs LangGraph agent pipeline, logs result, schedules clustering background task, and returns `AnalysisResponse` JSON.
  4. Flask receives the JSON, binds the variables to a Jinja2 template (`result.html`), and sends SSR HTML to the client.

## Code Layout
- `backend/`:
  - `main.py`: FastAPI routes, entrypoint, schemas, and background tasks.
  - `config.py`: Environment and weights configuration.
  - `database.py`: SQLite initialization.
  - `services/`: Analytical services.
- `flask_frontend/`:
  - `app.py`: Flask entrypoint, routes, and API proxy client.
  - `templates/`: Jinja2 templates (`base.html`, `analyze.html`, `result.html`, `feed.html`, `dashboard.html`).
  - `static/`: Reused CSS styles and client-side scripts.
- `tests/`:
  - `e2e/`: E2E test cases, harness, and test runner.

## Milestones
| # | Name | Scope | Dependencies | Status | Conversation ID |
|---|------|-------|-------------|--------|-----------------|
| M1 | Backend Fixes | Fix uvicorn/client port config, database connection UnboundLocalError, missing assign_cluster import, and missing viral_propagation_risk field. | None | DONE | 0d7c4e2b-e72e-49f0-81ad-707406166946 |
| M2 | E2E Test Suite | Implement comprehensive E2E tests for Tiers 1-4. Publish `TEST_READY.md`. | None | DONE | 58695a61-bffa-4d01-a304-7b34d00f1603 |
| M3 | Flask Frontend Server | Build Flask server with Jinja2 templates, implement routes calling FastAPI endpoints, and configure ports. | M1 | DONE | f70fde1d-53d7-4069-a718-0713132abd10 |
| M4 | Decommission and E2E Verify | Decommission legacy vanilla frontend files, verify all tests pass, run Challenger checks, and final Auditor clean verdict. | M2, M3 | DONE | f4e1bfe5-d27e-4807-bec1-ce7e6f9b8527 |

## Interface Contracts
### Flask Frontend ↔ FastAPI Backend
- **Analysis Request**:
  - Endpoint: `POST http://127.0.0.1:8080/analyze`
  - Body: JSON
    ```json
    {
      "text": "string",
      "url": "string (optional)",
      "image_base64": "string (optional, base64 data)",
      "image_mime_type": "string (optional, e.g., image/png)"
    }
    ```
- **Analysis Response**:
  - Status: 200 OK
  - Body: JSON
    ```json
    {
      "id": 123,
      "text": "string",
      "claim_text": "string",
      "url": "string",
      "domain": "string",
      "verdict": "string",
      "confidence": 0.0,
      "overall_risk": 0.0,
      "explanation": "string",
      "timestamp": "string",
      "cluster_id": 0,
      "viral_propagation_risk": 0.0,
      "evidence": [],
      "highlights": [],
      "image_analysis": null,
      "domain_analysis": null
    }
    ```
- **Stats Request**:
  - Endpoint: `GET http://127.0.0.1:8080/stats`
  - Response: JSON containing overall database stats.
- **Feed Request**:
  - Endpoint: `GET http://127.0.0.1:8080/feed`
  - Parameters: `verdict` (optional filter)
  - Response: JSON list of posts.
- **Trending Request**:
  - Endpoint: `GET http://127.0.0.1:8080/trending`
  - Response: JSON list of clusters and velocities.
- **Feedback Request**:
  - Endpoint: `POST http://127.0.0.1:8080/feedback/{post_id}`
  - Body: JSON `{"vote": int, "voter_token": "string"}`
- **Export Request**:
  - Endpoint: `GET http://127.0.0.1:8080/export/{format}`
  - Response: Direct CSV/JSON file stream.
