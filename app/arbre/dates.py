"""Dates tapées en français ↔ dates de Gramps (tranche 2).

Formes comprises (choix du propriétaire, 13/12/2026) : « 12/03/1921 », « 12-03-1921 », « 12 mars 1921 », « 1er mars 1921 »,
« mars 1921 », « 03/1921 », « 1921 », « vers 1920 », « env. 1920 », « avant 1950 », « après 1950 »,
« entre 1920 et 1925 », « de 1920 à 1925 », « depuis 1920 »,
« jusqu'à 1925 ». Un texte vide veut dire « pas de date ». Tout le reste est refusé : rien
n'est écrit plutôt qu’une date inventée.

Date de Gramps (gramps.gen.lib.Date, forme JSON) : `modifier` 0 exacte, 1 avant, 2 après, 3 vers, 4 entre (range),
5 de… à (span) ; `dateval` = [jour, mois, année, false] (0 = inconnu) et 8 valeurs pour 4 et 5 (gramps-web-api,
`DATEVAL_MIN_LENGTH`). `sortval` = jour julien du début, comme Gramps le calcule (mois et jour inconnus comptés 1).
"""
from __future__ import annotations

import re
import unicodedata

MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre",
        "novembre", "decembre"]
ABREGES = {"janv": 1, "fevr": 2, "fev": 2, "avr": 4, "juil": 7, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
AFFICHE_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                "novembre", "décembre"]

EXACTE, AVANT, APRES, VERS, ENTRE, DE_A, DEPUIS, JUSQUA = 0, 1, 2, 3, 4, 5, 7, 8


class DateIncomprise(ValueError):
    pass


def _simplifier(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    t = t.replace("1er", "1").replace("–", "-").replace("'", " ").replace("’", " ")
    return re.sub(r"\s+", " ", t).strip(" .,")


def _jour_valide(j: int, m: int, a: int) -> bool:
    if not 1 <= m <= 12:
        return False
    jours = [31, 29 if (a % 4 == 0 and a % 100 != 0) or a % 400 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return 1 <= j <= jours[m - 1]


def _mois(mot: str) -> int:
    mot = mot.strip(".")
    if mot in MOIS:
        return MOIS.index(mot) + 1
    return ABREGES.get(mot, 0)


def _simple(t: str) -> tuple[int, int, int]:
    """Une date seule → (jour, mois, année) ; 0 = inconnu. Lève DateIncomprise."""
    t = t.strip()
    if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{3,4})", t):
        j, mo, a = int(m[1]), int(m[2]), int(m[3])
        if not _jour_valide(j, mo, a):
            raise DateIncomprise(f"« {t} » n'est pas une date du calendrier.")
        return j, mo, a
    if m := re.fullmatch(r"(\d{1,2})[/.-](\d{3,4})", t):
        mo, a = int(m[1]), int(m[2])
        if not 1 <= mo <= 12:
            raise DateIncomprise(f"« {t} » : mois inconnu.")
        return 0, mo, a
    if m := re.fullmatch(r"(\d{1,2}) ([a-z.]+) (\d{3,4})", t):
        j, mo, a = int(m[1]), _mois(m[2]), int(m[3])
        if not mo or not _jour_valide(j, mo, a):
            raise DateIncomprise(f"« {t} » n'est pas une date du calendrier.")
        return j, mo, a
    if m := re.fullmatch(r"([a-z.]+) (\d{3,4})", t):
        mo = _mois(m[1])
        if not mo:
            raise DateIncomprise(f"« {m[1]} » n'est pas un mois.")
        return 0, mo, int(m[2])
    if m := re.fullmatch(r"(\d{3,4})", t):
        if not int(m[1]):
            raise DateIncomprise("L'année 0 n'existe pas.")
        return 0, 0, int(m[1])
    raise DateIncomprise(f"Date incomprise : « {t} ».")


def _jour_julien(j: int, m: int, a: int) -> int:
    """Jour julien d'une date grégorienne (algorithme de Gramps, gregorian_sdn) ; mois / jour inconnus = 1."""
    if not a:
        return 0
    m, j = m or 1, j or 1
    annee = a + 4800 if a >= 0 else a + 4801
    if m > 2:
        m -= 3
    else:
        m += 9
        annee -= 1
    return ((annee // 100) * 146097) // 4 + ((annee % 100) * 1461) // 4 + (m * 153 + 2) // 5 + j - 32045


def comprendre(texte: str | None) -> dict | None:
    """Texte tapé → date Gramps (dict JSON), ou None si le texte est vide. Lève DateIncomprise."""
    t = _simplifier(texte or "")
    if not t:
        return None
    modif, debut, fin = EXACTE, t, ""
    if m := re.fullmatch(r"entre (.+) et (.+)", t):
        modif, debut, fin = ENTRE, m[1], m[2]
    elif m := re.fullmatch(r"(?:de|du) (.+?) (?:a|au) (.+)", t):
        modif, debut, fin = DE_A, m[1], m[2]
    elif m := re.fullmatch(r"(?:vers|environ|env\.?|circa|ca\.?)\s*(.+)", t):
        modif, debut = VERS, m[1]
    elif m := re.fullmatch(r"depuis (?:le )?(.+)", t):
        modif, debut = DEPUIS, m[1]
    elif m := re.fullmatch(r"jusqu ?(?:a|au) (?:le )?(.+)", t):
        modif, debut = JUSQUA, m[1]
    elif m := re.fullmatch(r"avant (?:le )?(.+)", t):
        modif, debut = AVANT, m[1]
    elif m := re.fullmatch(r"apres (?:le )?(.+)", t):
        modif, debut = APRES, m[1]
    elif m := re.fullmatch(r"le (.+)", t):
        debut = m[1]
    j, mo, a = _simple(debut)
    dateval: list = [j, mo, a, False]
    if fin:
        j2, mo2, a2 = _simple(fin)
        # 0.5.3 (Ultron) : un mois ou un jour inconnu ne compte pas (« entre mars 1920 et 1920 » est permis)
        debut_cmp = (a, mo if mo2 else 0, j if (j2 and mo2) else 0)
        fin_cmp = (a2, mo2 if mo else 0, j2 if (j and mo) else 0)
        if fin_cmp < debut_cmp:
            raise DateIncomprise("La fin vient avant le début.")
        dateval += [j2, mo2, a2, False]
    return {"_class": "Date", "calendar": 0, "modifier": modif, "quality": 0, "dateval": dateval,
            "text": "", "sortval": _jour_julien(j, mo, a), "newyear": 0}


def _une(j: int, m: int, a: int) -> str:
    if not a:
        return ""
    if not m:
        return str(a)
    if not j:
        return f"{AFFICHE_MOIS[m - 1]} {a}"
    return f"{'1er' if j == 1 else j} {AFFICHE_MOIS[m - 1]} {a}"


def afficher(date: dict | None) -> str:
    """Date Gramps (forme JSON lue dans l'API) → texte français, le même que celui qu'on peut taper."""
    if not isinstance(date, dict):
        return ""
    v = list(date.get("dateval") or [])
    if len(v) < 3:
        return (date.get("text") or "").strip()
    debut = _une(int(v[0] or 0), int(v[1] or 0), int(v[2] or 0))
    if not debut:
        return (date.get("text") or "").strip()
    modif = int(date.get("modifier") or 0)
    if modif in (ENTRE, DE_A) and len(v) >= 7:
        fin = _une(int(v[4] or 0), int(v[5] or 0), int(v[6] or 0))
        return f"entre {debut} et {fin}" if modif == ENTRE else f"de {debut} à {fin}"
    prefixe = {AVANT: "avant ", APRES: "après ", VERS: "vers ", DEPUIS: "depuis ", JUSQUA: "jusqu'à "}.get(modif, "")
    return prefixe + debut


def annee(date: dict | None) -> int:
    """Année de début (0 si aucune) : pour la recherche et le tri."""
    if not isinstance(date, dict):
        return 0
    v = date.get("dateval") or []
    return int(v[2] or 0) if len(v) >= 3 else 0


def annee_texte(texte: str | None) -> str:
    """L'année d'une date déjà affichée (« vers 1920 » → « v. 1920 », « 12 mars 1921 » → « 1921 ») : pour les cases."""
    if not texte:
        return ""
    m = re.search(r"(\d{3,4})", texte)
    if not m:
        return ""
    return ("v. " if texte.startswith("vers") else "") + m[1]
