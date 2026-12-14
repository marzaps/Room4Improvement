"""Room4Improvement backend: accounts and lab reservations (Flask + SQLite)."""
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from itertools import islice
from pathlib import Path

from flask import (Flask, abort, g, jsonify, redirect, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from counting import (combination, count_options, list_combinations, list_permutations,
                      permutation)

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "room4improvement.db"

# Faculty ID format. Example: 2024-12345 (4 digits, a dash, 5 digits).
# Change this one line to match the format your group agrees on.
FACULTY_ID_PATTERN = re.compile(r"^\d{4}-\d{5}$")
FACULTY_ID_HINT = "YYYY-NNNNN"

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
        CREATE TABLE IF NOT EXISTS faculty (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            fullname      TEXT NOT NULL,
            username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
            faculty_id    TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS laboratories (
            id       INTEGER PRIMARY KEY,
            name     TEXT NOT NULL,
            room     TEXT NOT NULL,
            capacity INTEGER NOT NULL
        )
    """)
    db.executemany(
        "INSERT OR IGNORE INTO laboratories VALUES (?, ?, ?, ?)",
        [(n, f"Comp Lab {n}", f"S-{499 + n * 2}", 60) for n in range(1, 7)],
    )
    db.execute("""
        CREATE TABLE IF NOT EXISTS reservations (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL REFERENCES faculty(id),
            lab        INTEGER NOT NULL REFERENCES laboratories(id),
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
    if not FACULTY_ID_PATTERN.match(faculty_id):
        return redirect("/register.html?error=badid")

    db = get_db()
    try:
        db.execute(
            "INSERT INTO faculty (fullname, username, faculty_id, password_hash) "
            "VALUES (?, ?, ?, ?)",
            (fullname, username, faculty_id,
             generate_password_hash(password, method="pbkdf2:sha256")),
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
        "SELECT * FROM faculty WHERE username = ?", (username,)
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

    room = get_db().execute("SELECT capacity FROM laboratories WHERE id = ?", (lab,)).fetchone()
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
    now = datetime.now()
    rows = get_db().execute(
        "SELECT id, name, room, capacity AS cap, EXISTS ("
        "  SELECT 1 FROM reservations r WHERE r.lab = laboratories.id AND r.status = 'Confirmed'"
        "  AND r.date = :date AND r.start_time <= :time AND r.end_time > :time"
        ") AS reserved FROM laboratories ORDER BY id",
        {"date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M")},
    )
    return jsonify([dict(row) for row in rows])


@app.get("/api/availability")
def availability():
    booking, error = read_booking(request.args)
    if error:
        return jsonify(error=error), 400
    return jsonify(free=is_free(booking))


# ---------- Counting principles ----------
TIME_SLOTS = [("07:00", "09:00"), ("09:00", "11:00"), ("11:00", "13:00"),
              ("13:00", "15:00"), ("15:00", "17:00"), ("17:00", "19:00")]


def slot_name(day, start, end):
    return f"{datetime.strptime(day, '%Y-%m-%d'):%a %d %b}, {start}-{end}"


@app.get("/api/options")
def options():
    """Fundamental counting principle, combinations and permutations."""
    try:
        students = int(request.args["students"])
        sections = int(request.args["sections"])
        sessions = int(request.args["sessions"])
        first = datetime.strptime(request.args["from"], "%Y-%m-%d").date()
        last = datetime.strptime(request.args["to"], "%Y-%m-%d").date()
    except (KeyError, ValueError):
        return jsonify(error="Fill in every field."), 400

    if first < date.today() or not 0 <= (last - first).days <= 6:
        return jsonify(error="Choose up to 7 days, starting today or later."), 400
    if students < 1 or not 1 <= sections <= 6 or not 1 <= sessions <= 10:
        return jsonify(error="Use at least 1 student, 1 to 6 sections and 1 to 10 sessions."), 400

    # No classes on Sunday.
    days = [(first + timedelta(n)).isoformat() for n in range((last - first).days + 1)
            if (first + timedelta(n)).weekday() != 6]
    labs = get_db().execute(
        "SELECT id, name FROM laboratories WHERE capacity >= ? ORDER BY id", (students,)
    ).fetchall()
    if not days or not labs:
        return jsonify(error="No class days or no lab big enough for that request."), 400

    # For every time slot, which suitable labs are free?
    free = {}
    for day in days:
        for start, end in TIME_SLOTS:
            free[(day, start, end)] = [
                lab["name"] for lab in labs
                if is_free({"lab": lab["id"], "date": day, "start": start, "end": end})
            ]

    # 1. Fundamental counting principle
    total = count_options([len(labs) * len(days) * len(TIME_SLOTS)])
    open_count = sum(len(names) for names in free.values())

    # 2. Combination: pick the weekly meeting times (order does not matter)
    usable = [slot for slot, names in free.items() if len(names) >= sections]
    n, r = len(usable), sessions
    schedules = [[slot_name(*slot) for slot in group]
                 for group in islice(list_combinations(usable, r), 5)]

    results = [
        {"title": f"{open_count} booking options",
         "work": [f"Suitable labs x days x time slots = {len(labs)} x {len(days)} x {len(TIME_SLOTS)} = {total}",
                  f"Minus {total - open_count} already reserved = {open_count}"],
         "examples": []},
        {"title": f"{combination(n, r)} possible schedules",
         "work": [f"n = {n} time slots with at least {sections} free lab(s), r = {r} session(s)",
                  f"C({n},{r}) = {n}! / ({r}! x {n - r}!) = {combination(n, r)}" if r <= n
                  else f"C({n},{r}) = 0 because r is greater than n"],
         "examples": ["; ".join(group) for group in schedules]},
    ]

    # 3. Permutation: which section gets which lab (order matters)
    slot = usable[0] if usable else next(iter(free))
    names, k = free[slot], sections
    m = len(names)
    results.append({
        "title": f"{permutation(m, k)} lab assignments",
        "work": [f"At {slot_name(*slot)}: n = {m} free labs, r = {k} section(s)",
                 f"P({m},{k}) = {m}! / {m - k}! = {permutation(m, k)}" if k <= m
                 else f"P({m},{k}) = 0 because r is greater than n"],
        "examples": [", ".join(f"Section {chr(65 + i)} in {name}" for i, name in enumerate(order))
                     for order in islice(list_permutations(names, k), 5)],
    })

    return jsonify(results=results)

# ---------- Booking ----------
@app.get("/api/reservations")
def my_reservations():
    rows = get_db().execute(
        "SELECT id, lab, date, start_time, end_time, status "
        "FROM reservations "
        "WHERE user_id = ? AND status = 'Confirmed' "
        "ORDER BY date, start_time",
        (session["user_id"],),
    ).fetchall()

    return jsonify([
        {"id": r["id"], "lab": r["lab"], "date": r["date"],
         "start": r["start_time"], "end": r["end_time"], "status": r["status"]}
        for r in rows
    ])


@app.post("/api/reservations")
def reserve():
    booking, error = read_booking(request.get_json(silent=True))
    if error:
        return jsonify(error=error), 400

    if not is_free(booking):
        return jsonify(error="That laboratory is already reserved at that time."), 409

    db = get_db()
    cur = db.execute(
        "INSERT INTO reservations (user_id, lab, date, start_time, end_time, students, status) "
        "VALUES (?, ?, ?, ?, ?, ?, 'Confirmed')",
        (session["user_id"], booking["lab"], booking["date"],
         booking["start"], booking["end"], booking["students"]),
    )
    db.commit()

    return jsonify(id=cur.lastrowid, lab=booking["lab"], date=booking["date"],
                   start=booking["start"], end=booking["end"],
                   status="Confirmed"), 201


@app.post("/api/reservations/<int:reservation_id>/cancel")
def cancel(reservation_id):
    db = get_db()
    cur = db.execute(
        "UPDATE reservations SET status = 'Cancelled' "
        "WHERE id = ? AND user_id = ? AND status = 'Confirmed'",
        (reservation_id, session["user_id"]),
    )
    db.commit()

    # 0 rows changed = wrong id, not your reservation, or already cancelled
    if cur.rowcount == 0:
        return jsonify(error="Reservation not found."), 404

    return jsonify(id=reservation_id, status="Cancelled")


init_db()

if __name__ == "__main__":
    app.run(debug=True)  # debug=True is for your own computer only
