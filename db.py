"""All database work. Fixed, parameterised SQL only - the LLM never writes SQL.
Uses PostgreSQL if DATABASE_URL is set, otherwise the SQLite file movie_booking.db."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "movie_booking.db")
IST = timezone(timedelta(hours=5, minutes=30))
LOCATIONS = ["Sulur", "Gandhipuram", "Peelamedu"]
SEATS = [f"{r}{n}" for r in "ABCDE" for n in range(1, 31)]
COLS = "ticket_id, movie_name, customer_name, show_time, seat_number, ticket_price, location"

# Used only when there is no movie_booking.db. Made-up demo rows.
SAMPLE = [
    ("T101", "Leo", "Arun", "10:30 AM", "A1", 180.0),
    ("T102", "Jailer", "Priya", "02:00 PM", "B5", 200.0),
    ("T103", "Vikram", "Kumar", "06:30 PM", "C3", 250.0),
    ("T104", "Amaran", "Divya", "02:30 PM", "D4", 220.0),
]


def pg_url():
    return os.environ.get("DATABASE_URL", "")


@contextmanager
def connect(write=False):
    """Yields run(sql, params) -> rows. Commits on success, rolls back on error."""
    if pg_url():
        import psycopg
        with psycopg.connect(pg_url()) as conn:
            if write:  # one writer at a time: no double booking
                conn.execute("SELECT pg_advisory_xact_lock(1)")

            def run(sql, params=()):
                cur = conn.execute(sql.replace("?", "%s"), params)
                return cur.fetchall() if cur.description else []
            yield run
    else:
        conn = sqlite3.connect(DB_FILE, timeout=10, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield lambda sql, params=(): conn.execute(sql, params).fetchall()
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _source_rows():
    """Rows used to fill a new PostgreSQL database: your .db file if present."""
    if os.path.exists(DB_FILE):
        conn = sqlite3.connect(DB_FILE)
        rows = conn.execute("SELECT ticket_id, movie_name, customer_name, show_time, "
                            "seat_number, ticket_price FROM tickets").fetchall()
        conn.close()
        return rows
    return SAMPLE


def init():
    seed = _source_rows() if pg_url() else SAMPLE
    with connect(write=True) as run:
        run("CREATE TABLE IF NOT EXISTS tickets (ticket_id TEXT PRIMARY KEY, "
            "movie_name TEXT NOT NULL, customer_name TEXT NOT NULL, show_time TEXT, "
            "seat_number TEXT, ticket_price REAL)")
        if pg_url():
            run("ALTER TABLE tickets ADD COLUMN IF NOT EXISTS location TEXT")
            run("ALTER TABLE tickets ADD COLUMN IF NOT EXISTS status TEXT")
        else:
            have = [c[1] for c in run("PRAGMA table_info(tickets)")]
            for col in ("location", "status"):
                if col not in have:
                    run(f"ALTER TABLE tickets ADD COLUMN {col} TEXT")
        if run("SELECT COUNT(*) FROM tickets")[0][0] == 0:
            for row in seed:
                run("INSERT INTO tickets (ticket_id, movie_name, customer_name, show_time, "
                    "seat_number, ticket_price) VALUES (?,?,?,?,?,?)", row)


def movies():
    """{movie name: price}"""
    with connect() as run:
        return dict(run("SELECT movie_name, MAX(ticket_price) FROM tickets "
                        "GROUP BY movie_name ORDER BY movie_name"))


def show_times(movie, days=7):
    """Upcoming shows for the next few days, built from the movie's usual timings."""
    with connect() as run:
        rows = run("SELECT DISTINCT show_time FROM tickets "
                   "WHERE movie_name = ? AND show_time IS NOT NULL", (movie,))
    times = sorted({datetime.strptime(r[0][-8:], "%I:%M %p").time() for r in rows})
    now = datetime.now(IST).replace(tzinfo=None)
    shows = [datetime.combine(now.date() + timedelta(d), t) for d in range(days) for t in times]
    return [s.strftime("%d-%m-%Y %I:%M %p") for s in shows if s > now]


def _taken(run, movie, show_time, location):
    # Old rows have no date or location, so they block that seat for every date/location.
    rows = run("SELECT seat_number FROM tickets WHERE movie_name = ? AND show_time IN (?, ?) "
               "AND (location = ? OR location IS NULL) AND status IS NULL",
               (movie, show_time, show_time[-8:], location))
    return {r[0] for r in rows}


def free_seats(movie, show_time, location):
    with connect() as run:
        taken = _taken(run, movie, show_time, location)
    return [s for s in SEATS if s not in taken]


def book(movie, location, show_time, seats, name):
    """Returns the new ticket IDs, or None if any seat is already taken."""
    with connect(write=True) as run:
        if set(seats) & _taken(run, movie, show_time, location):
            return None
        price = run("SELECT MAX(ticket_price) FROM tickets WHERE movie_name = ?", (movie,))[0][0]
        nums = [int(r[0][1:]) for r in run("SELECT ticket_id FROM tickets")]
        ids = []
        for i, seat in enumerate(seats, 1):
            ids.append(f"T{max(nums, default=100) + i}")
            run(f"INSERT INTO tickets ({COLS}) VALUES (?,?,?,?,?,?,?)",
                (ids[-1], movie, name, show_time, seat, price, location))
    return ids


def find(ticket_id, name):
    """A ticket is returned only when both the ID and the customer name match."""
    with connect() as run:
        rows = run(f"SELECT {COLS} FROM tickets WHERE ticket_id = ? "
                   "AND LOWER(customer_name) = ? AND status IS NULL",
                   (ticket_id.strip().upper(), name.strip().lower()))
    return dict(zip(COLS.split(", "), rows[0])) if rows else None


def cancel(ticket_id, name):
    """Marks the ticket cancelled (the record is kept, so IDs are never reused)."""
    with connect(write=True) as run:
        rows = run("UPDATE tickets SET status = 'CANCELLED' WHERE ticket_id = ? "
                   "AND LOWER(customer_name) = ? AND status IS NULL RETURNING ticket_id",
                   (ticket_id.strip().upper(), name.strip().lower()))
    return bool(rows)
