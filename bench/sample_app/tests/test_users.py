import sqlite3

from shopcart.users import add_user, find_user, init_db


def test_add_and_find():
    conn = sqlite3.connect(":memory:")
    init_db(conn)
    add_user(conn, "asha@example.com", "Asha")
    assert find_user(conn, "asha@example.com")["name"] == "Asha"
    assert find_user(conn, "nobody@example.com") is None
