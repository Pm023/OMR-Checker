import csv
import os
import sqlite3
from datetime import datetime

DB_PATH = "results.db"
CSV_PATH = "results.csv"


def _table_columns(con, table: str):
    cur = con.cursor()
    cur.execute(f"PRAGMA table_info({table})")
    return [r[1] for r in cur.fetchall()]


def init_db():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    # Create table if not exists (new schema uses timestamp)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            roll_number TEXT NOT NULL,
            total_questions INTEGER NOT NULL,
            correct INTEGER NOT NULL,
            wrong INTEGER NOT NULL,
            blank INTEGER NOT NULL,
            score REAL NOT NULL
        )
        """
    )
    con.commit()

    # If older schema exists, we DO NOT drop it.
    # We just ensure timestamp exists (optional) so SELECT can work.
    cols = _table_columns(con, "results")
    if "timestamp" not in cols and "scanned_at" in cols:
        # add timestamp column (nullable) and backfill from scanned_at
        cur.execute("ALTER TABLE results ADD COLUMN timestamp TEXT")
        cur.execute("UPDATE results SET timestamp = scanned_at WHERE timestamp IS NULL")
        con.commit()

    con.close()


def _ensure_csv_header():
    if os.path.exists(CSV_PATH):
        return
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "roll_number", "total_questions", "correct", "wrong", "blank", "score"])


def save_result(roll_number: str, total_questions: int, correct: int, wrong: int, blank: int, score: float):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # ---- CSV ----
    _ensure_csv_header()
    with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([ts, roll_number, int(total_questions), int(correct), int(wrong), int(blank), float(score)])

    # ---- SQLite ----
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cols = _table_columns(con, "results")

    # Insert compatible with BOTH schemas
    if "scanned_at" in cols:
        cur.execute(
            """
            INSERT INTO results(scanned_at, roll_number, total_questions, correct, wrong, blank, score)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, roll_number, int(total_questions), int(correct), int(wrong), int(blank), float(score)),
        )

        # also fill timestamp if present
        if "timestamp" in cols:
            cur.execute("UPDATE results SET timestamp = scanned_at WHERE timestamp IS NULL")

    else:
        cur.execute(
            """
            INSERT INTO results(timestamp, roll_number, total_questions, correct, wrong, blank, score)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, roll_number, int(total_questions), int(correct), int(wrong), int(blank), float(score)),
        )

    con.commit()
    con.close()


def fetch_db_rows(limit: int = 200):
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cols = _table_columns(con, "results")
    time_col = "scanned_at" if "scanned_at" in cols else "timestamp"

    cur.execute(
        f"""
        SELECT {time_col}, roll_number, total_questions, correct, wrong, blank, score
        FROM results
        ORDER BY id DESC
        LIMIT ?
        """,
        (int(limit),),
    )
    rows = cur.fetchall()
    con.close()
    return rows