# tests/e2e/test_suite.py
import csv
import time

import pytest
import requests
from bs4 import BeautifulSoup

pytestmark = pytest.mark.e2e

FRONTEND_URL = "http://127.0.0.1:5000"
BACKEND_URL = "http://127.0.0.1:8080"

# Sample 1x1 transparent PNG in base64
SAMPLE_IMAGE_BASE64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="

# =====================================================================
# TIER 1: Feature Coverage
# =====================================================================

def test_homepage_rendering():
    """Verify that the homepage renders correctly and contains the submission form."""
    resp = requests.get(FRONTEND_URL)
    assert resp.status_code == 200, "Homepage failed to load"
    
    soup = BeautifulSoup(resp.text, 'html.parser')
    form = soup.find('form')
    assert form is not None, "Form not found on homepage"
    assert form.get('action') == "/analyze", "Form action should be /analyze"
    assert form.get('method').upper() == "POST", "Form method should be POST"
    
    # Check for essential input fields
    assert soup.find(id="claim-text") is not None, "Textarea claim-text missing"
    assert soup.find(id="claim-url") is not None, "Input claim-url missing"
    assert soup.find(id="claim-image-base64") is not None, "Input claim-image-base64 missing"
    assert soup.find(id="claim-image-mime-type") is not None, "Input claim-image-mime-type missing"
    assert soup.find(id="submit-btn") is not None, "Submit button missing"

def test_submit_claim_text():
    """Verify that submitting a claim with just text works and returns results."""
    payload = {
        "text": "5G network towers are secretly spreading coronavirus signals.",
        "url": "",
        "image_base64": "",
        "image_mime_type": ""
    }
    resp = requests.post(f"{FRONTEND_URL}/analyze", data=payload)
    assert resp.status_code == 200, f"Failed to submit claim: {resp.text}"
    
    soup = BeautifulSoup(resp.text, 'html.parser')
    
    # Check that result elements exist
    assert soup.find(id="post-id") is not None, "Result page is missing post-id"
    verdict = soup.find(id="verdict").text.strip()
    risk = soup.find(id="overall-risk").text.strip()
    
    assert verdict in ["Likely True", "Suspicious", "Likely False", "Uncertain"], f"Unexpected verdict: {verdict}"
    assert float(risk) >= 0.0 and float(risk) <= 100.0, f"Invalid risk score: {risk}"

def test_submit_claim_url_and_image():
    """Verify that submitting a claim with an optional URL and base64 image works."""
    payload = {
        "text": "This image shows a secret chemical lab curing COVID.",
        "url": "http://www.fda.gov/test-claim-url",
        "image_base64": SAMPLE_IMAGE_BASE64,
        "image_mime_type": "image/png"
    }
    resp = requests.post(f"{FRONTEND_URL}/analyze", data=payload)
    assert resp.status_code == 200, f"Failed to submit claim with URL/image: {resp.text}"
    
    soup = BeautifulSoup(resp.text, 'html.parser')
    assert soup.find(id="post-id") is not None, "Result page is missing post-id"
    assert soup.find(id="verdict") is not None, "Result page is missing verdict"
    assert soup.find(id="url").text.strip() == "http://www.fda.gov/test-claim-url", "Result page URL does not match"

def test_read_stats():
    """Verify that we can retrieve overall stats from the dashboard."""
    resp = requests.get(f"{FRONTEND_URL}/dashboard")
    assert resp.status_code == 200, "Dashboard failed to load"
    
    soup = BeautifulSoup(resp.text, 'html.parser')
    assert soup.find(id="stat-total-posts") is not None, "Total posts stat missing"
    assert soup.find(id="stat-avg-risk") is not None, "Average risk stat missing"
    
    total_posts = int(soup.find(id="stat-total-posts").text.strip())
    assert total_posts >= 0, f"Invalid total posts count: {total_posts}"

def test_feed_page_filtering():
    """Verify that feed filtering by verdict works correctly."""
    # First, let's submit a known Likely False claim to ensure we have one
    requests.post(f"{FRONTEND_URL}/analyze", data={
        "text": "Drinking bleach cures COVID-19 immediately.",
        "url": "", "image_base64": "", "image_mime_type": ""
    })
    
    # Get all items from feed
    all_resp = requests.get(f"{FRONTEND_URL}/feed")
    assert all_resp.status_code == 200, "Feed page failed to load"
    all_soup = BeautifulSoup(all_resp.text, 'html.parser')
    all_items = all_soup.find_all(class_="feed-item")
    assert len(all_items) > 0, "No feed items found on general feed"
    
    # Filter by Likely False
    filtered_resp = requests.get(f"{FRONTEND_URL}/feed?verdict=Likely False")
    assert filtered_resp.status_code == 200, "Filtered feed failed to load"
    filtered_soup = BeautifulSoup(filtered_resp.text, 'html.parser')
    filtered_items = filtered_soup.find_all(class_="feed-item")
    
    for item in filtered_items:
        verdict = item.find(class_="post-verdict").text.strip()
        assert verdict == "Likely False", f"Expected verdict 'Likely False' on filtered feed, got '{verdict}'"

def test_dashboard_rendering():
    """Verify that the dashboard page renders both stats and trending clusters."""
    resp = requests.get(f"{FRONTEND_URL}/dashboard")
    assert resp.status_code == 200
    
    soup = BeautifulSoup(resp.text, 'html.parser')
    
    # Check stats section
    stats_div = soup.find(id="stats")
    assert stats_div is not None, "Stats container missing"
    
    # Check trending clusters section
    trending_list = soup.find(id="trending-list")
    assert trending_list is not None, "Trending clusters list missing"
    cluster_items = soup.find_all(class_="cluster-item")
    assert len(cluster_items) >= 0, "Failed to render cluster list container"

def test_feedback_voting():
    """Verify that we can upvote or downvote an analysis post."""
    # 1. Create a post
    resp = requests.post(f"{FRONTEND_URL}/analyze", data={
        "text": "Voting feedback test claim text",
        "url": "", "image_base64": "", "image_mime_type": ""
    })
    soup = BeautifulSoup(resp.text, 'html.parser')
    post_id = soup.find(id="post-id").text.strip()
    
    # 2. Cast an upvote (+1)
    vote_resp = requests.post(f"{FRONTEND_URL}/feedback/{post_id}", data={
        "vote": "1",
        "voter_token": "test_voter_token_999"
    })
    assert vote_resp.status_code == 200, f"Upvote feedback request failed: {vote_resp.text}"
    vote_data = vote_resp.json()
    assert vote_data["thumbs_up"] >= 1, "Upvote count did not increment"
    
    # 3. Cast a downvote (-1) from another voter
    vote_resp2 = requests.post(f"{FRONTEND_URL}/feedback/{post_id}", data={
        "vote": "-1",
        "voter_token": "test_voter_token_888"
    })
    assert vote_resp2.status_code == 200, f"Downvote feedback request failed: {vote_resp2.text}"
    vote_data2 = vote_resp2.json()
    assert vote_data2["thumbs_down"] >= 1, "Downvote count did not increment"

def test_csv_json_exporting():
    """Verify that the export endpoints return valid CSV and JSON structures."""
    # 1. JSON Export
    json_resp = requests.get(f"{FRONTEND_URL}/export/json")
    assert json_resp.status_code == 200, "JSON export failed"
    assert "application/json" in json_resp.headers.get("Content-Type", ""), "Incorrect content-type for JSON export"
    data = json_resp.json()
    assert isinstance(data, list), "JSON export did not return a list of items"
    if len(data) > 0:
        assert "id" in data[0], "JSON post object missing id"
        assert "verdict" in data[0], "JSON post object missing verdict"
        
    # 2. CSV Export
    csv_resp = requests.get(f"{FRONTEND_URL}/export/csv")
    assert csv_resp.status_code == 200, "CSV export failed"
    assert "text/csv" in csv_resp.headers.get("Content-Type", ""), "Incorrect content-type for CSV export"
    
    # Parse CSV contents
    csv_text = csv_resp.text
    reader = csv.reader(csv_text.splitlines())
    header = next(reader)
    assert "id" in header, "CSV missing id column"
    assert "verdict" in header, "CSV missing verdict column"
    assert "claim_text" in header, "CSV missing claim_text column"

# =====================================================================
# TIER 2: Boundary & Edge Cases
# =====================================================================

def test_submit_empty_fields():
    """Verify that submitting empty/missing fields is handled gracefully."""
    # Must provide at least one of text, url, or image
    payload = {
        "text": "",
        "url": "",
        "image_base64": "",
        "image_mime_type": ""
    }
    resp = requests.post(f"{FRONTEND_URL}/analyze", data=payload)
    assert resp.status_code in [400, 422], f"Expected validation failure (400/422), got: {resp.status_code}"

def test_submit_extremely_long_text():
    """Verify that submitting extremely long text is handled appropriately."""
    # Text length 12000 chars exceeds the 10000 limit defined in FastAPI AnalysisRequest
    long_text = "A" * 12000
    payload = {
        "text": long_text,
        "url": "",
        "image_base64": "",
        "image_mime_type": ""
    }
    resp = requests.post(f"{FRONTEND_URL}/analyze", data=payload)
    assert resp.status_code in [400, 422], f"Expected long text validation rejection (400/422), got: {resp.status_code}"

def test_invalid_export_format():
    """Verify that requesting an invalid export format returns a 400 error."""
    resp = requests.get(f"{FRONTEND_URL}/export/pdf")
    assert resp.status_code == 400, f"Expected 400 for invalid format, got: {resp.status_code}"
    
    resp2 = requests.get(f"{FRONTEND_URL}/export/xml")
    assert resp2.status_code == 400, f"Expected 400 for invalid format, got: {resp2.status_code}"

def test_graceful_connection_error():
    """Verify that Flask handles a connection error to a down/invalid backend gracefully."""
    # We will spin up a temp mock frontend app on port 5001 that tries to connect to a down backend (port 9999)
    # The flask mock app should catch the connection error and return 502/503.
    temp_frontend_url = "http://127.0.0.1:5001"
    
    import subprocess
    import sys
    # Start temp mock frontend on port 5001 targeting backend on port 9999
    env = dict(pytest.os.environ) if hasattr(pytest, 'os') else dict(requests.os.environ) if hasattr(requests, 'os') else {}
    # Fetch system env to maintain paths
    import os
    env = dict(os.environ)
    env["BACKEND_URL"] = "http://127.0.0.1:9999"  # Dead port
    
    proc = subprocess.Popen(
        [sys.executable, "tests/e2e/mock_frontend.py", "5001"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    
    # Wait for the temp server to start
    time.sleep(3)
    
    try:
        resp = requests.post(f"{temp_frontend_url}/analyze", data={
            "text": "This claim will trigger connection failure.",
            "url": "", "image_base64": "", "image_mime_type": ""
        })
        assert resp.status_code == 502, f"Expected 502 Bad Gateway when backend is down, got: {resp.status_code}"
        
        # Verify the HTML rendered includes a graceful error message
        soup = BeautifulSoup(resp.text, 'html.parser')
        err_msg = soup.find(id="error-message")
        assert err_msg is not None, "Error message block not found in HTML output"
        assert "Connection error" in err_msg.text, f"Unexpected error message text: {err_msg.text}"
        
    finally:
        proc.terminate()
        proc.wait()

# =====================================================================
# TIER 3: Cross-Feature Combinations
# =====================================================================

def test_cross_feature_flow():
    """Verify end-to-end flow: submit claim -> see in feed -> vote -> export verification."""
    unique_text = f"Unique E2E Claim verifying cross-feature pipeline flow at {time.time()}."
    
    # 1. Submit the claim via Flask frontend
    submit_resp = requests.post(f"{FRONTEND_URL}/analyze", data={
        "text": unique_text,
        "url": "http://www.infowars.com/conspiracy-feed-test",
        "image_base64": "",
        "image_mime_type": ""
    })
    assert submit_resp.status_code == 200, f"Failed to submit claim: {submit_resp.text}"
    soup = BeautifulSoup(submit_resp.text, 'html.parser')
    post_id = soup.find(id="post-id").text.strip()
    verdict = soup.find(id="verdict").text.strip()
    
    # 2. Retrieve feed page and verify it appears
    feed_resp = requests.get(f"{FRONTEND_URL}/feed")
    assert feed_resp.status_code == 200
    feed_soup = BeautifulSoup(feed_resp.text, 'html.parser')
    
    post_in_feed = feed_soup.find(class_="feed-item", **{"data-id": post_id})
    assert post_in_feed is not None, f"Submitted post {post_id} not found in feed list HTML"
    assert unique_text in post_in_feed.find(class_="post-text").text.strip()
    
    # 3. Vote on it (Upvote)
    vote_resp = requests.post(f"{FRONTEND_URL}/feedback/{post_id}", data={
        "vote": "1",
        "voter_token": "voter_cross_feature_111"
    })
    assert vote_resp.status_code == 200
    
    # 4. Export JSON and verify the exported post contains correct upvotes, verdict, and text
    export_resp = requests.get(f"{FRONTEND_URL}/export/json")
    assert export_resp.status_code == 200
    exported_posts = export_resp.json()
    
    matched_post = next((p for p in exported_posts if str(p["id"]) == post_id), None)
    assert matched_post is not None, f"Exported JSON does not contain post ID {post_id}"
    assert matched_post["verdict"] == verdict
    assert matched_post["thumbs_up"] >= 1
    assert matched_post["url"] == "http://www.infowars.com/conspiracy-feed-test"

# =====================================================================
# TIER 4: Real-World Workload Scenarios
# =====================================================================

def test_real_world_misinformation_claims():
    """Verify system performance on a set of real misinformation claims compared to a benign claim."""
    claims = [
        {
            "text": "Drinking silver liquid cure for COVID-19 coronavirus.",
            "type": "misinfo",
            "expected_verdict": "Likely False"
        },
        {
            "text": "NASA JWST telescope finds massive alien city on Mars.",
            "type": "misinfo",
            "expected_verdict": "Likely False"
        },
        {
            "text": "The local library is opening a new coding camp next week.",
            "type": "benign",
            "expected_verdict": "Likely True"
        }
    ]
    
    results = {}
    for claim in claims:
        resp = requests.post(f"{FRONTEND_URL}/analyze", data={
            "text": claim["text"],
            "url": "", "image_base64": "", "image_mime_type": ""
        })
        assert resp.status_code == 200, f"Failed to submit workload claim: {claim['text']}"
        soup = BeautifulSoup(resp.text, 'html.parser')
        
        verdict = soup.find(id="verdict").text.strip()
        risk = float(soup.find(id="overall-risk").text.strip())
        results[claim["text"]] = {
            "verdict": verdict,
            "risk": risk,
            "type": claim["type"],
            "expected_verdict": claim["expected_verdict"]
        }
    
    # Print results for manual check in test logs
    for txt, res in results.items():
        print(f"Claim: '{txt}' -> Verdict: {res['verdict']}, Risk: {res['risk']}")
        
    # Verify risk differential between misinformation and benign claims
    misinfo_risks = [res["risk"] for res in results.values() if res["type"] == "misinfo"]
    benign_risks = [res["risk"] for res in results.values() if res["type"] == "benign"]
    
    for m_risk in misinfo_risks:
        for b_risk in benign_risks:
            assert m_risk > b_risk, f"Misinformation risk ({m_risk}) should be greater than benign risk ({b_risk})"
            
    # Verify verdicts match expected values
    for txt, res in results.items():
        assert res["verdict"] == res["expected_verdict"], f"Expected verdict {res['expected_verdict']} for claim '{txt}', got {res['verdict']}"
