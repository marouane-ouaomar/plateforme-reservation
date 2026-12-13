"""Initialisation idempotente des deux bases (schéma PostgreSQL + index MongoDB)."""
import logging
import time

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from pymongo import ASCENDING, DESCENDING, GEOSPHERE

from . import config, db

log = logging.getLogger("bootstrap")
SQL_FILE = config.ROOT / "db" / "postgres" / "01_schema.sql"


def ensure_database():
    """Crée la base applicative si elle n'existe pas (utile avec un conteneur PostgreSQL déjà en service)."""
    info = conninfo_to_dict(config.POSTGRES_DSN)
    nom = info.get("dbname")
    try:
        psycopg.connect(config.POSTGRES_DSN, connect_timeout=5).close()
    except psycopg.OperationalError as exc:
        if "does not exist" not in str(exc):
            raise
        admin = make_conninfo(config.POSTGRES_DSN, dbname="postgres")
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nom)))
        log.info("Base %s créée", nom)


def init_postgres():
    ddl = SQL_FILE.read_text(encoding="utf-8")
    ensure_database()
    with psycopg.connect(config.POSTGRES_DSN, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(424242)")
        try:
            conn.execute(ddl)
        finally:
            conn.execute("SELECT pg_advisory_unlock(424242)")


def init_mongo():
    h, a = db.hotels(), db.avis()
    h.create_index([("localisation", GEOSPHERE)], name="geo_localisation")
    h.create_index([("ville_norm", ASCENDING), ("note_moyenne", DESCENDING)], name="ville_note")
    h.create_index([("equipements.code", ASCENDING)], name="equipements_code")
    h.create_index([("statut", ASCENDING)], name="statut")
    a.create_index([("hotel_id", ASCENDING), ("cree_le", DESCENDING)], name="avis_hotel_date")
    a.create_index([("hotel_id", ASCENDING), ("note_globale", ASCENDING)], name="avis_hotel_note")
    a.create_index([("code_reservation", ASCENDING)], unique=True, name="avis_code_unique")


def init_all(attente_s: int = 0):
    """Initialise les deux bases ; attente_s > 0 : réessaie tant que les serveurs démarrent."""
    fin = time.time() + attente_s
    while True:
        try:
            init_postgres()
            init_mongo()
            break
        except Exception as exc:  # noqa: BLE001
            if time.time() >= fin:
                raise
            log.warning("Bases pas encore prêtes (%s), nouvel essai…", type(exc).__name__)
            time.sleep(2)
    log.info("Bases initialisées")
