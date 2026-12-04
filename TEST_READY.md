# Tests

## Commands

Unit tests do not need API keys or a running server. CI runs these:

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -m "not e2e" -q
```

End-to-end tests start Flask on port 5000 and FastAPI on port 8080:

```bash
python tests/run_tests.py
```

The API process in `tests/e2e/run_backend.py` replaces the language-model agent with a keyword stub. Tier 4 checks that stub. It is not a measured accuracy result.

## Coverage summary

| Tier | Count | Description |
|------|------:|-------------|
| 1. Feature coverage | 8 | Homepage, text submit, URL and image submit, stats, feed filtering, dashboard, feedback, and exports. |
| 2. Boundary and corner | 4 | Empty fields, over-long text, invalid exports, and a down backend. |
| 3. Cross-feature | 1 | Analyze, then find the post in the feed, vote, and export. |
| 4. Stubbed claims | 1 | Three canned claims against the keyword stub, including a higher risk for the stub's misinformation cases than for the benign case. |
| **E2E total** | **14** | |

Unit tests in `tests/unit/` cover the local heuristic, source and URL guards, feedback backfill, exports, and the evidence-type migration.
