import asyncio

from backend.services.asm import calculate_viral_propagation_risk
from backend.services.claim_extractor import extract_claim_and_entities
from backend.services.ingestion import _is_safe_url, clean_text, extract_domain, scrape_url
from backend.services.veracity import (
    analyze_linguistic_bias,
    calculate_evidence_stance,
    calculate_veracity_score,
    get_domain_credibility,
    get_feedback_adjusted_weights,
)


def test_clean_text_and_domain_parsing():
    assert clean_text("  alpha \n  beta  ") == "alpha beta"
    assert extract_domain("https://www.bbc.co.uk/news/story") == "bbc.co.uk"
    assert extract_domain("not a url") == ""


def test_url_guard_rejects_local_and_non_http_targets():
    assert _is_safe_url("http://127.0.0.1/latest") is False
    assert _is_safe_url("http://169.254.169.254/latest/meta-data") is False
    assert _is_safe_url("file:///etc/passwd") is False
    assert _is_safe_url("http://localhost/admin") is False


def test_scrape_rejects_loopback_without_a_request():
    result = asyncio.run(scrape_url("http://127.0.0.1/secret"))
    assert result["error"]
    assert "unsafe" in result["error"].lower()


def test_linguistic_and_domain_signals_move_in_the_expected_direction():
    calm = analyze_linguistic_bias("The library is open on Tuesday mornings.")
    loud = analyze_linguistic_bias("SHOCKING CONSPIRACY EXPOSED!!! They are HIDING the truth!")
    assert 0.0 <= calm < loud <= 1.0
    assert get_domain_credibility("https://www.reuters.com/article") > get_domain_credibility(
        "https://infowars.com/story"
    )
    assert get_domain_credibility("") == 0.5


def test_evidence_stance_and_veracity_bands():
    refute = calculate_evidence_stance([
        {"rating": "False", "title": "Debunked", "snippet": "This claim is false"}
    ])
    support = calculate_evidence_stance([
        {"rating": "True", "title": "Confirmed", "snippet": "This claim is verified"}
    ])
    assert refute > support

    calm = calculate_veracity_score("The library is open on Tuesday mornings.", "", [])
    loud = calculate_veracity_score(
        "SHOCKING CONSPIRACY EXPOSED!!! They are HIDING the truth!",
        "https://infowars.com/story",
        [{"rating": "False", "title": "Debunked", "snippet": "This claim is false"}],
    )
    assert 0 <= calm["overall_risk"] <= 100
    assert loud["overall_risk"] > calm["overall_risk"]
    assert loud["verdict"] in {"Suspicious", "Likely False"}
    assert calm["verdict"] in {"Uncertain", "Likely True"}
    assert abs(sum(calm["weights"].values()) - 1) < 1e-6


def test_feedback_weights_are_normalized(client):
    created = client.post("/analyze", json={"text": "Transit schedules changed for the holiday."})
    assert created.status_code == 200
    post_id = created.json()["id"]
    vote = client.post(
        f"/feedback/{post_id}",
        json={"vote": 1, "voter_token": "unit-voter-weights"},
    )
    assert vote.status_code == 200
    weights = get_feedback_adjusted_weights()
    assert abs(sum(weights.values()) - 1) < 1e-6
    assert all(value > 0 for value in weights.values())


def test_viral_risk_stays_in_range_and_tracks_the_inputs():
    low = calculate_viral_propagation_risk(
        {"overall_risk": 10, "confidence": 20, "metrics": {"domain_credibility": 0.9}}
    )
    high = calculate_viral_propagation_risk(
        {"overall_risk": 90, "confidence": 90, "metrics": {"domain_credibility": 0.1}}
    )
    assert 0 <= low <= 100
    assert 0 <= high <= 100
    assert high > low


def test_claim_extraction_falls_back_without_a_gemini_key(monkeypatch):
    monkeypatch.setattr("backend.services.claim_extractor.get_gemini_client", lambda: None)
    extracted = extract_claim_and_entities("Reuters published a short update. Details follow.")
    assert "Reuters" in extracted["claim_text"]
    assert "Reuters" in extracted["entities"]
