import base64
import os
import sys
import uuid
from pathlib import Path

import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request

_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(_ROOT / ".env")
load_dotenv(_ROOT / "backend" / ".env")

app = Flask(__name__, template_folder="templates", static_folder="static")

app.config.update(
    MAX_CONTENT_LENGTH=int(os.environ.get("MAX_FRONTEND_REQUEST_BYTES", str(12 * 1024 * 1024))),
    JSON_SORT_KEYS=False,
)


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'",
    )
    return response


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify({"error": "Request exceeds the maximum allowed size"}), 413

BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8080")

@app.context_processor
def inject_stats():
    try:
        resp = requests.get(f"{BACKEND_URL}/stats", timeout=3)
        if resp.status_code == 200:
            return {"stats": resp.json(), "backend_online": True}
    except Exception:
        pass
    return {"stats": {"total_posts": 0, "average_risk": 0.0}, "backend_online": False}

@app.route("/")
def home():
    return render_template("analyze.html")

@app.route("/analyze", methods=["POST"])
def analyze():
    # Supports JSON and Form data (form URL-encoded or multipart)
    if request.is_json:
        payload = request.json
    else:
        text = request.form.get("text", "").strip()
        url = request.form.get("url", "").strip()
        image_base64 = request.form.get("image_base64", "").strip()
        image_mime_type = request.form.get("image_mime_type", "").strip()

        # Check for direct file upload in request.files
        for file_key in request.files:
            uploaded_file = request.files[file_key]
            if uploaded_file and uploaded_file.filename != '':
                try:
                    file_data = uploaded_file.read()
                    image_base64 = base64.b64encode(file_data).decode('utf-8')
                    image_mime_type = uploaded_file.mimetype or 'image/jpeg'
                except Exception:
                    pass
                break

        payload = {
            "text": text,
            "url": url or None,
            "image_base64": image_base64 or None,
            "image_mime_type": image_mime_type or None
        }

    try:
        resp = requests.post(f"{BACKEND_URL}/analyze", json=payload, timeout=90)
        if resp.status_code == 200:
            res_json = resp.json()
            if request.is_json:
                return jsonify(res_json)
            return render_template("result.html", res=res_json)
        else:
            err_msg = f"Backend error {resp.status_code}: {resp.text}"
            if request.is_json:
                return jsonify({"error": err_msg}), resp.status_code
            return render_template("result.html", error=err_msg), resp.status_code
    except Exception as e:
        err_msg = f"Connection error: {str(e)}"
        if request.is_json:
            return jsonify({"error": err_msg}), 502
        return render_template("result.html", error=err_msg), 502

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
            return render_template("feed.html", feed=feed_data, current_verdict=verdict)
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
            return render_template("dashboard.html", stats=stats, trending=trending)
        else:
            return "Backend error", 502
    except Exception as e:
        return f"Connection error: {str(e)}", 502

@app.route("/feedback/<int:post_id>", methods=["POST"])
def feedback(post_id):
    if request.is_json:
        data = request.json
    else:
        vote_val = request.form.get("vote")
        if vote_val is not None:
            try:
                vote_val = int(vote_val)
            except ValueError:
                vote_val = 1
        else:
            vote_val = 1
        data = {
            "vote": vote_val,
            "voter_token": request.form.get("voter_token") or uuid.uuid4().hex
        }
    try:
        resp = requests.post(f"{BACKEND_URL}/feedback/{post_id}", json=data, timeout=10)
        if resp.status_code == 200:
            return jsonify(resp.json())
        else:
            return resp.text, resp.status_code
    except Exception as e:
        return str(e), 502

@app.route("/events")
def events():
    """Proxy the FastAPI server-sent event stream so the browser stays same-origin."""
    try:
        upstream = requests.get(f"{BACKEND_URL}/events", stream=True, timeout=(3, None))
    except requests.RequestException as exc:
        return str(exc), 502

    def generate():
        try:
            for chunk in upstream.iter_content(chunk_size=None):
                if chunk:
                    yield chunk
        finally:
            upstream.close()

    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    }
    return Response(generate(), status=upstream.status_code, mimetype="text/event-stream", headers=headers)


@app.route("/export/<format>")
def export(format):
    verdict = request.args.get("verdict")
    params = {}
    if verdict:
        params["verdict"] = verdict
    try:
        resp = requests.get(f"{BACKEND_URL}/export/{format}", params=params, stream=True, timeout=10)
        headers = dict(resp.headers)
        # Remove headers managed by requests / Flask response wrapper
        for h in ["content-length", "transfer-encoding", "connection"]:
            headers.pop(h, None)

        def generate():
            for chunk in resp.iter_content(chunk_size=1024):
                yield chunk

        return Response(generate(), status=resp.status_code, content_type=resp.headers.get("Content-Type"), headers=headers)
    except Exception as e:
        return str(e), 502

if __name__ == "__main__":
    port = 5000
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() in ("true", "1", "t")
    app.run(host="127.0.0.1", port=port, debug=debug_mode)
