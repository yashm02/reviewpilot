import sqlite3


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT)")


def add_user(conn: sqlite3.Connection, email: str, name: str) -> int:
    cur = conn.execute("INSERT INTO users (email, name) VALUES (?, ?)", (email, name))
    return cur.lastrowid


def find_user(conn: sqlite3.Connection, email: str) -> dict | None:
    row = conn.execute("SELECT id, email, name FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        return None
    return {"id": row[0], "email": row[1], "name": row[2]}
