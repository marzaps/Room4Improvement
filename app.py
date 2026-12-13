"""Room4Improvement backend: accounts and lab reservations (Flask + SQLite)."""
import os
import secrets
import sqlite3
from datetime import date, datetime
from pathlib import Path

from flask import (Flask, abort, g, jsonify, redirect, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "room4improvement.db"

# static_folder=None: only the pages and folders listed below are public,
# so app.py and the database can't be downloaded from the browser.
app = Flask(__name__, static_folder=None)
app.config.update(
    # Without SECRET_KEY set, everyone is logged out when the server restarts.
    SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)


# ---------- Database ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)
    db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            fullname      TEXT NOT NULL,
            username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
            faculty_id    TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS labs (
            id       INTEGER PRIMARY KEY,
            name     TEXT NOT NULL,
            room     TEXT NOT NULL,
            capacity INTEGER NOT NULL
        )
    """)
    db.executemany(
        "INSERT OR IGNORE INTO labs VALUES (?, ?, ?, ?)",
        [(n, f"Comp Lab {n}", f"S-{499 + n * 2}", 60) for n in range(1, 7)],
    )
    db.execute("""
        CREATE TABLE IF NOT EXISTS reservations (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL REFERENCES users(id),
            lab        INTEGER NOT NULL REFERENCES labs(id),
            date       TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time   TEXT NOT NULL,
            students   INTEGER NOT NULL,
            status     TEXT NOT NULL DEFAULT 'Confirmed'
        )
    """)
    db.commit()
    db.close()


# ---------- Your frontend ----------
PAGES = {
    "home", "about", "availability", "labs", "login",
    "register", "reservations", "result", "unavailable",
}
PRIVATE_PAGES = {"labs", "availability", "result", "reservations", "unavailable"}


def logged_in():
    return "user_id" in session


@app.get("/")
@app.get("/<name>.html")
def pages(name="home"):
    if name not in PAGES:
        abort(404)
    if name in PRIVATE_PAGES and not logged_in():
        return redirect("/login.html")
    return send_from_directory(BASE_DIR, f"{name}.html")


@app.get("/<any(css, images, js, scripts):folder>/<path:filename>")
def assets(folder, filename):
    return send_from_directory(BASE_DIR / folder, filename)


@app.get("/messages.js")
def messages_js():
    return send_from_directory(BASE_DIR, "messages.js")


# ---------- Accounts ----------
@app.post("/register")
def register():
    fullname = request.form.get("fullname", "").strip()
    username = request.form.get("username", "").strip()
    faculty_id = request.form.get("faculty_id", "").strip()
    password = request.form.get("password", "")

    if not all([fullname, username, faculty_id, password]):
        return redirect("/register.html?error=missing")
    if len(password) < 8:
        return redirect("/register.html?error=short")

    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (fullname, username, faculty_id, password_hash) "
            "VALUES (?, ?, ?, ?)",
            (fullname, username, faculty_id, generate_password_hash(password)),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return redirect("/register.html?error=taken")

    return redirect("/login.html?registered=1")


@app.post("/login")
def login():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    user = get_db().execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()

    if user is None or not check_password_hash(user["password_hash"], password):
        return redirect("/login.html?error=invalid")

    session.clear()
    session["user_id"] = user["id"]
    return redirect(url_for("dashboard"))


@app.get("/dashboard")
def dashboard():
    return redirect("/labs.html" if logged_in() else "/login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login.html")


# ---------- Reservations ----------
def read_booking(data):
    """Check the booking details. Returns (booking, None) or (None, message)."""
    try:
        lab = int(data["lab"])
        students = int(data["students"])
        day = datetime.strptime(data["date"], "%Y-%m-%d").date()
        start = datetime.strptime(data["start"], "%H:%M").strftime("%H:%M")
        end = datetime.strptime(data["end"], "%H:%M").strftime("%H:%M")
    except (KeyError, TypeError, ValueError):
        return None, "Fill in the date, start time, end time and number of students."

    room = get_db().execute("SELECT capacity FROM labs WHERE id = ?", (lab,)).fetchone()
    if room is None:
        return None, "That laboratory does not exist."
    if day < date.today():
        return None, "Pick today or a future date."
    if end <= start:
        return None, "End time must be later than start time."
    if not 1 <= students <= room["capacity"]:
        return None, f"Number of students must be between 1 and {room['capacity']}."

    return {"lab": lab, "date": day.isoformat(), "start": start,
            "end": end, "students": students}, None


def is_free(booking):
    clash = get_db().execute(
        "SELECT 1 FROM reservations WHERE lab = :lab AND date = :date "
        "AND status = 'Confirmed' AND start_time < :end AND end_time > :start",
        booking,
    ).fetchone()
    return clash is None


@app.before_request
def protect_api():
    if request.path.startswith("/api/") and not logged_in():
        return jsonify(error="Please log in."), 401


@app.get("/api/labs")
def labs():
    rows = get_db().execute("SELECT id, name, room, capacity AS cap FROM labs ORDER BY id")
    return jsonify([dict(row) for row in rows])


@app.get("/api/availability")
def availability():
    booking, error = read_booking(request.args)
    if error:
        return jsonify(error=error), 400
    return jsonify(free=is_free(booking))


# ---------- TODO (other developer): booking ----------
def not_done():
    return jsonify(error="This feature is not available yet."), 501


@app.get("/api/reservations")
def my_reservations():
    # TODO: return the logged-in user's confirmed reservations as a JSON list.
    # User: session["user_id"]
    # Each item: {"id", "lab", "date", "start", "end", "status"}
    return not_done()


@app.post("/api/reservations")
def reserve():
    # TODO: save a booking in the reservations table.
    # Input: request.get_json() has lab, date, start, end, students.
    # Use read_booking() to validate and is_free() to check for clashes.
    # Save status as 'Confirmed'. Return 201 on success, 409 if taken.
    return not_done()


@app.post("/api/reservations/<int:reservation_id>/cancel")
def cancel(reservation_id):
    # TODO: set status to 'Cancelled', only if it belongs to session["user_id"].
    return not_done()


init_db()

if __name__ == "__main__":
    app.run(debug=True)  # debug=True is for your own computer only
