import sqlite3

from backend.database import get_db_connection, migrate_evidence_types


def test_health_endpoints(client):
    assert client.get("/health/live").json()["status"] == "ok"
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"


def test_missing_input_is_rejected(client):
    response = client.post("/analyze", json={"text": "", "url": ""})
    assert response.status_code == 400


def test_blank_url_is_accepted_with_text(client):
    response = client.post("/analyze", json={"text": "A weekday farmers market opens at eight.", "url": ""})
    assert response.status_code == 200
    body = response.json()
    assert body["url"] is None
    assert body["analysis_mode"] == "local_heuristic"
    assert body["verdict"] in {"Likely True", "Suspicious", "Likely False", "Uncertain"}


def test_overlong_text_is_rejected(client):
    response = client.post("/analyze", json={"text": "A" * 12000})
    assert response.status_code == 422


def test_local_analysis_does_not_invent_a_false_verdict(client):
    benign = client.post(
        "/analyze",
        json={"text": "The local library is opening a new coding camp next week."},
    )
    matched = client.post(
        "/analyze",
        json={"text": "COVID-19 vaccines cause infertility in women."},
    )
    assert benign.status_code == 200
    assert matched.status_code == 200
    benign_body = benign.json()
    matched_body = matched.json()

    assert benign_body["analysis_mode"] == "local_heuristic"
    assert benign_body["verdict"] != "Likely False"
    assert "local heuristic" in benign_body["explanation"].lower()
    assert matched_body["overall_risk"] > benign_body["overall_risk"]
    assert matched_body["evidence"]
    assert matched_body["evidence"][0]["retrieval"] == "bundled_keyword_index"
    assert "bundled" in (matched_body["evidence_note"] or "").lower()
    assert 0 <= matched_body["viral_propagation_risk"] <= 100
    assert "linguistic_bias" in matched_body["metrics"]


def test_feedback_backfills_rows_that_have_no_component_scores(client):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO posts (text, claim_text, verdict, confidence, overall_risk)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("SHOCKING secret exposed!!!", "secret exposed", "Uncertain", 10, 40),
    )
    post_id = cursor.lastrowid
    conn.commit()
    conn.close()

    response = client.post(
        f"/feedback/{post_id}",
        json={"vote": -1, "voter_token": "unit-voter-backfill"},
    )
    assert response.status_code == 200, response.text

    conn = get_db_connection()
    row = conn.execute(
        "SELECT linguistic_bias, domain_credibility, evidence_contradiction FROM posts WHERE id = ?",
        (post_id,),
    ).fetchone()
    conn.close()
    assert row["linguistic_bias"] is not None
    assert row["domain_credibility"] is not None
    assert row["evidence_contradiction"] is not None


def test_exports_and_unknown_format(client):
    csv_response = client.get("/export/csv")
    assert csv_response.status_code == 200
    assert "text/csv" in csv_response.headers["content-type"]
    assert "verdict" in csv_response.text.splitlines()[0]

    json_response = client.get("/export/json")
    assert json_response.status_code == 200
    assert isinstance(json_response.json(), list)

    rejected = client.get("/export/pdf")
    assert rejected.status_code == 400


def test_legacy_evidence_check_accepts_web_search():
    conn = sqlite3.connect(":memory:")
    conn.execute("""
        CREATE TABLE evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            title TEXT,
            snippet TEXT,
            url TEXT,
            source TEXT,
            type TEXT CHECK(type IN ('support', 'refute', 'fact-check')),
            similarity_score REAL
        )
    """)
    conn.execute(
        "INSERT INTO evidence (post_id, title, type) VALUES (1, 'old', 'fact-check')"
    )
    migrate_evidence_types(conn)
    conn.execute(
        "INSERT INTO evidence (post_id, title, type) VALUES (1, 'web', 'web-search')"
    )
    conn.commit()
    kinds = [row[0] for row in conn.execute("SELECT type FROM evidence ORDER BY id")]
    assert kinds == ["fact-check", "web-search"]
