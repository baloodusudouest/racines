"""Sauvegarde de Gramps Web (0.2.0, décision du Conseil du 12/12/2026, point 12).

- Chaque nuit à 02:30 (heure de Paris) et à la demande : export complet au format **Gramps XML** (`.gramps`, XML
  compressé) par `GET /api/exporters/gramps/file` (vivants et données privées compris), gardé dans
  <données>/sauvegardes/ pendant 30 jours (7 au moins). La copie hors NAS suit la sauvegarde du dossier Docker,
  comme les autres applis (choix du propriétaire).
- Chaque copie est **relue** (le XML est décodé ici, sans Gramps) et comparée à l'arbre en ligne avec les mêmes faits
  que la bascule : personnes, genres, liens Immich, naissances, décès, couples, liens parent → enfant, fratries.
  Le résultat est gardé dans sauvegardes/derniere.json ; 0.11.0 : l'écran « Bascule » est retiré, la ligne d'état « Sauvegarde de
  Gramps » de Réglages (GET /api/etat) le montre, et chaque sauvegarde de nuit laisse une ligne au Journal.
- Restauration jouée (commande `restaurer`) : import du fichier dans un Gramps vide par `POST
  /api/importers/gramps/file`, puis la même comparaison. Elle demande le compte propriétaire de Gramps (rôle Owner),
  tapé dans la console et jamais gardé.

Formes relevées dans Gramps 6.0 (plugins/export/exportxml.py) : poignées écrites « _<poignée> », genre M / F / X / U,
`<attribute type= value=>`, `<eventref hlink= role=>`, `<dateval val="AAAA-MM-JJ"/>` (« ???? » pour une année
inconnue, mois ou jour absents), `<rel type=>` pour la famille ; la naissance et le décès ne sont pas écrits à part
(on les retrouve par le premier événement « Birth » / « Death » de rôle « Primary »).
"""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import maison
from .bascule.gramps import ErreurGramps, Gramps
from .bascule.rapport import comparer, faits_gramps

journal = logging.getLogger("racines")

TACHE = "sauvegarde-gramps"
HEURE = "02:30"          # après les copies de nuit des autres applis (01:00 → 02:20)
GARDE_JOURS = 30
GARDE_MINIMUM = 7
GENRES_XML = {"F": 0, "M": 1, "U": 2, "X": 3}


def dossier(data: Path) -> Path:
    d = Path(data) / "sauvegardes"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------ lecture d'un fichier .gramps

def _nom(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _enfants(el, nom: str):
    return [x for x in el if _nom(x) == nom]


def _premier(el, nom: str):
    return next((x for x in el if _nom(x) == nom), None)


def _poignee(valeur: str | None) -> str:
    return (valeur or "").lstrip("_")


def _date(ev_el) -> dict:
    """Date d'un événement du fichier : <dateval val=…> ; 0.3.0 : aussi <daterange> / <datespan> (« entre … et … »,
    « de … à … », que Racines écrit depuis la tranche 2), lus par leur début comme le fait la comparaison."""
    d = _premier(ev_el, "dateval")
    cle = "val"
    if d is None:
        d = _premier(ev_el, "daterange")          # un élément sans enfant est « faux » : pas de « or » ici
        if d is None:
            d = _premier(ev_el, "datespan")
        cle = "start"
    if d is None:
        return {"dateval": [0, 0, 0, False]}
    morceaux = (d.get(cle) or "").split("-")
    nombres = []
    for m in morceaux[:3]:
        try:
            nombres.append(int(m))
        except ValueError:
            nombres.append(0)
    a, m, j = (nombres + [0, 0, 0])[:3]
    return {"dateval": [j, m, a, False], "type": d.get("type", "")}


def lire_xml(chemin: Path) -> tuple[list[dict], list[dict], list[dict]]:
    """Personnes, familles, événements d'un fichier .gramps, sous la forme que lit rapport.faits_gramps."""
    brut = Path(chemin).read_bytes()
    if brut[:2] == b"\x1f\x8b":
        brut = gzip.decompress(brut)
    racine = ET.fromstring(brut)
    sections = {_nom(s): s for s in racine}
    evenements = []
    for e in _enfants(sections.get("events", ET.Element("x")), "event"):
        type_ = _premier(e, "type")
        evenements.append({"handle": _poignee(e.get("handle")), "type": type_.text if type_ is not None else "",
                           "date": _date(e)})
    type_de = {e["handle"]: e["type"] for e in evenements}
    personnes = []
    for p in _enfants(sections.get("people", ET.Element("x")), "person"):
        genre = _premier(p, "gender")
        nom = _premier(p, "name")
        premier = _premier(nom, "first") if nom is not None else None
        refs, naissance, deces = [], -1, -1
        for i, r in enumerate(_enfants(p, "eventref")):
            ref = _poignee(r.get("hlink"))
            refs.append({"ref": ref})
            if r.get("role", "Primary") == "Primary":
                if type_de.get(ref) == "Birth" and naissance < 0:
                    naissance = i
                elif type_de.get(ref) == "Death" and deces < 0:
                    deces = i
        personnes.append({
            "handle": _poignee(p.get("handle")), "gramps_id": p.get("id", ""),
            "gender": GENRES_XML.get(genre.text if genre is not None else "U", 2),
            "primary_name": {"first_name": premier.text if premier is not None and premier.text else ""},
            "attribute_list": [{"type": a.get("type", ""), "value": a.get("value", "")} for a in _enfants(p, "attribute")],
            "event_ref_list": refs, "birth_ref_index": naissance, "death_ref_index": deces})
    familles = []
    for f in _enfants(sections.get("families", ET.Element("x")), "family"):
        rel, pere, mere = _premier(f, "rel"), _premier(f, "father"), _premier(f, "mother")
        familles.append({
            "handle": _poignee(f.get("handle")),
            "type": rel.get("type", "Unknown") if rel is not None else "Unknown",
            "father_handle": _poignee(pere.get("hlink")) if pere is not None else None,
            "mother_handle": _poignee(mere.get("hlink")) if mere is not None else None,
            "child_ref_list": [{"ref": _poignee(c.get("hlink"))} for c in _enfants(f, "childref")],
            "event_ref_list": [{"ref": _poignee(r.get("hlink"))} for r in _enfants(f, "eventref")]})
    return personnes, familles, evenements


# ------------------------------------------------------------ comparaison sauvegarde ↔ Gramps en ligne

def _mots(ecart: str) -> str:
    return (ecart.replace("absente de Gramps", "absente de la sauvegarde")
            .replace("absent de Gramps", "absent de la sauvegarde")
            .replace("absents de Gramps", "absents de la sauvegarde")
            .replace("en plus dans Gramps", "en plus dans la sauvegarde")
            .replace("de Treemich", "de Gramps").replace("Treemich ", "en ligne ").replace("Gramps (", "sauvegarde ("))


def comparer_fichier(chemin: Path, g: Gramps) -> dict:
    """0.3.0 : comparaison par POIGNÉE de Gramps (le fichier les garde) : les personnes ajoutées par Racines depuis la
    bascule, sans attribut « treemich », sont comparées comme les autres, liens compris."""
    en_ligne, _ = faits_gramps(g.liste("people"), g.liste("families"), g.liste("events"), par_poignee=True)
    p, f, e = lire_xml(chemin)
    fichier, _ = faits_gramps(p, f, e, par_poignee=True)
    c = comparer(en_ligne, fichier)
    c["ecarts"] = [_mots(x) for x in c["ecarts"]]
    return c


# ------------------------------------------------------------ fabriquer, garder, purger

def purger(d: Path, maintenant: datetime | None = None) -> list[str]:
    fichiers = sorted(d.glob("gramps-*.gramps"))
    limite = (maintenant or datetime.now()).timestamp() - GARDE_JOURS * 86400
    retires = []
    for f in fichiers[:-GARDE_MINIMUM] if len(fichiers) > GARDE_MINIMUM else []:
        if f.stat().st_mtime < limite:
            f.unlink()
            retires.append(f.name)
    return retires


def sauvegarder(g: Gramps, data: Path, maintenant: datetime | None = None) -> dict:
    d = dossier(data)
    r = g._appel("GET", "/exporters/gramps/file")
    if r.status_code >= 400 or not r.content:
        raise ErreurGramps(f"Gramps Web n'a pas rendu la sauvegarde ({r.status_code}).")
    nom = "gramps-" + (maintenant or datetime.now()).strftime("%Y%m%d-%H%M%S") + ".gramps"
    temporaire = d / (nom + ".tmp")
    temporaire.write_bytes(r.content)
    temporaire.replace(d / nom)
    comparaison = comparer_fichier(d / nom, g)
    resume = {"le": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fichier": nom,
              "taille": (d / nom).stat().st_size, "comparaison": comparaison, "retires": purger(d, maintenant),
              "gardes": len(list(d.glob("gramps-*.gramps")))}
    _ecrire(d / "derniere.json", resume)
    if not comparaison["equivalent"]:
        raise ErreurGramps(f"La sauvegarde {nom} ne redonne pas l'arbre en ligne : "
                           f"{len(comparaison['ecarts'])} écart(s) (voir l'état de Réglages).")
    return resume


def _ecrire(chemin: Path, donnees: dict) -> None:
    t = chemin.with_suffix(chemin.suffix + ".tmp")
    t.write_text(json.dumps(donnees, ensure_ascii=False, indent=1))
    t.replace(chemin)


def derniere(data: Path) -> dict | None:
    try:
        return json.loads((Path(data) / "sauvegardes" / "derniere.json").read_text())
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------ restauration (compte propriétaire)

def attendre_tache(g: Gramps, reponse, fini=None, delai_s: float = 900, pause: float = 2.0) -> dict:
    """Une tâche de Gramps Web (202 + {"task": {"id"}}) : attend SUCCESS ou FAILURE.

    0.2.2 (vu sur la vraie installation le 13/12/2026) : `GET /api/tasks/<id>` a rendu une réponse qui n'était pas du
    JSON. Une réponse illisible n'arrête plus rien : on réessaie, et si l'état de la tâche reste illisible, on juge
    sur le résultat lui-même avec `fini()` (Gramps vide, arbre importé…)."""
    if reponse.status_code in (200, 201):
        return reponse.json() if reponse.content else {}
    if reponse.status_code != 202:
        raise ErreurGramps(f"Gramps Web a refusé ({reponse.status_code}) : {reponse.text[:200]}")
    tache = (reponse.json().get("task") or {}).get("id")
    fin = time.monotonic() + delai_s
    illisibles, dernier = 0, ""
    while time.monotonic() < fin:
        r = g._appel("GET", f"/tasks/{tache}")
        try:
            etat = r.json()
        except ValueError:
            etat, illisibles = None, illisibles + 1
            dernier = f"{r.status_code} {r.text[:120]!r}"
        if etat is not None:
            if etat.get("state") == "SUCCESS":
                return etat
            if etat.get("state") == "FAILURE":
                raise ErreurGramps(f"La tâche de Gramps Web a échoué : {etat.get('result') or etat.get('info')}")
        elif fini is not None and fini():
            return {"state": "SUCCESS", "constate": True}
        elif fini is None and illisibles >= 5:
            raise ErreurGramps(f"État de la tâche illisible ({dernier}).")
        time.sleep(pause)
    raise ErreurGramps("La tâche de Gramps Web n'a pas fini à temps (15 minutes)"
                       + (f" ; dernière réponse illisible : {dernier}." if dernier else "."))


def vider(proprietaire: Gramps, data: Path, pause: float = 2.0) -> None:
    """Vide l'arbre de Gramps (répétition de restauration). Refuse si une personne a été ajoutée après la bascule
    (pas d'attribut « treemich ») ou si aucune sauvegarde relue équivalente n'a moins d'une heure."""
    personnes = proprietaire.liste("people")
    ajoutees = [p for p in personnes if not any(
        (a.get("type") if not isinstance(a.get("type"), dict) else a["type"].get("string")) == "treemich"
        for a in p.get("attribute_list") or [])]
    if ajoutees:
        raise ErreurGramps(f"{len(ajoutees)} personne(s) ajoutée(s) dans Gramps après la bascule : on ne vide pas "
                           "un arbre qui contient du travail neuf.")
    d = derniere(data)
    if not d or not d["comparaison"]["equivalent"]:
        raise ErreurGramps("Pas de sauvegarde relue équivalente : lance d'abord « sauvegarder ».")
    age = datetime.now(timezone.utc) - datetime.fromisoformat(d["le"])
    if age > timedelta(hours=1):
        raise ErreurGramps("La dernière sauvegarde a plus d'une heure : lance d'abord « sauvegarder ».")
    attendre_tache(proprietaire, proprietaire._appel("POST", "/objects/delete/"), fini=proprietaire.est_vide,
                   pause=pause)
    if not proprietaire.est_vide():
        raise ErreurGramps("Gramps n'est pas vide après l'effacement : regarde dans Gramps Web avant de continuer.")


def annuler_ecriture(proprietaire: Gramps, pause: float = 2.0) -> dict:
    """0.2.1 : retire une écriture de bascule ratée. Seulement si TOUT ce que contient Gramps vient de la bascule
    (poignées « tm… » fixées par Racines) : rien d'autre n'est jamais effacé. Compte propriétaire (Owner)."""
    sortes = ("people", "families", "events", "places")
    contenu = {s: proprietaire.liste(s) for s in sortes}
    etrangers = {s: [o for o in l if not str(o.get("handle", "")).startswith("tm")] for s, l in contenu.items()}
    if any(etrangers.values()):
        detail = ", ".join(f"{len(l)} {s}" for s, l in etrangers.items() if l)
        raise ErreurGramps(f"Gramps contient des objets qui ne viennent pas de la bascule ({detail}) : rien n'est "
                           "effacé.")
    if not any(contenu.values()):
        return {s: 0 for s in sortes}
    attendre_tache(proprietaire, proprietaire._appel("POST", "/objects/delete/"), fini=proprietaire.est_vide,
                   pause=pause)
    if not proprietaire.est_vide():
        raise ErreurGramps("Gramps n'est pas vide après l'effacement : regarde dans Gramps Web avant de continuer.")
    return {s: len(l) for s, l in contenu.items()}


def restaurer(proprietaire: Gramps, chemin: Path, pause: float = 2.0) -> dict:
    """Importe un fichier .gramps dans un Gramps VIDE, puis compare l'arbre obtenu au fichier."""
    if not proprietaire.est_vide():
        raise ErreurGramps("Gramps contient déjà des personnes : la restauration ne se fait que dans un arbre vide "
                           "(commande « vider »). Rien n'a été écrit.")
    attendues = len(lire_xml(Path(chemin))[0])
    r = proprietaire._appel("POST", "/importers/gramps/file", content=Path(chemin).read_bytes(),
                            headers={"Content-Type": "application/octet-stream"})
    attendre_tache(proprietaire, r, fini=lambda: len(proprietaire.liste("people")) >= attendues, pause=pause)
    return comparer_fichier(Path(chemin), proprietaire)


# ------------------------------------------------------------ boucle de nuit

async def boucle(fabrique, data: Path, *, dormir=asyncio.sleep, tours: int | None = None, noter=None) -> None:
    """Chaque nuit à HEURE (Paris) : sauvegarder, sous la tâche régulière « sauvegarde-gramps » (24 h).
    `fabrique()` rend le client Gramps (None : Gramps non configuré, rien à faire). 0.11.0 : `noter(phrase, detail)` écrit une ligne
    « automatique » au Journal (réussite ou échec) ; une panne du Journal n'arrête jamais la boucle."""
    maison.TACHES.declarer(TACHE, 86400)
    fait = 0
    while tours is None or fait < tours:
        cible = maison.prochaine_copie(HEURE)
        while (reste := (cible - datetime.now(timezone.utc)).total_seconds()) > 0:
            await dormir(min(reste, 3600))
        g = fabrique()
        if g is not None:
            try:
                async with maison.TACHES.tour_async(TACHE):
                    resume = await asyncio.to_thread(sauvegarder, g, data)
                _noter(noter, f"Sauvegarde de Gramps faite et relue : {resume['gardes']} copie(s) gardée(s).",
                       f"{resume['fichier']}, {round(resume['taille'] / 1024)} Ko")
            except Exception as exc:     # noqa: BLE001 — la boucle de nuit ne meurt pas d'une sauvegarde ratée
                journal.warning("sauvegarde de Gramps ratée (%s)", maison.message_erreur(exc))
                _noter(noter, "Sauvegarde de Gramps ratée : l'arbre n'a pas été copié (ou la copie ne redonne pas l'arbre).",
                       maison.message_erreur(exc))
        fait += 1


def _noter(noter, phrase: str, detail: str) -> None:
    if noter is None:
        return
    try:
        noter(phrase, detail)
    except Exception as exc:         # noqa: BLE001 — une panne du Journal n'arrête jamais la sauvegarde
        journal.warning("sauvegarde faite, mais non notée au Journal (%s)", maison.message_erreur(exc))
