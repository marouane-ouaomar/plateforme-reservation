from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pymongo import MongoClient

from . import config

_pool: ConnectionPool | None = None
_mongo: MongoClient | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            config.POSTGRES_DSN,
            min_size=2,
            max_size=config.PG_POOL_MAX,
            timeout=10,
            open=False,
            kwargs={"row_factory": dict_row},
        )
        _pool.open(wait=True, timeout=15)
    return _pool


@contextmanager
def pg():
    """Connexion PostgreSQL du pool ; commit à la sortie, rollback sur exception."""
    with pool().connection() as conn:
        yield conn


def mongo() -> MongoClient:
    global _mongo
    if _mongo is None:
        _mongo = MongoClient(config.MONGO_URL, serverSelectionTimeoutMS=3000, tz_aware=True)
    return _mongo


def mdb():
    return mongo()[config.MONGO_DB]


def hotels():
    return mdb()["hotels"]


def avis():
    return mdb()["avis"]


def close():
    global _pool, _mongo
    if _pool is not None:
        _pool.close()
        _pool = None
    if _mongo is not None:
        _mongo.close()
        _mongo = None
