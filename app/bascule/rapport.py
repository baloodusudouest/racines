"""Rapport d'équivalence : l'arbre de Treemich et celui de Gramps disent-ils la même chose ?

Les deux côtés sont ramenés aux mêmes faits, écrits avec les identifiants de Treemich (attribut « treemich » côté
Gramps) : personnes, genre, lien Immich, naissance, décès, couples (avec mariage et divorce), liens parent/enfant,
fratries. Critère du conseil (point 3) : équivalent une fois les identifiants traduits, écarts listés. Les fratries
que Gramps déduit des familles sans que Treemich les ait écrites ne sont pas des erreurs : elles sont comptées à part.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

from .traduction import ATTRIBUT_IMMICH, ATTRIBUT_TREEMICH, Arbre


@dataclass
class Faits:
    personnes: set[str] = field(default_factory=set)
    genres: dict[str, int] = field(default_factory=dict)
    immich: dict[str, str] = field(default_factory=dict)
    naissances: dict[str, tuple] = field(default_factory=dict)
    deces: dict[str, object] = field(default_factory=dict)
    couples: dict[frozenset, tuple] = field(default_factory=dict)     # paire → (mariage, divorce)
    parents: set[tuple[str, str]] = field(default_factory=set)        # (parent, enfant)
    fratries: set[frozenset] = field(default_factory=set)


def _texte(t) -> str:
    """Un type Gramps arrive en texte (« Birth ») ou en objet ({"string": "Birth"}) selon le sens."""
    if isinstance(t, dict):
        return t.get("string") or str(t.get("value", ""))
    return t or ""


def _date(d: dict | None):
    if not d:
        return None
    j, m, a = (list(d.get("dateval") or [0, 0, 0]) + [0, 0, 0])[:3]
    return (a, m, j) if a else None


def _iso(d) -> str:
    if not d:
        return ""
    a, m, j = d
    return f"{a:04d}" + (f"-{m:02d}" if m else "") + (f"-{j:02d}" if m and j else "")


def faits_treemich(arbre: Arbre) -> Faits:
    f = Faits()
    for tid, p in arbre.personnes.items():
        f.personnes.add(tid)
        f.genres[tid] = p.genre
        if p.immich:
            f.immich[tid] = p.immich
        if p.naissance:
            f.naissances[tid] = p.naissance
        if p.deces is not None:
            f.deces[tid] = p.deces
    from .traduction import date_iso
    for paire, d in arbre.couples.items():
        f.couples[paire] = (_iso(date_iso(d["mariage"])), _iso(date_iso(d["divorce"])))
    for enfant, parents in arbre.parents.items():
        f.parents |= {(p, enfant) for p in parents}
    f.fratries = set(arbre.fratries)
    return f


def faits_gramps(personnes: list[dict], familles: list[dict], evenements: list[dict],
                 par_poignee: bool = False) -> tuple[Faits, list[str]]:
    """Faits lus dans Gramps (ou dans le plan, avant écriture). Une personne sans attribut « treemich » est listée.
    `par_poignee` (0.3.0, sauvegarde) : chaque personne est reconnue par sa poignée de Gramps, attribut ou non."""
    f, sans_id = Faits(), []
    ev = {e["handle"]: e for e in evenements}
    tid_de: dict[str, str] = {}
    for p in personnes:
        attributs = {_texte(a.get("type")): a.get("value", "") for a in p.get("attribute_list") or []}
        tid = p["handle"] if par_poignee else attributs.get(ATTRIBUT_TREEMICH)
        if not tid:
            nom = p.get("primary_name") or {}
            sans_id.append(f"{p.get('gramps_id') or p['handle']} ({nom.get('first_name', '')}) n'a pas d'attribut "
                           "« treemich » : personne ajoutée dans Gramps, hors comparaison.")
            continue
        tid_de[p["handle"]] = tid
        f.personnes.add(tid)
        f.genres[tid] = p.get("gender", 2)
        if attributs.get(ATTRIBUT_IMMICH):
            f.immich[tid] = attributs[ATTRIBUT_IMMICH]
        refs = p.get("event_ref_list") or []
        for index, cible in ((p.get("birth_ref_index", -1), f.naissances), (p.get("death_ref_index", -1), f.deces)):
            if index is not None and 0 <= index < len(refs):
                e = ev.get(refs[index].get("ref"))
                d = _date(e.get("date")) if e else None
                if cible is f.deces:
                    cible[tid] = d or "inconnue"
                elif d:
                    cible[tid] = d
    for fam in familles:
        parents = [tid_de.get(h) for h in (fam.get("father_handle"), fam.get("mother_handle")) if h]
        parents = [p for p in parents if p]
        enfants = [tid_de.get(c.get("ref")) for c in fam.get("child_ref_list") or []]
        enfants = [e for e in enfants if e]
        f.parents |= {(p, e) for p in parents for e in enfants}
        f.fratries |= {frozenset(paire) for paire in combinations(sorted(enfants), 2)}
        if len(parents) == 2 and _texte(fam.get("type")) == "Married":
            dates = {"Marriage": "", "Divorce": ""}
            for r in fam.get("event_ref_list") or []:
                e = ev.get(r.get("ref"))
                if e and _texte(e.get("type")) in dates:
                    dates[_texte(e.get("type"))] = _iso(_date(e.get("date")))
            f.couples[frozenset(parents)] = (dates["Marriage"], dates["Divorce"])
    return f, sans_id


def comparer(t: Faits, g: Faits) -> dict:
    ecarts: list[str] = []

    def manque(quoi: str, elements) -> None:
        for x in sorted(elements, key=str):
            ecarts.append(f"{quoi} : {_lisible(x)}")
    manque("Personne absente de Gramps", t.personnes - g.personnes)
    manque("Personne en plus dans Gramps", g.personnes - t.personnes)
    for nom, a, b in (("genre", t.genres, g.genres), ("lien Immich", t.immich, g.immich),
                      ("naissance", t.naissances, g.naissances), ("décès", t.deces, g.deces)):
        for tid in sorted(t.personnes & g.personnes):
            if a.get(tid) != b.get(tid):
                ecarts.append(f"{tid} : {nom} différent (Treemich {_lisible(a.get(tid))}, Gramps {_lisible(b.get(tid))})")
    manque("Couple absent de Gramps", set(t.couples) - set(g.couples))
    manque("Couple en plus dans Gramps", set(g.couples) - set(t.couples))
    for paire in sorted(set(t.couples) & set(g.couples), key=sorted):
        if t.couples[paire] != g.couples[paire]:
            ecarts.append(f"Couple {_lisible(paire)} : dates différentes (Treemich {t.couples[paire]}, "
                          f"Gramps {g.couples[paire]})")
    manque("Lien parent → enfant absent de Gramps", t.parents - g.parents)
    manque("Lien parent → enfant en plus dans Gramps", g.parents - t.parents)
    manque("Frères et sœurs de Treemich absents de Gramps", t.fratries - g.fratries)
    deduites = g.fratries - t.fratries
    return {
        "equivalent": not ecarts,
        "comptes": {
            "personnes": [len(t.personnes), len(g.personnes)],
            "couples": [len(t.couples), len(g.couples)],
            "liens_parent_enfant": [len(t.parents), len(g.parents)],
            "fratries_ecrites_dans_treemich": [len(t.fratries), len(t.fratries & g.fratries)],
            "liens_immich": [len(t.immich), len(g.immich)],
            "naissances_datees": [len(t.naissances), len(g.naissances)],
            "deces": [len(t.deces), len(g.deces)],
        },
        "ecarts": ecarts,
        "fratries_deduites": len(deduites),
        "fratries_deduites_exemples": [_lisible(x) for x in sorted(deduites, key=sorted)[:20]],
    }


def _lisible(x) -> str:
    if isinstance(x, frozenset):
        return " / ".join(sorted(x))
    if isinstance(x, tuple) and len(x) == 2 and all(isinstance(v, str) for v in x):
        return f"{x[0]} → {x[1]}"
    if isinstance(x, tuple) and len(x) == 3:
        return _iso(x)
    return "—" if x is None else str(x)
