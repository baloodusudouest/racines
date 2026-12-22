"""Traduction de l'arbre de Treemich (liens deux à deux) en objets Gramps (personnes, événements, lieux, familles).

Règles du conseil du 12/12/2026 (dossier Racines, point 3) :
- un enfant avec un seul parent connu → famille de ce parent seul ;
- deux parents sans lien de conjoint → famille de type « Unknown » ;
- un couple (SPOUSE_OF) → famille de type « Married », avec ses enfants communs ; mariage et divorce sont des
  événements de la famille ;
- un remariage → une famille par couple (les demi-frères et sœurs le restent) ;
- une fratrie sans parent connu → famille sans parents (« fratrie ») ; si l'un des deux a déjà des parents, il
  entre aussi dans cette famille sans parents (rien n'est inventé) et la paire est listée « à vérifier ».

Les poignées (handles) sont fixées d'après les identifiants de Treemich : une deuxième traduction du même instantané
donne les mêmes objets, et l'identifiant Treemich reste lisible dans Gramps (attribut « treemich »).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

# Genre de Gramps : 0 femme, 1 homme, 2 inconnu, 3 autre (accepté par Gramps Web API)
FEMME, HOMME, INCONNU, AUTRE = 0, 1, 2, 3
GENRES = {"FEMALE": FEMME, "MALE": HOMME, "UNKNOWN": INCONNU, "": INCONNU}

ATTRIBUT_TREEMICH = "treemich"
ATTRIBUT_IMMICH = "Immich"
ATTRIBUT_GENRE_BRUT = "genre treemich"

# Clés déjà comprises : toute autre clé est listée dans le rapport (« champs non repris »)
CLES_PERSONNE = {"id", "name", "profile", "externalIdentities", "createdAt", "updatedAt", "treeId",
                 "thumbnail", "thumbnailUrl", "avatarUrl",
                 # 0.1.2 : vus sur le vrai Treemich (12/12/2026) ; vignette refaite depuis Immich, rien à reprendre
                 "thumbnailPath", "hasRelationship", "displayName", "birthDate"}
CLES_PROFIL = {"givenName", "surname", "gender", "displayNameOverride", "id", "externalIds", "nicknames"}
CLES_EVENEMENT = {"id", "eventType", "year", "month", "day", "personId", "createdAt", "updatedAt",
                  "place", "placeName", "location", "latitude", "longitude", "lat", "lng", "lon",
                  "dateQualifier", "endYear", "endMonth", "endDay", "notes", "citations", "customLabel", "familyId"}
CLES_RELATION = {"id", "fromPersonId", "toPersonId", "type", "marriageAnniversaryDate", "divorceDate",
                 "createdAt", "updatedAt", "treeId", "familyId"}
TYPES_LIEN = {"SPOUSE_OF", "PARENT_OF", "CHILD_OF", "SIBLING_OF"}
TYPES_LAISSES = {"FRIEND_OF"}    # choix du propriétaire du 12/12/2026 : l'amitié reste dans Treemich, pas dans l'arbre

# 0.1.2 : champs connus mais pas encore traduits ; tous vides sur le vrai Treemich (12/12/2026). Une valeur qui
# apparaîtrait est listée « non repris » (jamais perdue en silence) : date « vers / avant », période, note, source…
VIDES_EVENEMENT = {"endYear": None, "endMonth": None, "endDay": None, "notes": None, "customLabel": None,
                   "familyId": None, "citations": [], "dateQualifier": "EXACT"}

Date = tuple[int, int, int]    # (année, mois, jour), 0 = inconnu


# ================================================================ lecture de l'instantané

@dataclass
class Personne:
    tid: str
    prenom: str
    nom: str
    genre: int
    genre_brut: str
    immich: str = ""
    surnoms: str = ""
    naissance: Date | None = None
    deces: Date | str | None = None          # « inconnue » : décès enregistré sans date
    lieu_naissance: dict | None = None
    lieu_deces: dict | None = None


@dataclass
class Arbre:
    personnes: dict[str, Personne] = field(default_factory=dict)
    couples: dict[frozenset, dict] = field(default_factory=dict)       # paire → {mariage, divorce}
    parents: dict[str, set[str]] = field(default_factory=dict)          # enfant → parents
    fratries: set[frozenset] = field(default_factory=set)
    ecarts: list[str] = field(default_factory=list)                     # ce qui n'a pas pu être repris
    champs_inconnus: dict[str, set[str]] = field(default_factory=lambda: {"personne": set(), "profil": set(),
                                                                          "evenement": set(), "relation": set()})


def date_iso(texte: str | None) -> Date | None:
    """« AAAA », « AAAA-MM » ou « AAAA-MM-JJ… » → (a, m, j) ; vide ou illisible → None."""
    texte = (texte or "").strip()[:10]
    if not texte:
        return None
    morceaux = texte.split("-")
    try:
        a = int(morceaux[0])
        m = int(morceaux[1]) if len(morceaux) > 1 else 0
        j = int(morceaux[2]) if len(morceaux) > 2 else 0
    except ValueError:
        return None
    return (a, m, j) if a > 0 else None


def _date_evenement(e: dict) -> Date | None:
    a = e.get("year") or 0
    if not a:
        return None
    m = e.get("month") or 0
    j = (e.get("day") or 0) if m else 0
    return (int(a), int(m), int(j))


def _lieu(e: dict) -> dict | None:
    """Lieu d'un événement de Treemich, quelle que soit sa forme : texte, ou objet {name, latitude, longitude}."""
    brut = e.get("place") or e.get("placeName") or e.get("location")
    nom, lat, lon = "", e.get("latitude", e.get("lat")), e.get("longitude", e.get("lng", e.get("lon")))
    if isinstance(brut, dict):
        nom = brut.get("name") or brut.get("label") or brut.get("displayName") or ""
        lat = brut.get("latitude", brut.get("lat", lat))
        lon = brut.get("longitude", brut.get("lng", brut.get("lon", lon)))
    elif isinstance(brut, str):
        nom = brut
    nom = (nom or "").strip()
    if not nom:
        return None
    return {"nom": nom, "lat": "" if lat is None else str(lat), "lon": "" if lon is None else str(lon)}


def _couper(complet: str) -> tuple[str, str]:
    """0.1.2 (choix du propriétaire) : « Léon ORME » → (Léon, ORME) quand la fin est en MAJUSCULES ;
    sinon (« Léon Orme ») rien n'est coupé et la personne reste « à vérifier »."""
    mots = complet.split()
    fin = len(mots)
    while fin > 1 and mots[fin - 1].isupper() and len(mots[fin - 1].strip("-'")) > 1:
        fin -= 1
    if 0 < fin < len(mots):
        return " ".join(mots[:fin]), " ".join(mots[fin:])
    return complet, ""


def _noms(p: dict) -> tuple[str, str]:
    profil = p.get("profile") or {}
    prenom, nom = (profil.get("givenName") or "").strip(), (profil.get("surname") or "").strip()
    if not prenom and not nom:
        prenom = (p.get("name") or "").strip()
    if prenom and not nom:
        return _couper(prenom)
    return prenom, nom


def lire(instantane: dict) -> Arbre:
    arbre = Arbre()
    for p in instantane.get("personnes", []):
        tid = p.get("id")
        if not tid:
            arbre.ecarts.append("Personne sans identifiant dans Treemich : ignorée.")
            continue
        arbre.champs_inconnus["personne"] |= set(p) - CLES_PERSONNE
        profil = p.get("profile") or {}
        arbre.champs_inconnus["profil"] |= set(profil) - CLES_PROFIL
        brut = (profil.get("gender") or "").upper()
        prenom, nom = _noms(p)
        immich = next((str(i.get("providerPersonId")) for i in p.get("externalIdentities") or []
                       if i.get("provider") == "IMMICH" and i.get("providerPersonId")), "")
        surnoms = profil.get("nicknames") or []
        pers = Personne(tid=tid, prenom=prenom, nom=nom, genre=GENRES.get(brut, AUTRE), genre_brut=brut, immich=immich,
                        surnoms=", ".join(surnoms) if isinstance(surnoms, list) else str(surnoms))
        for e in instantane.get("evenements", {}).get(tid, []):
            arbre.champs_inconnus["evenement"] |= set(e) - CLES_EVENEMENT
            for cle, vide in VIDES_EVENEMENT.items():
                if cle in e and e[cle] not in (vide, None) and e[cle] != []:
                    arbre.ecarts.append(f"{tid} : événement {e.get('eventType')} — « {cle} » = {e[cle]!r} pas encore "
                                        "traduit (date écrite comme exacte).")
            t = e.get("eventType")
            if t == "BIRTH":
                if pers.naissance is not None or pers.lieu_naissance is not None:
                    arbre.ecarts.append(f"{tid} : plusieurs naissances dans Treemich, la première est gardée.")
                    continue
                pers.naissance, pers.lieu_naissance = _date_evenement(e), _lieu(e)
            elif t == "DEATH":
                if pers.deces is not None:
                    arbre.ecarts.append(f"{tid} : plusieurs décès dans Treemich, le premier est gardé.")
                    continue
                pers.deces, pers.lieu_deces = (_date_evenement(e) or "inconnue"), _lieu(e)
            else:
                arbre.ecarts.append(f"{tid} : événement « {t} » non repris (pas encore traduit).")
        if p.get("birthDate") and pers.naissance is None:
            pers.naissance = date_iso(str(p["birthDate"]))
            arbre.ecarts.append(f"{tid} : naissance lue dans « birthDate » (pas d'événement de naissance).")
        arbre.personnes[tid] = pers

    laisses: set[frozenset] = set()
    for r in instantane.get("relations", []):
        arbre.champs_inconnus["relation"] |= set(r) - CLES_RELATION
        de, vers, t = r.get("fromPersonId"), r.get("toPersonId"), r.get("type")
        if t in TYPES_LAISSES:
            laisses.add(frozenset((de, vers)))
            continue
        if t not in TYPES_LIEN:
            arbre.ecarts.append(f"Lien de type « {t} » entre {de} et {vers} non repris.")
            continue
        if de not in arbre.personnes or vers not in arbre.personnes:
            arbre.ecarts.append(f"Lien {t} entre {de} et {vers} : une des deux personnes n'existe pas, lien ignoré.")
            continue
        if de == vers:
            arbre.ecarts.append(f"Lien {t} de {de} vers lui-même ignoré.")
            continue
        if t == "SPOUSE_OF":
            paire = frozenset((de, vers))
            dates = arbre.couples.setdefault(paire, {"mariage": "", "divorce": ""})
            for cle, champ in (("mariage", "marriageAnniversaryDate"), ("divorce", "divorceDate")):
                valeur = (r.get(champ) or "")[:10]
                if valeur and dates[cle] and dates[cle] != valeur:
                    arbre.ecarts.append(f"Couple {de} / {vers} : deux dates de {cle} ({dates[cle]}, {valeur}), "
                                        "la première est gardée.")
                elif valeur:
                    dates[cle] = valeur
        elif t == "SIBLING_OF":
            arbre.fratries.add(frozenset((de, vers)))
        else:
            # PARENT_OF : « de » est parent de « vers » ; CHILD_OF : « de » est enfant de « vers »
            parent, enfant = (de, vers) if t == "PARENT_OF" else (vers, de)
            arbre.parents.setdefault(enfant, set()).add(parent)
    if laisses:
        arbre.ecarts.append(f"{len(laisses)} lien(s) d'amitié laissé(s) dans Treemich (choix du propriétaire du 12/12/2026).")
    return arbre


# ================================================================ construction des objets Gramps

def _poignee(prefixe: str, *morceaux: str) -> str:
    cle = "|".join(morceaux)
    if prefixe == "p" and len(morceaux) == 1:
        return "tm" + morceaux[0]
    return "tm" + prefixe + hashlib.sha1(cle.encode()).hexdigest()[:24]


def _date_gramps(d: Date | None) -> dict:
    if not d:
        return {"_class": "Date", "dateval": [0, 0, 0, False], "quality": 0, "modifier": 0}
    a, m, j = d
    return {"_class": "Date", "dateval": [j, m, a, False], "quality": 0, "modifier": 0}


def _type(classe: str, texte: str) -> str:
    """Un type Gramps s'envoie en TEXTE (« Birth », « treemich ») : Gramps Web le traduit lui-même
    (fix_object_dict → _set_type_from_string ; type connu → son numéro, sinon type libre « Custom » avec ce texte).
    0.2.1 : la forme {"_class", "string"} sans « value » faisait perdre le texte (GrampsType.set_object_state lit
    « value » ; sans lui, type par défaut) — vu sur la vraie installation le 13/12/2026 : attribut « treemich »
    illisible, arbre écrit mais introuvable à la relecture. `classe` reste pour la lecture du code."""
    del classe
    return texte


def _attribut(nom: str, valeur: str) -> dict:
    return {"_class": "Attribute", "type": _type("AttributeType", nom), "value": valeur}


@dataclass
class Plan:
    objets: list[dict]                 # lieux, événements, personnes, familles (dans cet ordre)
    familles: list[dict]
    a_verifier: list[str]
    arbre: Arbre

    def compte(self) -> dict:
        n: dict[str, int] = {}
        for o in self.objets:
            n[o["_class"]] = n.get(o["_class"], 0) + 1
        return n


def _place(lieu: dict, lieux: dict[str, dict]) -> str:
    cle = f"{lieu['nom']}|{lieu['lat']}|{lieu['lon']}"
    if cle not in lieux:
        lieux[cle] = {"_class": "Place", "handle": _poignee("l", cle), "title": lieu["nom"],
                      "name": {"_class": "PlaceName", "value": lieu["nom"]},
                      "lat": lieu["lat"], "long": lieu["lon"]}
    return lieux[cle]["handle"]


def _evenement(poignee: str, type_: str, date, lieu: dict | None, lieux: dict) -> dict:
    ev = {"_class": "Event", "handle": poignee, "type": _type("EventType", type_),
          "date": _date_gramps(date if isinstance(date, tuple) else None)}
    if lieu:
        ev["place"] = _place(lieu, lieux)
    return ev


def _ref(poignee: str) -> dict:
    return {"_class": "EventRef", "ref": poignee, "role": _type("EventRoleType", "Primary")}


def _pere_mere(parents: list[str], arbre: Arbre) -> tuple[str | None, str | None]:
    """Place les parents dans les cases père / mère d'après leur genre ; à défaut, dans l'ordre des identifiants."""
    tries = sorted(parents)
    if len(tries) == 1:
        p = tries[0]
        return (None, p) if arbre.personnes[p].genre == FEMME else (p, None)
    a, b = tries
    ga, gb = arbre.personnes[a].genre, arbre.personnes[b].genre
    if ga == FEMME and gb != FEMME:
        return b, a
    if gb == HOMME and ga != HOMME:
        return b, a
    return a, b


def traduire(instantane: dict) -> Plan:
    arbre = lire(instantane)
    a_verifier: list[str] = []
    lieux: dict[str, dict] = {}
    evenements: list[dict] = []
    personnes: dict[str, dict] = {}

    for tid, p in sorted(arbre.personnes.items()):
        refs: list[dict] = []
        objet = {"_class": "Person", "handle": _poignee("p", tid), "gender": p.genre,
                 "primary_name": {"_class": "Name", "first_name": p.prenom, "nick": p.surnoms,
                                  "surname_list": [{"_class": "Surname", "surname": p.nom, "primary": True}]},
                 "attribute_list": [_attribut(ATTRIBUT_TREEMICH, tid)],
                 "birth_ref_index": -1, "death_ref_index": -1}
        if p.immich:
            objet["attribute_list"].append(_attribut(ATTRIBUT_IMMICH, p.immich))
        if p.genre == AUTRE:
            objet["attribute_list"].append(_attribut(ATTRIBUT_GENRE_BRUT, p.genre_brut))
        if p.naissance or p.lieu_naissance:
            ev = _evenement(_poignee("n", tid), "Birth", p.naissance, p.lieu_naissance, lieux)
            evenements.append(ev)
            objet["birth_ref_index"] = len(refs)
            refs.append(_ref(ev["handle"]))
        if p.deces is not None:
            ev = _evenement(_poignee("d", tid), "Death", p.deces, p.lieu_deces, lieux)
            evenements.append(ev)
            objet["death_ref_index"] = len(refs)
            refs.append(_ref(ev["handle"]))
        objet["event_ref_list"] = refs
        if not p.nom:
            a_verifier.append(f"{tid} ({p.prenom or 'sans nom'}) : pas de nom de famille séparé du prénom.")
        personnes[tid] = objet

    # --- familles avec parents : une par ensemble de parents
    groupes: dict[frozenset, list[str]] = {}
    for enfant, parents in sorted(arbre.parents.items()):
        if len(parents) > 2:
            noms = ", ".join(sorted(parents))
            a_verifier.append(f"{enfant} : {len(parents)} parents dans Treemich ({noms}) ; une famille par paire "
                              "de parents en couple, les autres seuls.")
            restants = set(parents)
            for paire in [c for c in arbre.couples if c <= parents]:
                if paire <= restants:
                    groupes.setdefault(paire, []).append(enfant)
                    restants -= paire
            for p in sorted(restants):
                groupes.setdefault(frozenset((p,)), []).append(enfant)
            continue
        groupes.setdefault(frozenset(parents), []).append(enfant)
    for paire in arbre.couples:
        groupes.setdefault(paire, [])

    familles: list[dict] = []
    for ensemble, enfants in sorted(groupes.items(), key=lambda g: sorted(g[0])):
        membres = sorted(ensemble)
        pere, mere = _pere_mere(membres, arbre)
        couple = arbre.couples.get(ensemble) if len(ensemble) == 2 else None
        poignee = _poignee("f", "parents", *membres)
        fam = {"_class": "Family", "handle": poignee, "father_handle": pere, "mother_handle": mere,
               "type": _type("FamilyRelType", "Married" if couple is not None else "Unknown"),
               "child_ref_list": [{"_class": "ChildRef", "ref": _poignee("p", e)} for e in sorted(enfants)],
               "event_ref_list": []}
        if couple:
            for cle, type_ in (("mariage", "Marriage"), ("divorce", "Divorce")):
                if couple[cle]:
                    ev = _evenement(_poignee("e", cle, *membres), type_, date_iso(couple[cle]), None, lieux)
                    evenements.append(ev)
                    fam["event_ref_list"].append({"_class": "EventRef", "ref": ev["handle"],
                                                  "role": _type("EventRoleType", "Family")})
        fam["father_handle"] = _poignee("p", pere) if pere else None
        fam["mother_handle"] = _poignee("p", mere) if mere else None
        familles.append(fam)

    # --- fratries que les familles ne disent pas déjà
    enfants_de = {}
    for ensemble, enfants in groupes.items():
        for e in enfants:
            enfants_de.setdefault(e, set()).add(ensemble)
    reste = [f for f in arbre.fratries if not (enfants_de.get(min(f), set()) & enfants_de.get(max(f), set()))]
    racine: dict[str, str] = {}

    def chef(x: str) -> str:
        while racine.get(x, x) != x:
            x = racine[x]
        return x
    for paire in reste:
        a, b = sorted(paire)
        racine.setdefault(a, a)
        racine.setdefault(b, b)
        racine[chef(b)] = chef(a)
    composantes: dict[str, list[str]] = {}
    for x in racine:
        composantes.setdefault(chef(x), []).append(x)
    for membres in sorted(sorted(c) for c in composantes.values()):
        avec_parents = [m for m in membres if m in enfants_de]
        if avec_parents:
            nom = lambda t: f"{arbre.personnes[t].prenom} {arbre.personnes[t].nom}".strip() + f" ({t})"
            a_verifier.append("Frères et sœurs sans parents communs dans Treemich : " + ", ".join(map(nom, membres)) +
                              ". Famille « fratrie » sans parents ajoutée ; "
                              + ("figurent" if len(avec_parents) > 1 else "figure") + " aussi dans une famille avec "
                              "parents : " + ", ".join(arbre.personnes[t].prenom for t in avec_parents) + ".")
        familles.append({"_class": "Family", "handle": _poignee("f", "fratrie", *membres),
                         "father_handle": None, "mother_handle": None,
                         "type": _type("FamilyRelType", "Unknown"),
                         "child_ref_list": [{"_class": "ChildRef", "ref": _poignee("p", m)} for m in membres],
                         "event_ref_list": []})

    objets = list(lieux.values()) + evenements + [personnes[t] for t in sorted(personnes)] + familles
    return Plan(objets=objets, familles=familles, a_verifier=a_verifier, arbre=arbre)
