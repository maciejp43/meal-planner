"""Transactional JSON documents in Postgres; local mode still uses atomic files."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
import json
import os

ROOT = Path(__file__).resolve().parent.parent
current = ContextVar('meal_documents', default=None)


def key(path):
    return str(Path(path).relative_to(ROOT / 'data'))


def read(path):
    return deepcopy(current.get()[key(path)])


def write(path, value):
    current.get()[key(path)] = deepcopy(value)


def exists(path):
    return key(path) in current.get() if current.get() is not None else Path(path).exists()


def connection():
    import psycopg
    return psycopg.connect(os.environ['DATABASE_URL'], connect_timeout=10)


@contextmanager
def transaction(write_access=False):
    """Lock the shared state row for a mutation, then commit all changed documents once."""
    from psycopg.types.json import Jsonb
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute('SELECT documents FROM meal_state WHERE id = 1' + (' FOR UPDATE' if write_access else ''))
            row = cursor.fetchone()
            if row is None:
                raise RuntimeError('Hosted data has not been initialized')
            documents = row[0]
            before = deepcopy(documents)
            token = current.set(documents)
            try:
                yield documents
                if write_access and documents != before:
                    cursor.execute('UPDATE meal_state SET documents=%s, revision=revision+1, updated_at=now() WHERE id=1', (Jsonb(documents),))
            finally:
                current.reset(token)


def seed():
    """Run explicitly once. A deployment or repeated invocation never overwrites live data."""
    from psycopg.types.json import Jsonb
    documents = {str(path.relative_to(ROOT / 'data')): json.loads(path.read_text())
                 for path in (ROOT / 'data').rglob('*.json') if path.name != 'cart_pending.json'}
    with connection() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS meal_state (id integer PRIMARY KEY CHECK (id=1), documents jsonb NOT NULL, revision bigint NOT NULL DEFAULT 1, updated_at timestamptz NOT NULL DEFAULT now())')
        result = conn.execute('INSERT INTO meal_state(id, documents) VALUES (1, %s) ON CONFLICT (id) DO NOTHING', (Jsonb(documents),))
        return result.rowcount == 1
