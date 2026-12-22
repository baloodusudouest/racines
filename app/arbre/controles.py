"""À traiter, tranche 4 (0.7.0) : incohérences de l'arbre, visages Immich et contacts carnet hors de l'arbre,
dates différentes entre carnet et l'arbre. Règles : docs/tranche-4.md (cadrage du propriétaire du 13/12/2026).

Une date de l'arbre à qualificatif (vers, avant, entre…), estimée ou calculée, ou d'un autre calendrier, n'est jamais
comparée ni écrasée (Ultron 9). Les liens d'adoption, de famille d'accueil ou de beaux-parents ne sont pas contrôlés
(Ultron 8). Pas de contrôle d'âge maximal (choix du propriétaire du 13/12/2026 : il signalerait presque tous les ancêtres). Les comparaisons se font
sur la précision commune : une année seule ne contredit pas un jour précis de la même année. Chaque ligne a une clé
qui contient les valeurs comparées : « écartée », elle revient si une valeur change.
"""
from __future__ import annotations

from datetime import date as _date

from . import dates
from .modele import Arbre, sans_accents, texte_type

AGE_PARENT_MIN = 14        # choix du propriétaire : parent trop jeune sous 14 ans d'écart


# ---------------------------------------------------------------- dates de l'arbre
def date_exacte(ev: dict | None) -> tuple[int, int, int] | None:
    """(année, mois, jour) d'un événement à date simple (sans qualificatif) ; 0 = inconnu. None sinon."""
    if not ev:
        return None
    d = ev.get("date") or {}
    if int(d.get("modifier") or 0) != 0 or int(d.get("quality") or 0) != 0 or int(d.get("calendar") or 0) != 0:
        return None
    v = list(d.get("dateval") or [])
    if len(v) < 3 or not v[2]:
        return None
    return int(v[2]), int(v[1] or 0), int(v[0] or 0)


def _avant(a: tuple, b: tuple) -> bool:
    """a vient-il strictement avant b, sur leur précision commune ?"""
    if a[0] != b[0]:
        return a[0] < b[0]
    if a[1] and b[1] and a[1] != b[1]:
        return a[1] < b[1]
    if a[1] and b[1] and a[2] and b[2]:
        return a[2] < b[2]
    return False


def naissance(arbre: Arbre, h: str):
    return date_exacte(arbre.evenement(arbre.personnes[h], "birth_ref_index"))


def deces(arbre: Arbre, h: str):
    return date_exacte(arbre.evenement(arbre.personnes[h], "death_ref_index"))


def texte(d: tuple | None) -> str:
    if not d:
        return ""
    return dates.afficher({"dateval": [d[2], d[1], d[0], False], "modifier": 0})


# ---------------------------------------------------------------- incohérences
def incoherences(arbre: Arbre, aujourd_hui: _date | None = None) -> list[dict]:
    jour = aujourd_hui or _date.today()
    maintenant = (jour.year, jour.month, jour.day)
    res: list[dict] = []

    def point(code: str, h: str, autre: str, texte_: str, valeurs: str) -> None:
        res.append({"cle": f"incoh|{code}|{h}|{autre}|{valeurs}", "code": code, "poignee": h, "autre": autre,
                    "nom": arbre.nom(h), "texte": texte_})

    for h, p in arbre.personnes.items():
        n, d = naissance(arbre, h), deces(arbre, h)
        if n and d and _avant(d, n):
            point("deces-avant", h, "", f"Décès ({texte(d)}) avant la naissance ({texte(n)}).", f"{n}{d}")
        for quoi, x in (("naissance", n), ("décès", d)):
            if x and _avant(maintenant, x):
                point("futur", h, quoi, f"{quoi.capitalize()} dans le futur ({texte(x)}).", str(x))
    for f in arbre.familles.values():
        for ref in f.get("child_ref_list") or []:
            e = ref.get("ref")
            if e not in arbre.personnes:
                continue
            ne = naissance(arbre, e)
            if not ne:
                continue
            for q, rel in ((f.get("father_handle"), ref.get("frel")), (f.get("mother_handle"), ref.get("mrel"))):
                if not q or q not in arbre.personnes or not _de_naissance(rel):
                    continue
                nq, dq = naissance(arbre, q), deces(arbre, q)
                if nq and _avant(ne, nq):
                    point("avant-parent", e, q, f"Né(e) ({texte(ne)}) avant son parent {arbre.nom(q)} ({texte(nq)}).",
                          f"{ne}{nq}")
                elif nq and ne[0] - nq[0] < AGE_PARENT_MIN:
                    point("parent-jeune", e, q, f"{arbre.nom(q)} n'avait que {ne[0] - nq[0]} ans à sa naissance.",
                          f"{ne[0]}{nq[0]}")
                if dq:
                    mere = arbre.personnes[q].get("gender") == 0
                    apres = _avant(dq, ne) if mere else ne[0] - dq[0] >= 2
                    if apres:
                        qui = "sa mère" if mere else "son père"
                        point("apres-deces", e, q, f"Né(e) ({texte(ne)}) après le décès de {qui} {arbre.nom(q)} "
                                                   f"({texte(dq)}).", f"{ne}{dq}")
    return sorted(res, key=lambda x: sans_accents(x["nom"]))


def _de_naissance(rel) -> bool:
    """Lien parent → enfant « de naissance » (Birth, ou non précisé) ; adoption, accueil, beau-parent : non."""
    return texte_type(rel) in ("", "Birth", "1")


# ---------------------------------------------------------------- identifiants pour carnet
def id_carnet(arbre: Arbre, h: str) -> str:
    return arbre.attributs(h).get("treemich") or h


def index_carnet(arbre: Arbre) -> dict[str, str]:
    """Identifiant que carnet connaît → poignée Gramps (anciens identifiants de fiches fusionnées compris)."""
    res = {}
    for h, p in arbre.personnes.items():
        res[id_carnet(arbre, h)] = h
        res[h] = h
        for a in p.get("attribute_list") or []:
            if texte_type(a.get("type")) == "id fusionné" and a.get("value"):
                res[str(a["value"])] = h
    return res


# ---------------------------------------------------------------- hors de l'arbre
def visages_hors_arbre(arbre: Arbre, personnes_immich: list[dict], deja_montres: set[str] = frozenset()) -> list[dict]:
    """Personnes nommées d'Immich qu'aucune fiche ne relie. Les masquées d'Immich ne sont pas montrées, ni celles déjà
    montrées par un contact de carnet relié à ce visage (un même humain une seule fois, Ultron 10)."""
    relies = {arbre.attributs(h).get("Immich") for h in arbre.personnes}
    return sorted(({"cle": f"immich|{p['id']}", "immich": p["id"], "nom": p["nom"], "naissance": p.get("naissance", "")}
                   for p in personnes_immich
                   if p["id"] not in relies and p["id"] not in deja_montres and not p.get("masque")),
                  key=lambda x: sans_accents(x["nom"]))


SANS_GROUPE = "(sans groupe)"


def groupe_montre(c: dict, groupes: set[str] | None) -> bool:
    """0.8.0 (choix du propriétaire) : un contact est montré s'il est proche, si un de ses groupes est coché (un seul
    suffit), ou s'il n'a aucun groupe et que « Sans groupe » est coché. groupes None : pas de filtre."""
    if groupes is None or c.get("proche"):
        return True
    siens = c.get("groupes") or []
    return any(g in groupes for g in siens) if siens else SANS_GROUPE in groupes


def visages_caches(contacts: list[dict], groupes: set[str] | None) -> set[str]:
    """Visages Immich des contacts cachés par les groupes : cachés aussi de « Visages hors de l'arbre »."""
    return {c["immich_id"] for c in contacts if c.get("immich_id") and not groupe_montre(c, groupes)}


def contacts_hors_arbre(arbre: Arbre, contacts: list[dict], groupes: set[str] | None = None) -> list[dict]:
    """Contacts de personnes, proches ou reliés à Immich, sans lien vers une fiche existante de l'arbre (0.8.0 : et
    d'un groupe montré)."""
    index = index_carnet(arbre)
    res = []
    for c in contacts:
        if c.get("arbre") and c["arbre"] in index:
            continue
        if not (c.get("proche") or c.get("immich_id")):
            continue
        if not groupe_montre(c, groupes):
            continue
        # une fiche porte déjà le visage Immich de ce contact (ajout dont la liaison carnet a échoué, Ultron 6) :
        # proposer de relier à elle plutôt que d'ajouter un doublon
        meme = [h for h in arbre.personnes if c.get("immich_id") and arbre.attributs(h).get("Immich") == c["immich_id"]]
        res.append({"cle": f"contact|{c['uid']}", **c, "lien_perdu": bool(c.get("arbre")),
                     "suggestion": {"poignee": meme[0], "nom": arbre.nom(meme[0])} if meme else None})
    return sorted(res, key=lambda x: sans_accents(x["nom"]))


# ---------------------------------------------------------------- dates différentes de carnet
def _iso_carnet(valeur: str) -> tuple[int, int, int] | None:
    """« AAAA-MM-JJ » → (a, m, j) ; « --MM-JJ » → (0, m, j) ; autre → None."""
    v = (valeur or "").strip()
    try:
        if v.startswith("--") and len(v) == 7:
            return 0, int(v[2:4]), int(v[5:7])
        if len(v) == 10 and v[4] == "-":
            return int(v[:4]), int(v[5:7]), int(v[8:10])
        if len(v) == 7 and v[4] == "-":
            return int(v[:4]), int(v[5:7]), 0
        if len(v) == 4 and v.isdigit():
            return int(v), 0, 0
    except ValueError:
        return None
    return None


def _difference(c: tuple, a: tuple) -> bool:
    """carnet et l'arbre se contredisent-ils, sur ce qu'ils savent tous les deux ?"""
    if c[0] and a[0] and c[0] != a[0]:
        return True
    if c[1] and a[1] and c[1] != a[1]:
        return True
    if c[1] and a[1] and c[2] and a[2] and c[2] != a[2]:
        return True
    return False


def _iso(d: tuple) -> str:
    return f"{d[0]:04d}-{d[1]:02d}-{d[2]:02d}" if d[0] and d[1] and d[2] else ""


def _gardee_par_icloud(annee: int) -> bool:
    """iCloud prend 1900 et les années 1604 et avant pour « année inconnue » (Ultron 5)."""
    return annee != 1900 and annee > 1604


def desaccords(arbre: Arbre, contacts: list[dict]) -> list[dict]:
    index = index_carnet(arbre)
    res = []
    for c in contacts:
        h = index.get(c.get("arbre") or "")
        if not h:
            continue
        for champ, valeur_c, ev in (("naissance", c.get("naissance"),
                                     arbre.evenement(arbre.personnes[h], "birth_ref_index")),
                                    ("deces", c.get("deces"), arbre.evenement(arbre.personnes[h], "death_ref_index"))):
            dc, da = _iso_carnet(valeur_c or ""), date_exacte(ev)
            if not dc or not da or not _difference(dc, da):
                continue
            # date que l'arbre recevrait : celle de carnet, complétée de l'année de l'arbre si carnet ne l'a pas
            vers_arbre = (dc[0] or da[0], dc[1], dc[2])
            vers_carnet = _iso(da) if _gardee_par_icloud(da[0]) else ""
            pourquoi = ("" if vers_carnet else "date incomplète" if not _iso(da) else "année que iCloud ne garde pas")
            res.append({"cle": f"date|{c['uid']}|{h}|{champ}|{valeur_c}|{_iso(da) or da}", "uid": c["uid"],
                        "poignee": h, "nom": arbre.nom(h), "champ": champ,
                        "carnet": texte(dc) if dc[0] else f"{dc[2]}/{dc[1]:02d} (sans année)",
                        "arbre": texte(da), "vers_arbre": texte(vers_arbre),
                        "vers_carnet": vers_carnet,       # vide : rien d'écrivable dans carnet (voir « pourquoi »)
                        "pourquoi": pourquoi, "attendu": valeur_c or ""})
    return sorted(res, key=lambda x: sans_accents(x["nom"]))
