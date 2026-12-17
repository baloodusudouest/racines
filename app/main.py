"""socle : squelette commun des applis (FastAPI + interface Svelte compilée).

Routes : /health (publique), /api/session, /api/connexion, /api/deconnexion,
/api/bascule (essai et rapport de la bascule Treemich → Gramps),
/api/personnes (0.9.0 : /api/personnes/{h}/fiche, tout d'un coup), /api/familles, /api/dates, /api/lieux, /api/journal (tranche 2 : fiche, liens, ajout, Annuler), /api/reglages et /api/restaurer (0.6.0),
/externe/sauvegarde (jeton commun, pour l'Anneau), /api/maison/services et
/api/maison/services/{id}/verifier (0.10.0, contrat 3 : session ou ANNEAU_CLE, voir maison.monter_services),
puis l'interface.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import __version__, maison, sauvegarde
from .arbre import dates as dates_arbre
from .arbre.gestes import Atelier, Choix, Refus
from .arbre.gestes import LectureSeule as GesteEnLecture
from .arbre.journal import Journal
from .arbre.modele import Arbre, sans_accents
from .bascule.gramps import ErreurGramps
from .auth import COMMUN, DUREE, Sessions, en_https
from .config import APPLI, Config, charger

ETAT: dict = {}
PUBLIQUES = ("/api/connexion", "/api/session")
journal = logging.getLogger("racines")

# ---------------------------------------------------------------- réglages d'usage (0.6.0, contrat 2)
# Ce que l'utilisateur règle dans l'appli : jamais dans la stack. Le type de la valeur par défaut fixe le type.
REGLAGES_DEFAUTS = {
    "message_accueil": "",       # texte affiché en tête de l'écran Bascule
    "personne_depart": "",       # 0.6.0 : poignée Gramps de la personne au centre de l'arbre à l'ouverture
    # 0.8.0 : groupes de carnet montrés dans « Contacts carnet hors de l'arbre » (choix de Julien : aucun au départ,
    # « Sans groupe » coché ; un groupe coché suffit ; les proches toujours)
    "groupes_carnet": ["(sans groupe)"],
}
# Anciennes variables de la stack, lues UNE fois (premier démarrage) pour reprendre la valeur, puis plus jamais.
REGLAGES_VARIABLES = {"message_accueil": "RACINES_MESSAGE_ACCUEIL"}
# Clés à ne jamais sortir de l'appli, en plus de ce que maison.est_secret() écarte déjà (un nom de secret).
# Liste explicite même vide : une appli y met un réglage qui contient un chemin personnel, un nom de proche…
EXCLUS_SAUVEGARDE: tuple[str, ...] = ()
JOUR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _fichier_generation(cfg: Config) -> Path:
    return cfg.data / "session_generation"


def _lire_generation(cfg: Config) -> int:
    try:
        return int(_fichier_generation(cfg).read_text().strip())
    except (OSError, ValueError):
        return 0


def _inscriptible(dossier: Path) -> bool:
    essai = dossier / ".essai-ecriture"
    try:
        essai.write_text("ok")
        essai.unlink()
        return True
    except OSError:
        return False


@asynccontextmanager
async def cycle(app: FastAPI):
    cfg = ETAT.get("cfg") or charger()
    cfg.data.mkdir(parents=True, exist_ok=True)
    ETAT.update(cfg=cfg, sessions=Sessions(APPLI, cfg.password, _lire_generation(cfg)),
                demarrage=datetime.now().astimezone(), debut=time.monotonic(),
                total=0, minutes=Counter())
    reglages = maison.Reglages(cfg.data / "reglages.json", REGLAGES_DEFAUTS, REGLAGES_VARIABLES)
    for k in reglages.repris:      # le nom seulement : la valeur peut être personnelle
        journal.warning("réglage « %s » repris de la variable %s (dernière lecture de cette variable)",
                        k, REGLAGES_VARIABLES[k])
    ETAT["reglages"] = reglages
    ETAT.setdefault("lire_anneau", None)     # les tests y mettent un faux Anneau (argument lire= de maison)
    # 0.2.0 : sauvegarde de Gramps chaque nuit (02:30), si le compte de Racines est configuré
    nuit = asyncio.create_task(sauvegarde.boucle(_gramps_ou_rien, cfg.data))
    yield
    nuit.cancel()


app = FastAPI(title=APPLI, version=__version__, lifespan=cycle, docs_url=None, redoc_url=None)


# ================================================================ sécurité

@app.middleware("http")
async def garde(request: Request, appel):
    # /externe/… n'est pas gardé ici : chaque route y vérifie le jeton commun elle-même.
    chemin = request.url.path
    if chemin.startswith("/api/"):
        if chemin not in PUBLIQUES and not ETAT["sessions"].connecte(request.cookies):
            return JSONResponse({"detail": "Connexion nécessaire."}, status_code=401)
        # Compteur réel affiché dans la synthèse
        ETAT["total"] += 1
        ETAT["minutes"][datetime.now().strftime("%H:%M")] += 1
    reponse = await appel(request)
    if chemin.startswith(("/api/", "/externe/")) and not chemin.startswith("/api/immich/vignette/"):
        reponse.headers["Cache-Control"] = "no-store"         # 0.5.3 : la vignette Immich garde son cache privé
    return reponse


class LectureSeule(Exception):
    """Écriture refusée : l'appli tourne en lecture seule (MAISON_LECTURE_SEULE, ou RACINES_LECTURE_SEULE pour elle seule)."""


def exiger_ecriture(quoi: str = "") -> None:
    """À appeler en tête de toute route, et de toute fonction, qui écrit chez un service extérieur
    (iCloud, Immich, fichiers d'une photothèque…). Le refus arrive avant toute trace dans un journal."""
    if ETAT["cfg"].lecture_seule:
        raise LectureSeule(f"Mode lecture seule : rien n'est écrit{' dans ' + quoi if quoi else ''}.")


# ================================================================ fiches « Connexion » (0.10.0, contrat 3)
# Une fiche par service extérieur : ce que l'appli y lit, ce qu'elle y écrit, la variable qui le relie, et un essai
# LÉGER (rien d'écrit, rien de payant, rien de réveillé). Le dossier de données n'est pas un service : il est dans
# Réglages. Le socle n'a qu'un service : l'Anneau (annuaire et sauvegardes, pour « Restaurer »).
SERVICES = maison.Services(APPLI)
SERVICES.ajouter(
    "anneau", "L'Anneau", genre="maison", cible="anneau",
    lit="L'annuaire des adresses des applis et les sauvegardes de nuit des réglages, pour « Restaurer ».",
    ecrit="Rien.",
    regle=lambda: bool(maison.jeton_a_envoyer()), reglage="MAISON_JETON",
    essai=lambda: maison.essai_http(maison.adresse_anneau()),
)
def _essai_bascule(quoi: str):
    from .bascule import __main__ as bascule
    from .bascule import essais
    return essais.essai_treemich(bascule.treemich()) if quoi == "treemich" else essais.essai_gramps(bascule.gramps())


SERVICES.ajouter(
    "treemich", "Treemich", genre="exterieur", cible=None,
    lit="Tout l'arbre (personnes, liens, dates), pendant la bascule seulement.",
    ecrit="Rien, jamais.",
    regle=lambda: bool(os.environ.get("RACINES_TREEMICH_EMAIL") and os.environ.get("RACINES_TREEMICH_PASSWORD")),
    reglage="RACINES_TREEMICH_EMAIL, RACINES_TREEMICH_PASSWORD",
    essai=lambda: _essai_bascule("treemich"),   # 0.1.1 : avec le compte (un GET sans compte répondait 401)
)
SERVICES.ajouter(
    "gramps", "Gramps Web", genre="exterieur", cible=None,
    lit="Tout l'arbre (personnes, familles, événements, lieux), à chaque écran ; la sauvegarde de nuit.",
    ecrit="Chaque geste de Racines (ajouter, modifier, relier, retirer, supprimer, Annuler), au journal dans "
          "Réglages ; l'arbre entier une seule fois à la bascule.",
    regle=lambda: bool(os.environ.get("RACINES_GRAMPS_PASSWORD")),
    reglage="RACINES_GRAMPS_URL, RACINES_GRAMPS_UTILISATEUR, RACINES_GRAMPS_PASSWORD",
    essai=lambda: _essai_bascule("gramps"),
)
def _essai_carnet():
    return _carnet().essai()


SERVICES.ajouter(
    "carnet", "carnet", genre="maison", cible="carnet",
    lit="Les contacts (nom, dates, lien vers l'arbre et Immich), pour « À traiter ».",
    ecrit="La liaison d'un contact à une fiche de l'arbre ; une date tranchée (iCloud, par carnet).",
    regle=lambda: bool(os.environ.get("RACINES_CARNET_JETON")), reglage="RACINES_CARNET_URL, RACINES_CARNET_JETON",
    essai=_essai_carnet,
)


def _essai_immich():
    im = _immich_ou_rien()
    if im is None:
        raise RuntimeError("RACINES_IMMICH_CLE n'est pas renseignée.")
    return True, im.essai()


SERVICES.ajouter(
    "immich", "Immich", genre="exterieur", cible=None,
    lit="Le nom et la vignette d'une personne, pour choisir le visage à garder quand deux fiches sont fusionnées.",
    ecrit="Rien, jamais.",
    regle=lambda: bool(os.environ.get("RACINES_IMMICH_CLE")),
    reglage="RACINES_IMMICH_URL, RACINES_IMMICH_CLE",
    essai=_essai_immich,
)
# Monté APRÈS la garde : le dernier middleware ajouté passe en premier (la garde ne voit pas ces deux routes).
maison.monter_services(app, SERVICES, lambda r: "sessions" in ETAT and ETAT["sessions"].connecte(r.cookies))
# 0.8.0 (contrat 4) : nombres « À traiter » lus par l'Anneau ; le MÊME calcul que l'écran (_calcul_a_traiter)
TUILES_A_TRAITER = (("noms", "Noms à séparer"), ("liens", "Liens suggérés"), ("doublons", "Doublons probables"),
                    ("incoherences", "Incohérences"), ("desaccords", "Dates différentes de carnet"),
                    ("visages", "Visages hors de l'arbre"), ("contacts", "Contacts hors de l'arbre"))


def _tuiles_a_traiter() -> list[dict]:
    r = _calcul_a_traiter()
    return [{"id": i, "nom": n, "nombre": len(r[i])} for i, n in TUILES_A_TRAITER]


A_TRAITER = maison.monter_a_traiter(app, _tuiles_a_traiter,
                                    lambda r: "sessions" in ETAT and ETAT["sessions"].connecte(r.cookies))


@app.middleware("http")
async def _oublier_a_traiter(request: Request, appel):
    """0.8.0 : après tout geste qui écrit (POST, PUT, DELETE réussi sous /api/), l'Anneau relit l'« À traiter »."""
    reponse = await appel(request)
    if request.method in ("POST", "PUT", "DELETE") and request.url.path.startswith("/api/") and reponse.status_code < 400:
        A_TRAITER.oublier()
    return reponse


@app.exception_handler(LectureSeule)
async def _lecture_seule(_: Request, exc: LectureSeule):
    return JSONResponse({"detail": str(exc)}, status_code=409)


# ================================================================ public

@app.get("/health")
def sante(request: Request):
    # 0.9.0 : version_socle, taches, copie_base (maison.sante) ; messages d'erreur seulement avec le jeton commun
    # ou une session. Le socle n'a ni boucle ni base : taches vide, copie_base null.
    session_ok = "sessions" in ETAT and ETAT["sessions"].connecte(request.cookies)
    return {"ok": True, "version": __version__, **maison.sante(request, session_ok=session_ok)}


# ================================================================ connexion

@app.get("/api/session")
def session(request: Request):
    s = ETAT["sessions"]
    return {"connecte": s.connecte(request.cookies), "version": __version__,
            "lecture_seule": ETAT["cfg"].lecture_seule,
            "origine_lecture_seule": ETAT["cfg"].origine_lecture_seule}


@app.post("/api/connexion")
async def connexion(request: Request, corps: dict = Body(...)):
    s = ETAT["sessions"]
    if ETAT["cfg"].attente_connexion:
        await asyncio.sleep(s.attente())
    if not s.verifier_mot_de_passe(str(corps.get("mot_de_passe", ""))):
        raise HTTPException(401, "Mot de passe incorrect.")
    r = JSONResponse({"ok": True})
    r.set_cookie(s.cookie, s.creer(), max_age=DUREE, httponly=True, samesite="strict", secure=en_https(request))
    return r


@app.post("/api/deconnexion")
def deconnexion():
    s = ETAT["sessions"]
    s.generation += 1
    try:
        _fichier_generation(ETAT["cfg"]).write_text(str(s.generation))
    except OSError:
        pass  # volume en lecture seule : la déconnexion vaut jusqu'au prochain redémarrage
    r = JSONResponse({"ok": True})
    r.delete_cookie(s.cookie)
    r.delete_cookie(COMMUN)      # « Se déconnecter » ferme aussi la connexion commune
    return r


# ================================================================ exemple d'écriture gardée

@app.post("/api/essai-ecriture")
def essai_ecriture():
    """Modèle d'une route qui écrit : la garde d'abord, l'écriture ensuite. Ici, un simple fichier
    témoin dans /data (une vraie appli écrirait chez un service extérieur)."""
    exiger_ecriture("le dossier de données")
    (ETAT["cfg"].data / "temoin.txt").write_text(datetime.now().isoformat(timespec="seconds"))
    return {"ok": True}


# ================================================================ bascule (0.1.0)
# L'écran « Bascule » montre le dernier essai et le dernier rapport écrits par la commande `python -m app.bascule`
# (dossier <données>/bascule). La bascule elle-même se lance dans le conteneur, pas depuis l'écran.

def _gramps_ou_rien():
    if not os.environ.get("RACINES_GRAMPS_PASSWORD"):
        return None
    from .bascule import __main__ as commande
    return commande.gramps()


def _lire_bascule(nom: str) -> dict | None:
    chemin = ETAT["cfg"].data / "bascule" / nom
    try:
        return json.loads(chemin.read_text())
    except (OSError, ValueError):
        return None


@app.get("/api/bascule")
def bascule():
    cfg: Config = ETAT["cfg"]
    d = cfg.data / "bascule"
    instantanes = sorted(p.name for p in d.glob("treemich-*.json")) if d.is_dir() else []
    return {
        "version": __version__,
        "message_accueil": ETAT["reglages"].tout().get("message_accueil", ""),
        "instantanes": instantanes,
        "essai": _lire_bascule("essai.json"),
        "rapport": _lire_bascule("rapport.json"),
        "sauvegarde": sauvegarde.derniere(cfg.data),
        "donnees_inscriptibles": _inscriptible(cfg.data),
    }


# ================================================================ arbre (0.3.0, tranche 2)
# Gramps fait foi : chaque écran relit l'arbre. Chaque geste passe par l'Atelier (verrou, ETag, journal, Annuler).

def _gramps():
    fabrique = ETAT.get("fabrique_gramps")          # les tests y mettent un faux Gramps
    if fabrique:
        return fabrique()
    if "gramps" not in ETAT:
        from .bascule import __main__ as commande
        ETAT["gramps"] = commande.gramps()
    return ETAT["gramps"]


def _immich_ou_rien():
    """0.5.1 : Immich en lecture (RACINES_IMMICH_CLE) ; None s'il n'est pas configuré."""
    fabrique = ETAT.get("fabrique_immich")          # les tests y mettent un faux Immich
    if fabrique:
        return fabrique()
    cle = os.environ.get("RACINES_IMMICH_CLE", "")
    if not cle:
        return None
    if "immich" not in ETAT:
        from .immich import Immich
        ETAT["immich"] = Immich(os.environ.get("RACINES_IMMICH_URL", "http://immich_server:2283"), cle)
    return ETAT["immich"]


def _atelier() -> Atelier:
    if "atelier" not in ETAT:
        cfg: Config = ETAT["cfg"]
        ETAT["atelier"] = Atelier(_gramps(), Journal(cfg.data / "journal.sqlite"), lecture_seule=cfg.lecture_seule,
                                  immich=_immich_ou_rien())
    return ETAT["atelier"]


def _arbre() -> Arbre:
    try:
        return Arbre.lire(_atelier().g)
    except ErreurGramps as exc:
        raise HTTPException(503, str(exc)) from exc


@app.exception_handler(Refus)
async def _refus(_: Request, exc: Refus):
    return JSONResponse({"detail": str(exc), "champ": exc.champ}, status_code=409)


@app.exception_handler(Choix)
async def _choix(_: Request, exc: Choix):
    return JSONResponse({"choix": {"question": exc.question, "options": exc.options}})


@app.exception_handler(GesteEnLecture)
async def _geste_en_lecture(_: Request, exc: GesteEnLecture):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(ErreurGramps)
async def _erreur_gramps(_: Request, exc: ErreurGramps):
    return JSONResponse({"detail": str(exc)}, status_code=503)


def _lien_gramps(gramps_id: str) -> str:
    base = os.environ.get("RACINES_GRAMPS_LIEN", "").rstrip("/")
    return f"{base}/person/{gramps_id}" if base and gramps_id else ""


@app.get("/api/personnes")
def personnes(q: str = ""):
    arbre = _arbre()
    toutes = arbre.liste()
    if q.strip():
        mots = sans_accents(q).split()
        toutes = [r for r in toutes if all(m in arbre.texte_recherche(r["poignee"]) for m in mots)]
    recentes = sorted(arbre.liste(), key=lambda r: -r["change"])[:5] if not q.strip() else []
    return {"personnes": toutes, "recentes": recentes, "total": len(arbre.personnes)}


@app.get("/api/personnes/{h}")
def fiche(h: str):
    arbre = _arbre()
    if h not in arbre.personnes:
        raise HTTPException(404, "Cette personne n'est pas (ou plus) dans l'arbre.")
    return _completer(arbre, h)


def _completer(arbre: Arbre, h: str) -> dict:
    f = arbre.fiche(h)
    f["lien_gramps"] = _lien_gramps(f["gramps_id"])
    ecartees = _atelier().journal.ecartees()
    f["suggestions"] = [s for s in f["suggestions"] if s["cle"] not in ecartees]
    f["doublons"] = [d for d in f["doublons"] if d["cle"] not in ecartees]
    f["choix_ajout"] = _atelier().options_ajout(arbre, h)     # 0.9.0 : « avec qui ? » de la fiche en brouillon
    return f


def _avec_fiche(resultat: dict) -> dict:
    h = resultat.get("poignee")
    arbre = _arbre()
    if h and h in arbre.personnes:
        resultat["fiche"] = _completer(arbre, h)
    return resultat


@app.post("/api/personnes")
def creer_personne(corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().creer(corps))


@app.put("/api/personnes/{h}")
def modifier_personne(h: str, corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().modifier(h, corps))


@app.get("/api/personnes/{h}/suppression")
def bilan_suppression(h: str):
    return _atelier().bilan_suppression(h)


@app.post("/api/personnes/{h}/supprimer")
def supprimer_personne(h: str, corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    return _atelier().supprimer(h, str(corps.get("confirmation", "")))


@app.post("/api/personnes/{h}/liens")
def lier(h: str, corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().lier(h, str(corps.get("type", "")), cible=corps.get("cible"),
                                       nouvelle=corps.get("nouvelle"), famille=corps.get("famille")))


@app.post("/api/personnes/{h}/fiche")
def enregistrer_fiche(h: str, corps: dict = Body(...)):
    """0.9.0 : toute la fiche en brouillon écrite d'un coup (identité, mariages, ajouts, retraits) : un geste, un
    Annuler. Corps : {identite?, couples: [{famille, mariage, divorce}], ajouts: [{id, type, cible | nouvelle, avec}],
    retraits: [{type, autre, famille}]} ; « avec » : poignée de famille, « nouvelle » ou « brouillon:<id> »."""
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().enregistrer_fiche(h, corps))


@app.post("/api/personnes/{h}/liens/retirer")
def delier(h: str, corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().delier(h, str(corps.get("type", "")), str(corps.get("autre", "")),
                                         famille=corps.get("famille")))


@app.post("/api/suggestions/accepter")
def accepter_suggestion(corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().rattacher(str(corps.get("enfant", "")), str(corps.get("depuis", "")),
                                            str(corps.get("vers", ""))))


@app.post("/api/suggestions/ecarter")
def ecarter_suggestion(corps: dict = Body(...)):
    """« Non » : la suggestion ne revient plus (gardée dans le dossier de données, pas dans Gramps)."""
    _atelier().journal.ecarter(str(corps.get("cle", "")))
    return {"ok": True}


@app.get("/api/a-traiter")
def a_traiter():
    """0.4.0 : ce qui reste à régler dans l'arbre, relu en direct (une ligne disparaît dès qu'elle est réglée).
    Écarter (« Non », « Laisser ainsi ») passe par /api/suggestions/ecarter, avec la clé de la ligne."""
    return _calcul_a_traiter()


def _calcul_a_traiter() -> dict:
    arbre = _arbre()
    ecartees = _atelier().journal.ecartees()
    noms = [x for x in arbre.noms_a_separer() if x["cle"] not in ecartees]
    liens = [s for s in arbre.suggestions() if s["cle"] not in ecartees]
    doublons = [d for d in arbre.doublons() if d["cle"] not in ecartees]       # 0.5.0
    # 0.7.0 (tranche 4) : incohérences ; visages Immich et contacts carnet hors de l'arbre ; dates différentes
    from .arbre import controles
    incoherences = [x for x in controles.incoherences(arbre) if x["cle"] not in ecartees]
    visages, contacts, desaccords, erreurs = [], [], [], {}
    lus: list[dict] = []
    caches: set[str] = set()
    try:
        lus = _lu("carnet", lambda: _carnet().contacts())
        groupes = set(ETAT["reglages"].tout().get("groupes_carnet") or [])     # 0.8.0
        contacts = [x for x in controles.contacts_hors_arbre(arbre, lus, groupes) if x["cle"] not in ecartees]
        caches = controles.visages_caches(lus, groupes)
        desaccords = [x for x in controles.desaccords(arbre, lus) if x["cle"] not in ecartees]
    except Exception as exc:                     # noqa: BLE001 — carnet muet : la tuile le dit, rien d'autre ne casse
        erreurs["carnet"] = str(exc) or exc.__class__.__name__
    im = _immich_ou_rien()
    if im is None:
        erreurs["visages"] = "Immich n'est pas relié (RACINES_IMMICH_CLE)."
    else:
        try:
            # un même humain une seule fois ; 0.8.0 : le visage d'un contact d'un groupe non coché est caché aussi
            montres = {c["immich_id"] for c in contacts if c.get("immich_id")} | caches
            visages = [x for x in controles.visages_hors_arbre(arbre, _lu("immich", im.personnes), montres)
                       if x["cle"] not in ecartees]
        except Exception as exc:                 # noqa: BLE001
            erreurs["visages"] = str(exc) or exc.__class__.__name__
    # le nombre (badge) ne compte que ce qui est à corriger dans l'arbre ; visages et contacts sont des pistes
    total = len(noms) + len(liens) + len(doublons) + len(incoherences) + len(desaccords)
    return {"noms": noms, "liens": liens, "doublons": doublons, "incoherences": incoherences, "visages": visages,
            "contacts": contacts, "desaccords": desaccords, "erreurs": erreurs, "total": total}


_LUS: dict[str, tuple[float, list]] = {}


def _lu(quoi: str, lire, duree: float = 60.0) -> list:
    """Listes d'Immich et de carnet gardées 60 s (Ultron 13) ; vidées après chaque écriture qui les change."""
    import time
    trouve = _LUS.get(quoi)
    if trouve and time.monotonic() - trouve[0] < duree:
        return trouve[1]
    valeur = lire()
    _LUS[quoi] = (time.monotonic(), valeur)
    return valeur


def _oublier_lus() -> None:
    _LUS.clear()


def _carnet():
    fabrique = ETAT.get("fabrique_carnet")          # les tests y mettent un faux carnet
    if fabrique:
        return fabrique()
    from .carnet import Carnet
    return Carnet.depuis_env()


@app.post("/api/immich/ajouter")
def immich_ajouter(corps: dict = Body(...)):
    """Visage Immich hors de l'arbre → nouvelle fiche (nom coupé comme à la bascule, naissance d'Immich)."""
    exiger_ecriture("Gramps")
    from .bascule.traduction import _couper
    prenoms, nom = _couper(str(corps.get("nom", "")).strip())
    naissance = str(corps.get("naissance", ""))
    d = {"prenoms": prenoms, "nom": nom, "immich": str(corps.get("immich", "")),
         "naissance": {"date": _jjmmaaaa(naissance), "lieu": ""}}
    r = _atelier().creer(d)
    _oublier_lus()
    return _avec_fiche(r)


def _jjmmaaaa(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if len(iso) == 10 and iso[4] == "-" else ""


@app.post("/api/immich/relier")
def immich_relier(corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    r = _atelier().poser_immich(str(corps.get("poignee", "")), str(corps.get("immich", "")))
    _oublier_lus()
    return _avec_fiche(r)


@app.get("/api/carnet/groupes")
def carnet_groupes():
    """0.8.0 : les groupes de carnet (nom, nombre de personnes), plus « Sans groupe », et ceux qui sont cochés."""
    try:
        lus = _carnet().groupes()
        sans = sum(1 for c in _lu("carnet", lambda: _carnet().contacts()) if not c.get("groupes"))
    except Exception as exc:                   # noqa: BLE001
        raise HTTPException(409, str(exc) or exc.__class__.__name__) from exc
    return {"groupes": [{"nom": "(sans groupe)", "libelle": "Sans groupe", "nombre": sans}]
            + [{"nom": g["nom"], "libelle": g["nom"], "nombre": g.get("nombre", 0)} for g in lus],
            "coches": ETAT["reglages"].tout().get("groupes_carnet") or []}


@app.post("/api/carnet/ajouter")
def carnet_ajouter(corps: dict = Body(...)):
    """Contact hors de l'arbre → nouvelle fiche, puis carnet relie le contact à cette fiche. Annuler défait les deux."""
    exiger_ecriture("Gramps")
    uid = str(corps.get("uid", ""))
    _oublier_lus()
    c = next((x for x in _carnet().contacts() if x["uid"] == uid), None)
    if not c:
        raise HTTPException(404, "Contact inconnu de carnet.")
    d = {"prenoms": c.get("prenom", ""), "nom": c.get("nom_famille", ""), "immich": c.get("immich_id") or "",
         "naissance": {"date": _jjmmaaaa(c.get("naissance") or ""), "lieu": ""},
         "deces": {"date": _jjmmaaaa(c.get("deces") or ""), "lieu": "", "decede": bool(c.get("decede"))}}
    arbre = _arbre()
    if d["immich"] and any(arbre.attributs(x).get("Immich") == d["immich"] for x in arbre.personnes):
        d["immich"] = ""                       # visage déjà relié ailleurs : la fiche est créée sans
    r = _atelier().creer(d)
    from .arbre import controles
    ident = controles.id_carnet(_arbre(), r["poignee"])
    try:
        _carnet().lier(uid, ident)
        _atelier().journal.poser_suite(r["geste"], {"carnet": {"uid": uid, "ident": ident}})
        r["carnet"] = "Contact relié à la nouvelle fiche dans carnet."
    except Exception as exc:                   # noqa: BLE001
        # la ligne du contact revient dans « À traiter » avec « Relier à <cette fiche> » (même visage), sans doublon
        r["carnet"] = f"Fiche créée, mais carnet n'a pas pu relier le contact : {exc}"
    _oublier_lus()
    return _avec_fiche(r)


@app.post("/api/carnet/relier")
def carnet_relier(corps: dict = Body(...)):
    exiger_ecriture("carnet")
    from .arbre import controles
    h = str(corps.get("poignee", ""))
    arbre = _arbre()
    if h not in arbre.personnes:
        raise HTTPException(404, "Cette personne n'est pas (ou plus) dans l'arbre.")
    try:
        _carnet().lier(str(corps.get("uid", "")), controles.id_carnet(arbre, h))
    except Exception as exc:                   # noqa: BLE001
        raise HTTPException(409, str(exc)) from exc
    _oublier_lus()
    return {"ok": True}


@app.post("/api/carnet/trancher")
def carnet_trancher(corps: dict = Body(...)):
    """Date différente : « carnet » → écrite dans l'arbre (annulable) ; « arbre » → écrite dans carnet (iCloud).
    La ligne est recalculée ici d'après sa clé (Ultron 18) : rien n'est écrit si elle a changé depuis l'affichage."""
    garder = corps.get("garder")
    if garder not in ("carnet", "arbre"):
        raise HTTPException(400, "Garder « carnet » ou « arbre ».")
    exiger_ecriture("Gramps" if garder == "carnet" else "carnet")
    from .arbre import controles
    _oublier_lus()
    arbre = _arbre()
    try:
        lus = _carnet().contacts()
    except Exception as exc:                   # noqa: BLE001
        raise HTTPException(409, str(exc)) from exc
    d = next((x for x in controles.desaccords(arbre, lus) if x["cle"] == corps.get("cle")), None)
    if not d:
        raise HTTPException(409, "Cette date a changé (dans l'arbre ou dans carnet) depuis l'affichage : rien n'a été "
                                 "écrit. Relis « À traiter ».")
    if garder == "carnet":
        fiche = arbre.fiche_sans_suggestions(d["poignee"])
        detail = fiche["naissance_detail" if d["champ"] == "naissance" else "deces_detail"]
        valeur = {"date": d["vers_arbre"], "lieu": detail["lieu"]}
        if d["champ"] == "deces":
            valeur["decede"] = True
        return _avec_fiche(_atelier().modifier(d["poignee"], {d["champ"]: valeur}))
    if not d["vers_carnet"]:
        raise HTTPException(409, f"L'arbre n'a rien d'écrivable dans carnet ({d['pourquoi']}).")
    try:
        r = _carnet().date(d["uid"], d["champ"], d["vers_carnet"], d["attendu"])
    except Exception as exc:                   # noqa: BLE001
        raise HTTPException(409, str(exc)) from exc
    _oublier_lus()
    return {"ok": True, "carnet": r}


@app.post("/api/personnes/{h}/demi")
def demi(h: str, corps: dict = Body(...)):
    """0.5.2 : « Demi-frère par … » sur un lien de fratrie sans parent commun écrit."""
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().demi(h, str(corps.get("frere", "")), str(corps.get("parent", ""))))


@app.post("/api/doublons/fusionner")
def fusionner(corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().fusionner(str(corps.get("garder", "")), str(corps.get("retirer", "")),
                                            immich=corps.get("immich")))


@app.get("/api/immich/vignette/{pid}")
def vignette_immich(pid: str):
    """0.5.1 : vignette d'une personne d'Immich (choix du visage dans une fusion)."""
    from fastapi.responses import Response
    im = _immich_ou_rien()
    v = im.vignette(pid) if im else None
    if not v:
        raise HTTPException(404, "Vignette introuvable.")
    return Response(content=v[0], media_type=v[1], headers={"Cache-Control": "private, max-age=3600"})


@app.get("/api/suggestions")
def suggestions():
    """Toutes les suggestions de l'arbre, sauf celles écartées (la tuile À traiter de la tranche 4 les reprendra)."""
    ecartees = _atelier().journal.ecartees()
    return {"suggestions": [s for s in _arbre().suggestions() if s["cle"] not in ecartees]}


@app.put("/api/familles/{f}/couple")
def couple(f: str, corps: dict = Body(...)):
    exiger_ecriture("Gramps")
    return _avec_fiche(_atelier().couple(f, corps))


@app.get("/api/dates")
def comprendre_date(texte: str = ""):
    try:
        d = dates_arbre.comprendre(texte)
    except dates_arbre.DateIncomprise as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "compris": dates_arbre.afficher(d) if d else "", "vide": d is None}


# ---------------------------------------------------------------- arbre 2D (0.6.0, tranche 3)
ANNUAIRE = maison.Annuaire()


def _lien_sillage(immich: str, request: Request) -> str:
    """« Voir dans Sillage » : la page chemin de la personne (même forme que carnet, /#/chemin/<id Immich>)."""
    if not immich:
        return ""
    adresse = ANNUAIRE.adresse("Sillage", prive=maison.est_prive(request.headers.get("host", "")))
    return f"{adresse}/#/chemin/{immich}" if adresse else ""


@app.get("/api/arbre")
def arbre_depart(request: Request):
    """L'arbre de départ : la personne choisie dans les réglages (vide : à choisir une fois)."""
    h = ETAT["reglages"].tout().get("personne_depart", "")
    arbre = _arbre()
    if not h or h not in arbre.personnes:
        return {"centre": None}
    return _vue_arbre(arbre, h, request)


@app.get("/api/arbre/{h}")
def arbre_autour(h: str, request: Request):
    arbre = _arbre()
    if h not in arbre.personnes:
        raise HTTPException(404, "Cette personne n'est pas (ou plus) dans l'arbre.")
    return _vue_arbre(arbre, h, request)


def _vue_arbre(arbre: Arbre, h: str, request: Request) -> dict:
    vue = arbre.autour(h)
    immich = arbre.attributs(h).get("Immich", "")
    vue["sillage"] = _lien_sillage(immich, request)
    vue["depart"] = ETAT["reglages"].tout().get("personne_depart", "")
    vue["nom"] = arbre.nom(h)
    return vue


@app.get("/api/lieux")
def lieux():
    arbre = _arbre()
    return {"lieux": sorted({arbre.nom_lieu(h) for h in arbre.lieux} - {""}, key=sans_accents)}


@app.get("/api/journal")
def journal_gestes():
    return {"gestes": _atelier().journal.liste()}


@app.post("/api/journal/{ident}/annuler")
def annuler_geste(ident: int):
    exiger_ecriture("Gramps")
    r = _atelier().annuler(ident)
    # 0.7.0 : la liaison posée dans carnet par « Ajouter à l'arbre » est retirée avec la fiche (choix de Julien)
    suite = _atelier().journal.suite(ident).get("carnet")
    if suite:
        try:
            _carnet().retirer(suite["uid"], suite["ident"])
            r["carnet"] = "Liaison du contact retirée dans carnet."
        except Exception as exc:               # noqa: BLE001
            r["carnet"] = f"Fiche retirée, mais carnet garde le lien vers elle : {exc}"
        _oublier_lus()
    return _avec_fiche(r)


# ================================================================ réglages (0.6.0)
# Réglages internes de l'appli : les changer ou les restaurer est permis même en lecture seule
# (la lecture seule ne protège que les services extérieurs).

@app.get("/api/reglages")
def lire_reglages():
    return {"reglages": ETAT["reglages"].tout()}


@app.put("/api/reglages")
def changer_reglages(corps=Body(...)):
    if not isinstance(corps, dict):
        raise HTTPException(400, "Réglages attendus sous la forme {clé: valeur}.")
    try:
        return {"reglages": ETAT["reglages"].changer(corps)}
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, f"Valeur refusée : {exc}.") from exc


# ================================================================ sauvegarde (contrat de sauvegarde 1)

@app.get("/externe/sauvegarde")
def externe_sauvegarde(request: Request):
    """Lue chaque nuit par l'Anneau, avec le jeton commun. Réglages publics et version seulement."""
    acceptes = maison.jetons()
    if not acceptes:
        raise HTTPException(404, "Not Found")                 # MAISON_JETON vide : porte fermée
    if not maison.jeton_valide(maison.jeton_propose(request.headers), acceptes):
        raise HTTPException(401, "Jeton commun manquant ou invalide.")
    return maison.sauvegarde(APPLI, __version__, ETAT["reglages"].tout(), exclus=EXCLUS_SAUVEGARDE)


def _demander_anneau(le: str = "") -> dict:
    """Demande à l'Anneau ; ses pannes deviennent des messages clairs (404 rien à restaurer, 503 injoignable)."""
    if le and not JOUR.match(le):
        raise HTTPException(400, "Date attendue sous la forme AAAA-MM-JJ.")
    try:
        reponse = maison.lire_sauvegarde(APPLI, le, lire=ETAT.get("lire_anneau"))
    except Exception as exc:                                  # noqa: BLE001 — urllib, réseau, JSON…
        if getattr(exc, "code", None) == 404:
            raise HTTPException(404, "L'Anneau n'a aucune sauvegarde de Racines"
                                     f"{' le ' + le if le else ''}.") from exc
        raise HTTPException(503, "L'Anneau ne répond pas : restauration impossible pour l'instant "
                                 f"({exc.__class__.__name__}).") from exc
    if not isinstance(reponse, dict):
        raise HTTPException(503, "Réponse de l'Anneau illisible.")
    if le and not isinstance(reponse.get("reglages"), dict):
        raise HTTPException(404, f"L'Anneau n'a aucune sauvegarde de Racines le {le}.")
    return reponse


@app.get("/api/restaurer")
def restaurer_voir(le: str = ""):
    if not le:
        dates = _demander_anneau().get("dates") or []
        return {"dates": [d for d in dates if isinstance(d, str)]}
    sauve = _demander_anneau(le)
    return {"le": le, "version": sauve.get("version", ""),
            "differences": maison.differences(ETAT["reglages"].tout(), sauve["reglages"], EXCLUS_SAUVEGARDE)}


@app.post("/api/restaurer")
def restaurer(corps: dict = Body(...)):
    le = str(corps.get("le", ""))
    if not le:
        raise HTTPException(400, "Choisis la date de la sauvegarde à restaurer.")
    sauve = _demander_anneau(le)
    reglages = ETAT["reglages"]
    appliques, ignores = [], []
    for d in maison.differences(reglages.tout(), sauve["reglages"], EXCLUS_SAUVEGARDE):
        try:
            reglages.changer({d["cle"]: d["sauve"]})
            appliques.append(d["cle"])
        except (TypeError, ValueError):
            ignores.append(d["cle"])          # valeur d'une ancienne version qui n'a plus le bon type
    journal.warning("réglages restaurés depuis la sauvegarde du %s : %s", le, ", ".join(appliques) or "aucun")
    return {"le": le, "appliques": appliques, "ignores": ignores, "reglages": reglages.tout()}


# ================================================================ interface

PREFIXES_MACHINE = ("api", "ha", "externe")   # 0.12.5 : adresses lues par des programmes, jamais la page d'accueil


@app.get("/{chemin:path}")
def interface(chemin: str):
    # 0.12.5 : une adresse de programme inconnue répond 404 en JSON. Avant, elle recevait index.html en 200 :
    # api.js n'arrivait pas à lire le JSON, rendait null et l'écran restait sur « Lecture… » (audit du 12/12/2026).
    if chemin.split("/", 1)[0] in PREFIXES_MACHINE:
        raise HTTPException(404, "Adresse inconnue.")
    statique = ETAT["cfg"].static
    fichier = (statique / chemin).resolve() if chemin else None
    if fichier and fichier.is_file() and statique.resolve() in fichier.parents:
        return FileResponse(fichier)
    index = statique / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Interface non compilée."}, status_code=404)
