import hmac
import os
import secrets
from datetime import timedelta

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory, session

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
DEMO_USERNAME = os.getenv("DEMO_USERNAME", "reviewer")
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "movie123")

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
)

auth_sessions = {}
allowed_genders = {"Female", "Male", "Non-binary", "Prefer not to say"}


def supabase_headers(access_token=None):
    return {
        "apikey": SUPABASE_PUBLISHABLE_KEY,
        "Authorization": "Bearer " + (access_token or SUPABASE_PUBLISHABLE_KEY),
        "Content-Type": "application/json",
    }


def response_error(response):
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return (
        body.get("msg")
        or body.get("message")
        or body.get("error_description")
        or body.get("error")
        or "Supabase request failed."
    )


def current_auth_session():
    session_id = session.get("backend_session_id")
    if not session_id:
        return None
    return auth_sessions.get(session_id)


@app.get("/")
def home():
    return send_from_directory(app.root_path, "index.html")


@app.get("/api/session")
def check_session():
    return jsonify(authenticated=current_auth_session() is not None)


@app.post("/api/login")
def login():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Expected JSON login details."), 400

    username = body.get("username")
    password = body.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify(error="Username and password are required."), 400

    if not hmac.compare_digest(username.strip(), DEMO_USERNAME) or not hmac.compare_digest(
        password, DEMO_PASSWORD
    ):
        return jsonify(error="Invalid username or password."), 401

    if not SUPABASE_URL or not SUPABASE_PUBLISHABLE_KEY:
        return jsonify(error="Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env."), 503

    existing_session_id = session.get("backend_session_id")
    if existing_session_id in auth_sessions:
        return jsonify(authenticated=True)

    try:
        response = requests.post(
            SUPABASE_URL + "/auth/v1/signup",
            headers=supabase_headers(),
            json={"data": {}},
            timeout=15,
        )
    except requests.RequestException:
        app.logger.exception("Supabase anonymous sign-in request failed")
        return jsonify(error="Could not connect to Supabase Auth."), 502

    if not response.ok:
        return jsonify(error=response_error(response)), response.status_code

    try:
        auth_data = response.json()
    except ValueError:
        return jsonify(error="Supabase Auth returned an invalid response."), 502

    access_token = auth_data.get("access_token")
    user = auth_data.get("user") or {}
    user_id = user.get("id")
    if not access_token or not user_id:
        return jsonify(error="Supabase did not return an anonymous user session."), 502

    session_id = secrets.token_urlsafe(32)
    auth_sessions[session_id] = {"access_token": access_token, "user_id": user_id}
    session.clear()
    session.permanent = True
    session["backend_session_id"] = session_id
    return jsonify(authenticated=True)


@app.post("/api/reviews")
def create_review():
    auth_session = current_auth_session()
    if not auth_session:
        return jsonify(error="Please log in again."), 401

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Expected JSON review details."), 400

    name = body.get("name")
    gender = body.get("gender")
    movie = body.get("movie")
    rating = body.get("rating")

    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
        return jsonify(error="Enter a name of 1 to 120 characters."), 400
    if not isinstance(gender, str) or gender not in allowed_genders:
        return jsonify(error="Choose a valid gender option."), 400
    if not isinstance(movie, str) or not movie.strip() or len(movie.strip()) > 200:
        return jsonify(error="Enter a movie name of 1 to 200 characters."), 400
    if type(rating) is not int or not 1 <= rating <= 5:
        return jsonify(error="Choose a rating from 1 to 5."), 400

    review = {
        "user_id": auth_session["user_id"],
        "name": name.strip(),
        "gender": gender,
        "movie_name": movie.strip(),
        "rating": rating,
    }

    try:
        response = requests.post(
            SUPABASE_URL + "/rest/v1/reviews",
            headers={
                **supabase_headers(auth_session["access_token"]),
                "Prefer": "return=minimal",
            },
            json=review,
            timeout=15,
        )
    except requests.RequestException:
        app.logger.exception("Supabase review insert failed")
        return jsonify(error="Could not connect to the reviews database."), 502

    if not response.ok:
        return jsonify(error=response_error(response)), response.status_code
    return jsonify(saved=True), 201


@app.post("/api/logout")
def logout():
    session_id = session.pop("backend_session_id", None)
    if session_id:
        auth_sessions.pop(session_id, None)
    session.clear()
    return jsonify(authenticated=False)


if __name__ == "__main__":
    if not SUPABASE_URL or not SUPABASE_PUBLISHABLE_KEY:
        raise SystemExit("Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env before starting.")
    if not os.getenv("FLASK_SECRET_KEY") or os.getenv("FLASK_SECRET_KEY") == "replace-this":
        raise SystemExit("Set FLASK_SECRET_KEY in .env to a random secret value before starting.")
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
