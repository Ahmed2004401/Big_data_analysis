"""Dashboard for the Spark results. Firebase Authentication (Google sign-in). Runs on Cloud Run.

Login flow:
  1. Browser signs in with Google using the Firebase JS SDK and gets a Firebase ID token.
  2. Browser POSTs the token to /auth/session.
  3. The server verifies the token with Google's public keys, checks the email is allowed,
     and starts a normal signed session cookie.
"""
import glob
import json
import os
import secrets
import time
from functools import wraps

from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from google.auth.transport import requests as grequests
from google.oauth2 import id_token as google_id_token

app = Flask(__name__)

# In production SECRET_KEY comes from Secret Manager. The random fallback is only for local testing.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(16)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("LOCAL_DEV") != "1",  # cookie only over HTTPS
)

RESULTS_URI = os.environ.get("RESULTS_URI", "")  # gs://bucket/results/latest  OR a local folder

# Public Firebase web config (these values are not secrets)
FIREBASE_CONFIG = {
    "apiKey": os.environ.get("FIREBASE_API_KEY", ""),
    "authDomain": os.environ.get("FIREBASE_AUTH_DOMAIN", ""),
    "projectId": os.environ.get("FIREBASE_PROJECT_ID", ""),
    "appId": os.environ.get("FIREBASE_APP_ID", ""),
}

# Only these emails may enter. Comma separated, e.g. "a@gmail.com,b@gmail.com"
ALLOWED_EMAILS = {e.strip().lower() for e in os.environ.get("ALLOWED_EMAILS", "").split(",") if e.strip()}

_cache = {"data": None, "time": 0.0}
CACHE_SECONDS = 60


def verify_token(token):
    """Check a Firebase ID token and return its claims. Raises ValueError if it is not valid."""
    return google_id_token.verify_firebase_token(
        token, grequests.Request(), audience=FIREBASE_CONFIG["projectId"]
    )


def load_results():
    """Read the JSON written by the Spark job (cached for 60 s)."""
    now = time.time()
    if _cache["data"] is not None and now - _cache["time"] < CACHE_SECONDS:
        return _cache["data"]

    if RESULTS_URI.startswith("gs://"):
        from google.cloud import storage

        bucket_name, _, prefix = RESULTS_URI[5:].partition("/")
        client = storage.Client()
        blobs = [b for b in client.list_blobs(bucket_name, prefix=prefix) if b.name.endswith("part-00000")]
        if not blobs:
            raise FileNotFoundError("No results found yet. Run the Spark job first.")
        text = blobs[0].download_as_text()
    else:
        files = glob.glob(os.path.join(RESULTS_URI, "part-00000"))
        if not files:
            raise FileNotFoundError("No results found yet. Run the Spark job first.")
        with open(files[0]) as f:
            text = f.read()

    _cache["data"] = json.loads(text)
    _cache["time"] = now
    return _cache["data"]


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("user"):
            if request.path.startswith("/api/"):
                return jsonify(error="login required"), 401
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapper


@app.route("/login")
def login():
    if session.get("user"):
        return redirect(url_for("index"))
    return render_template("login.html", firebase_config=FIREBASE_CONFIG)


@app.route("/auth/session", methods=["POST"])
def auth_session():
    """Turn a verified Firebase ID token into a server session."""
    token = (request.get_json(silent=True) or {}).get("idToken", "")
    if not token:
        return jsonify(error="missing token"), 400
    try:
        claims = verify_token(token)
    except ValueError:
        return jsonify(error="invalid or expired token"), 401

    email = (claims.get("email") or "").lower()
    if not email or not claims.get("email_verified"):
        return jsonify(error="a verified email is required"), 403
    if email not in ALLOWED_EMAILS:
        return jsonify(error="this account is not allowed to use the dashboard"), 403

    session.clear()
    session["user"] = email
    return jsonify(ok=True)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def index():
    return render_template("index.html", user=session["user"])


@app.route("/api/results")
@login_required
def api_results():
    try:
        return jsonify(load_results())
    except FileNotFoundError as e:
        return jsonify(error=str(e)), 404


@app.route("/health")
def health():
    return "ok"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
