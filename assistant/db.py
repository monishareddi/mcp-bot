# Reads the Olist database. SQLite by default, PostgreSQL if DATABASE_URL is set.
import os
import sqlite3
import time
from decimal import Decimal

from . import config

MAX_SECONDS = 10


def is_postgres():
    return bool(os.environ.get("DATABASE_URL"))


def _plain(value):
    if isinstance(value, Decimal):
        return float(value)
    return value if value is None or isinstance(value, (int, float, str)) else str(value)


def _sqlite_guard(action, *_):
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
               sqlite3.SQLITE_RECURSIVE}
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def query(sql, params=(), limit=None):
    """Returns (column names, rows). Writes are refused by the database itself."""
    if is_postgres():
        import psycopg
        options = f"-c default_transaction_read_only=on -c statement_timeout={MAX_SECONDS * 1000}"
        with psycopg.connect(os.environ["DATABASE_URL"], options=options) as connection:
            # prepare=True also makes the server reject several statements in one string.
            cursor = connection.execute(sql.replace("?", "%s") if params else sql,
                                        params or None, prepare=True)
            if cursor.description is None:
                raise ValueError("Only SELECT queries are allowed")
            rows = cursor.fetchmany(limit) if limit else cursor.fetchall()
            return [c.name for c in cursor.description], [[_plain(v) for v in r] for r in rows]

    if not config.DB_FILE.exists():
        raise FileNotFoundError("There is no database yet. Run: python -m ml.load_data")
    connection = sqlite3.connect(f"{config.DB_FILE.as_uri()}?mode=ro", uri=True)
    try:
        connection.set_authorizer(_sqlite_guard)
        deadline = time.monotonic() + MAX_SECONDS
        connection.set_progress_handler(lambda: time.monotonic() > deadline, 10000)
        cursor = connection.execute(sql, params)
        if cursor.description is None:
            raise ValueError("Only SELECT queries are allowed")
        rows = cursor.fetchmany(limit) if limit else cursor.fetchall()
        return [c[0] for c in cursor.description], [list(r) for r in rows]
    finally:
        connection.close()


def copy_to_postgres():
    """Copies the Olist tables into DATABASE_URL. Fails if they already exist."""
    import psycopg
    from ml.load_data import SALES_VIEW
    source = sqlite3.connect(f"{config.DB_FILE.as_uri()}?mode=ro", uri=True)
    types = {"INTEGER": "BIGINT", "REAL": "DOUBLE PRECISION"}
    try:
        with psycopg.connect(os.environ["DATABASE_URL"]) as target:
            tables = source.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            for (table,) in tables:
                columns = [(c[1], types.get(c[2], "TEXT"))
                           for c in source.execute(f'PRAGMA table_info("{table}")')]
                target.execute(f'CREATE TABLE "{table}" ({", ".join(f"{n} {t}" for n, t in columns)})')
                with target.cursor().copy(f'COPY "{table}" FROM STDIN') as copy:
                    for row in source.execute(f'SELECT * FROM "{table}"'):
                        copy.write_row(row)
            target.execute(SALES_VIEW)
    finally:
        source.close()
