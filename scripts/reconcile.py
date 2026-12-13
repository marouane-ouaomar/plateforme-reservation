#!/usr/bin/env python3
"""Contrôle (et réparation avec --fix) de la cohérence PostgreSQL <-> MongoDB."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import coherence  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--fix", action="store_true", help="applique les réparations")
a = ap.parse_args()
res = coherence.reparer() if a.fix else coherence.verifier()
print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
sys.exit(0 if (res["apres"]["coherent"] if a.fix else res["coherent"]) else 1)
