import unicodedata
from datetime import date
from decimal import Decimal

from .errors import ApiError

MAX_NUITS = 30


def normaliser(texte: str) -> str:
    """Minuscules sans accents : clé de recherche des villes."""
    s = unicodedata.normalize("NFD", texte.strip().lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def valider_sejour(arrivee: date | None, depart: date | None) -> int:
    if arrivee is None or depart is None:
        raise ApiError(422, "dates_requises", "Renseignez une date d'arrivée et une date de départ.")
    if depart <= arrivee:
        raise ApiError(422, "dates_invalides", "La date de départ doit être après la date d'arrivée.")
    if arrivee < date.today():
        raise ApiError(422, "dates_passees", "La date d'arrivée est déjà passée.")
    nuits = (depart - arrivee).days
    if nuits > MAX_NUITS:
        raise ApiError(422, "sejour_trop_long", f"Un séjour est limité à {MAX_NUITS} nuits.")
    return nuits


def num(valeur):
    return float(valeur) if isinstance(valeur, Decimal) else valeur
