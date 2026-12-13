#!/usr/bin/env python3
"""Au premier démarrage du conteneur : attend les bases, puis charge le jeu de données si elles sont vides."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app import bootstrap, config  # noqa: E402

bootstrap.init_all(attente_s=90)
if os.getenv("AUTO_SEED", "1") == "1":
    with psycopg.connect(config.POSTGRES_DSN) as c:
        vide = c.execute("SELECT count(*) FROM hotel").fetchone()[0] == 0
    if vide:
        print("Bases vides : chargement du jeu de données (300 hôtels, 50 000 réservations)…", flush=True)
        subprocess.run([sys.executable, str(Path(__file__).with_name("seed.py")), "--reset"], check=True)
    else:
        print("Données déjà présentes : aucun rechargement.", flush=True)
