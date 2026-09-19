# tests/e2e/mock_frontend.py
import sys
import os
import requests
from flask import Flask, request, render_template_string, jsonify, Response

app = Flask(__name__)

BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8080")

HTML_BASE = """
<!DOCTYPE html>
<html>
<head>
    <title>EMEWS Presentation Layer (Mock)</title>
</head>
<body>
    <nav>
        <a href="/">Home</a> | 
        <a href="/feed">Feed</a> | 
        <a href="/dashboard">Dashboard</a>
    </nav>
    <hr/>
    {% block content %}{% endblock %}
</body>
</html>
"""

HTML_ANALYZE = """
    <h1>Analyze Claim</h1>
    <form method="POST" action="/analyze">
        <div>
            <label>Text:</label><br/>
            <textarea id="claim-text" name="text" rows="4" cols="50"></textarea>
        </div>
        <div>
            <label>URL:</label><br/>
            <input type="text" id="claim-url" name="url" style="width: 300px;"/>
        </div>
        <div>
            <label>Image Base64:</label><br/>
            <input type="text" id="claim-image-base64" name="image_base64" style="width: 300px;"/>
        </div>
        <div>
            <label>Image MIME Type:</label><br/>
            <input type="text" id="claim-image-mime-type" name="image_mime_type" style="width: 300px;"/>
        </div>
        <input type="submit" id="submit-btn" value="Analyze"/>
    </form>
"""

HTML_RESULT = """
    <h1>Analysis Result</h1>
    {% if error %}
        <div id="error-message" style="color: red;">{{ error }}</div>
    {% else %}
        <div id="result-details">
            <p><strong>Post ID:</strong> <span id="post-id">{{ res.id }}</span></p>
            <p><strong>Claim Text:</strong> <span id="claim-text">{{ res.claim_text }}</span></p>
            <p><strong>Verdict:</strong> <span id="verdict">{{ res.verdict }}</span></p>
            <p><strong>Confidence:</strong> <span id="confidence">{{ res.confidence }}</span></p>
            <p><strong>Overall Risk:</strong> <span id="overall-risk">{{ res.overall_risk }}</span></p>
            <p><strong>Viral Propagation Risk:</strong> <span id="viral-propagation-risk">{{ res.viral_propagation_risk }}</span></p>
            <p><strong>Explanation:</strong> <span id="explanation">{{ res.explanation }}</span></p>
            <p><strong>URL:</strong> <span id="url">{{ res.url }}</span></p>
            <p><strong>Domain:</strong> <span id="domain">{{ res.domain }}</span></p>
        </div>
        <form id="feedback-form" method="POST" action="/feedback/{{ res.id }}">
            <input type="hidden" name="voter_token" value="test_voter_token_123"/>
            <button type="submit" name="vote" value="1" id="btn-upvote">Helpful (+1)</button>
            <button type="submit" name="vote" value="-1" id="btn-downvote">Incorrect (-1)</button>
        </form>
    {% endif %}
"""

HTML_FEED = """
    <h1>Feed</h1>
    <form method="GET" action="/feed">
        <label>Filter by Verdict:</label>
        <select name="verdict" id="filter-verdict">
            <option value="">All</option>
            <option value="Likely True">Likely True</option>
            <option value="Suspicious">Suspicious</option>
            <option value="Likely False">Likely False</option>
            <option value="Uncertain">Uncertain</option>
        </select>
        <input type="submit" id="btn-filter" value="Filter"/>
    </form>
    <div id="feed-list">
        {% for post in feed %}
            <div class="feed-item" data-id="{{ post.id }}">
                <h3>Post #<span class="post-id">{{ post.id }}</span>: <span class="post-verdict">{{ post.verdict }}</span></h3>
                <p class="post-text">{{ post.claim_text or post.text }}</p>
                <p>Risk: <span class="post-risk">{{ post.overall_risk }}</span>, Confidence: <span class="post-confidence">{{ post.confidence }}</span></p>
                <p>Upvotes: <span class="post-upvotes">{{ post.thumbs_up }}</span>, Downvotes: <span class="post-downvotes">{{ post.thumbs_down }}</span></p>
            </div>
        {% endfor %}
    </div>
"""

HTML_DASHBOARD = """
    <h1>Dashboard</h1>
    <div id="stats">
        <p>Total Posts: <span id="stat-total-posts">{{ stats.total_posts }}</span></p>
        <p>Average Risk: <span id="stat-avg-risk">{{ stats.average_risk }}</span></p>
        <p>Likely True: <span id="stat-true">{{ stats.verdict_counts.get('Likely True', 0) }}</span></p>
        <p>Suspicious: <span id="stat-suspicious">{{ stats.verdict_counts.get('Suspicious', 0) }}</span></p>
        <p>Likely False: <span id="stat-false">{{ stats.verdict_counts.get('Likely False', 0) }}</span></p>
        <p>Uncertain: <span id="stat-uncertain">{{ stats.verdict_counts.get('Uncertain', 0) }}</span></p>
    </div>
    <h2>Trending Clusters</h2>
    <div id="trending-list">
        {% for cluster in trending %}
            <div class="cluster-item">
                <h3>Cluster #{{ cluster.id }}: {{ cluster.claim_title }}</h3>
                <p>Posts: <span class="cluster-posts">{{ cluster.post_count }}</span></p>
                <p>Average Risk: <span class="cluster-risk">{{ cluster.average_risk }}</span></p>
                <p>Domains: <span class="cluster-domains">{{ cluster.domains | join(', ') }}</span></p>
            </div>
        {% endfor %}
    </div>
"""

def render_page(template_str, **context):
    combined = HTML_BASE.replace("{% block content %}{% endblock %}", template_str)
    return render_template_string(combined, **context)

@app.route("/")
def home():
    return render_page(HTML_ANALYZE)

@app.route("/analyze", methods=["POST"])
def analyze():
    # Supports both application/x-www-form-urlencoded (from form) and JSON
    if request.is_json:
        data = request.json
    else:
        text = request.form.get("text", "")
        url = request.form.get("url") or None
        image_base64 = request.form.get("image_base64") or None
        image_mime_type = request.form.get("image_mime_type") or None
        data = {
            "text": text,
            "url": url,
            "image_base64": image_base64,
            "image_mime_type": image_mime_type
        }
    
    # Send to FastAPI
    try:
        resp = requests.post(f"{BACKEND_URL}/analyze", json=data, timeout=15)
        if resp.status_code == 200:
            res_json = resp.json()
            if request.is_json:
                return jsonify(res_json)
            return render_page(HTML_RESULT, res=res_json)
        else:
            err_msg = f"Backend error {resp.status_code}: {resp.text}"
            if request.is_json:
                return jsonify({"error": err_msg}), resp.status_code
            return render_page(HTML_RESULT, error=err_msg), resp.status_code
    except Exception as e:
        err_msg = f"Connection error: {str(e)}"
        if request.is_json:
            return jsonify({"error": err_msg}), 502
        return render_page(HTML_RESULT, error=err_msg), 502

@app.route("/feed")
def feed():
    verdict = request.args.get("verdict")
    params = {}
    if verdict:
        params["verdict"] = verdict
    try:
        resp = requests.get(f"{BACKEND_URL}/feed", params=params, timeout=10)
        if resp.status_code == 200:
            feed_data = resp.json()
            return render_page(HTML_FEED, feed=feed_data)
        else:
            return f"Backend error {resp.status_code}", 502
    except Exception as e:
        return f"Connection error: {str(e)}", 502

@app.route("/dashboard")
def dashboard():
    try:
        stats_resp = requests.get(f"{BACKEND_URL}/stats", timeout=10)
        trending_resp = requests.get(f"{BACKEND_URL}/trending", timeout=10)
        if stats_resp.status_code == 200 and trending_resp.status_code == 200:
            stats = stats_resp.json()
            trending = trending_resp.json()
            return render_page(HTML_DASHBOARD, stats=stats, trending=trending)
        else:
            return f"Backend error", 502
    except Exception as e:
        return f"Connection error: {str(e)}", 502

@app.route("/feedback/<int:post_id>", methods=["POST"])
def feedback(post_id):
    # From form or JSON
    if request.is_json:
        data = request.json
    else:
        vote_val = request.form.get("vote")
        if vote_val is not None:
            vote_val = int(vote_val)
        else:
            vote_val = 1
        data = {
            "vote": vote_val,
            "voter_token": request.form.get("voter_token", "test_voter_token_123")
        }
    try:
        resp = requests.post(f"{BACKEND_URL}/feedback/{post_id}", json=data, timeout=10)
        return (jsonify(resp.json()), resp.status_code) if resp.status_code == 200 else (resp.text, resp.status_code)
    except Exception as e:
        return str(e), 502

@app.route("/export/<format>")
def export(format):
    verdict = request.args.get("verdict")
    params = {}
    if verdict:
        params["verdict"] = verdict
    try:
        resp = requests.get(f"{BACKEND_URL}/export/{format}", params=params, stream=True, timeout=10)
        headers = dict(resp.headers)
        return Response(resp.iter_content(chunk_size=1024), content_type=resp.headers.get("Content-Type"), headers=headers)
    except Exception as e:
        return str(e), 502

if __name__ == "__main__":
    port_arg = 5000
    if len(sys.argv) > 1:
        port_arg = int(sys.argv[1])
    app.run(port=port_arg, debug=False)
