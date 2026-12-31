"""Racines : saisie de l'arbre généalogique sur Gramps Web (FastAPI + interface Svelte compilée).

Routes : /health (publique), /api/session, /api/connexion, /api/deconnexion,
/api/personnes (0.9.0 : /api/personnes/{h}/fiche, tout d'un coup), /api/familles, /api/dates, /api/lieux, /api/arbre,
/api/a-traiter, /api/carnet/*, /api/immich/*, /api/reglages et /api/restaurer (0.6.0),
/externe/sauvegarde (jeton commun, pour l'Anneau), /externe/carnet/nom et /externe/carnet/mariage (0.13.0, jeton dédié
RACINES_CARNET_JETON), /api/maison/services et
/api/maison/services/{id}/verifier (0.10.0, contrat 3 : session ou ANNEAU_CLE, voir maison.monter_services),
/api/maison/a-traiter (contrat 4),
0.11.0 (charte 0.17.0, socle 0.17.8) : /api/etat, /api/changelog, /api/journal… (Journal commun : le seul historique ; ses lignes
« geste » ont pour moteur d'annulation le registre des transactions, `arbre/transactions.py`),
puis l'interface. L'écran Bascule et la fiche Treemich sont retirés en 0.11.0 (Treemich sort de la stack) ; la commande
`python -m app.bascule` en console reste.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import __version__, journal as historique, maison, sauvegarde
from .arbre import dates as dates_arbre
from .arbre import gestes_au_journal as gj
from .arbre.gestes import Atelier, Choix, Refus
from .arbre.gestes import LectureSeule as GesteEnLecture
from .arbre.modele import Arbre, sans_accents
from .arbre.transactions import Transactions
from .bascule.gramps import ErreurGramps
from .auth import COMMUN, DUREE, Sessions, en_https
from .config import APPLI, Config, charger

ETAT: dict = {}
PUBLIQUES = ("/api/connexion", "/api/session")
journal = logging.getLogger("racines")

# ---------------------------------------------------------------- réglages d'usage (0.6.0, contrat 2)
# Ce que l'utilisateur règle dans l'appli : jamais dans la stack. Le type de la valeur par défaut fixe le type.
# 0.11.0 : « message_accueil » est retiré : il ne s'affichait que sur l'écran Bascule, retiré lui aussi (une ancienne sauvegarde qui
# le porte est lue sans lui : les clés inconnues sont ignorées). Aucune clé n'est renommée.
REGLAGES_DEFAUTS = {
    "personne_depart": "",       # 0.6.0 : poignée Gramps de la personne au centre de l'arbre à l'ouverture
    # 0.8.0 : groupes de carnet montrés dans « Contacts carnet hors de l'arbre » (choix du propriétaire : aucun au départ,
    # « Sans groupe » coché ; un groupe coché suffit ; les proches toujours). 0.11.0 : réglage du lien avec carnet, donc
    # sur la fiche « carnet » de Connexion (la clé ne change pas).
    "groupes_carnet": ["(sans groupe)"],
}
# Anciennes variables de la stack, lues UNE fois (premier démarrage) pour reprendre la valeur, puis plus jamais.
REGLAGES_VARIABLES: dict = {}
# Aucun réglage secret (charte § 3.9) : la liste est explicite, même vide ; le test test_secrets_jamais_dans_l_api le vérifie.
REGLAGES_SECRETS: tuple[str, ...] = ()
# Libellés de l'écran et du Journal : une seule table, rendue par GET /api/reglages (« noms »)
REGLAGES_LIBELLES = {"personne_depart": "Personne au centre de l'arbre", "groupes_carnet": "Groupes de carnet dans « À traiter »"}
# Clés à ne jamais sortir de l'appli, en plus de ce que maison.est_secret() écarte déjà (un nom de secret).
# Liste explicite même vide : une appli y met un réglage qui contient un chemin personnel, un nom de proche…
EXCLUS_SAUVEGARDE: tuple[str, ...] = tuple(k for k in REGLAGES_SECRETS if not maison.est_secret(k))
JOUR = re.compile(r"^\d{4}-\d{2}-\d{2}$")

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"    # dans l'image : /app/CHANGELOG.md (Dockerfile)


def _fichier_generation(cfg: Config) -> Path:
    return cfg.data / "session_generation"


def _lire_generation(cfg: Config) -> int:
    try:
        return int(_fichier_generation(cfg).read_text().strip())
    except (OSError, ValueError):
        return 0


# ---------------------------------------------------------------- le dossier de données accepte-t-il l'écriture ? (0.11.0)

def _essai_ecriture(dossier: Path) -> str:
    """Écrit un fichier d'essai puis l'efface. « ok » ; « ecriture » : l'écriture est refusée (volume plein, en lecture
    seule, parti) ; « effacement » : l'écriture passe mais le fichier d'essai ne s'efface pas (le dossier reste utilisable)."""
    essai = dossier / ".essai-ecriture"
    try:
        essai.write_text("ok")
    except OSError:
        return "ecriture"
    try:
        essai.unlink()
    except OSError:
        return "effacement"
    return "ok"


def _inscriptible(dossier: Path) -> bool:
    resultat = _essai_ecriture(dossier)
    if resultat == "effacement":
        journal.warning("le dossier de données accepte l'écriture mais pas l'effacement du fichier d'essai")
    return resultat != "ecriture"


TACHE_DONNEES = "ecriture-du-dossier"
PERIODE_DONNEES_S = 3600
ID_TUILE_DONNEES = "donnees"


def verifier_donnees() -> bool:
    """Essaie d'écrire dans le dossier de données (fichier d'essai créé puis retiré) et garde le résultat dans ETAT.
    Au démarrage, puis toutes les heures (tâche « ecriture-du-dossier »). Un refus devient une tuile « À traiter » (jamais
    acceptable), ET le tour échoue (OSError) : la tâche passe en erreur dans /health. Un fichier d'essai qui ne s'efface pas
    n'est pas un refus d'écriture (avertissement seulement)."""
    cfg = ETAT.get("cfg")
    if cfg is None:
        return False
    avant = ETAT.get("donnees_ecriture")
    ok = _inscriptible(cfg.data)
    ETAT["donnees_ecriture"] = ok
    if avant is not ok:
        A_TRAITER.oublier()                  # l'« À traiter » se recalcule à la prochaine lecture
    if not ok:
        journal.warning("le dossier de données refuse l'écriture")
        raise OSError("le dossier de données refuse l'écriture")
    return ok


async def surveiller_donnees(dormir=asyncio.sleep, tours: int | None = None) -> None:
    """Boucle d'une heure (tâche régulière du registre TACHES) ; `dormir` et `tours` servent aux tests."""
    fait = 0
    while tours is None or fait < tours:
        await dormir(PERIODE_DONNEES_S)
        try:
            async with maison.TACHES.tour_async(TACHE_DONNEES):
                await asyncio.to_thread(verifier_donnees)
        except Exception as exc:                                  # noqa: BLE001 — la boucle ne meurt pas
            journal.warning("essai d'écriture du dossier de données raté (%s)", maison.message_erreur(exc))
        fait += 1


async def _rattraper_en_fond(registre, j) -> int:
    """La reprise des gestes de l'ancien historique au Journal, hors du démarrage : dans un fil, l'appli répond pendant ce temps."""
    try:
        return await asyncio.to_thread(gj.rattraper, registre, j)
    except asyncio.CancelledError:
        raise
    except Exception as exc:                                       # noqa: BLE001
        journal.warning("reprise de l'ancien historique ratée (%s)", maison.message_erreur(exc))
        return 0


def bases_a_copier(dossier: Path) -> list[Path]:
    """Les bases de la copie de nuit : le Journal commun et le registre des transactions (moteur d'Annuler, et ce qui a été
    écarté). Le socle 0.18.1 les copie en journal-derniere.db et journal-sqlite-derniere.db."""
    return [dossier / "journal.db", dossier / "journal.sqlite"]


@asynccontextmanager
async def cycle(app: FastAPI):
    cfg = ETAT.get("cfg") or charger()
    cfg.data.mkdir(parents=True, exist_ok=True)
    ETAT.update(cfg=cfg, sessions=Sessions(APPLI, cfg.password, _lire_generation(cfg)),
                demarrage=datetime.now().astimezone(), debut=time.monotonic())
    reglages = maison.Reglages(cfg.data / "reglages.json", REGLAGES_DEFAUTS, REGLAGES_VARIABLES, REGLAGES_SECRETS)
    ETAT["reglages"] = reglages
    ETAT.setdefault("lire_anneau", None)     # les tests y mettent un faux Anneau (argument lire= de maison)
    # 0.11.0 : le Journal commun (journal.db) s'ouvre AVANT tout ce qui y écrit. Base illisible : l'appli démarre quand même
    # (journal absent, routes en 503, aucun geste refusé). Le registre des transactions (journal.sqlite) est le moteur d'Annuler.
    ETAT["journal"] = app.state.journal = None
    ETAT["registre"] = None
    try:
        ETAT["registre"] = Transactions(cfg.data / "journal.sqlite")
    except (OSError, sqlite3.Error) as exc:
        journal.warning("registre des transactions indisponible (%s)", maison.message_erreur(exc))
    reprise = None
    try:
        j = historique.Journal(cfg.data / "journal.db")
        j.annuleur("reglage", _defaire_reglage)
        j.annuleur(gj.QUOI, _defaire_geste)
        j.annuleur(gj.QUOI_ECARTEE, lambda avant, apres: gj.defaire_ecartee(_registre(), avant, apres))
        j.annuleur("liaison", _defaire_liaison_carnet)
        ETAT["journal"] = app.state.journal = j
        for k in reglages.repris:      # le nom seulement : la valeur peut être personnelle
            _noter("reglage-repris", f"Réglage « {REGLAGES_LIBELLES.get(k, 'autre')} » repris de l'ancienne variable de la stack "
                   "(premier démarrage).", "automatique", detail=f"Variable lue une seule fois : {REGLAGES_VARIABLES[k]}")
        if ETAT["registre"] is not None:
            if cfg.synchrone:
                gj.rattraper(ETAT["registre"], j)             # tests : tout est repris avant la première requête
            else:
                reprise = asyncio.create_task(_rattraper_en_fond(ETAT["registre"], j))     # le démarrage n'attend pas
    except (OSError, sqlite3.Error) as exc:
        journal.warning("journal indisponible (%s)", maison.message_erreur(exc))
    # 0.11.0 : le dossier de données s'essaie d'abord (au démarrage puis toutes les heures) ; un refus fait échouer le tour de
    # la tâche, jamais le démarrage
    maison.TACHES.declarer(TACHE_DONNEES, PERIODE_DONNEES_S)
    try:
        with maison.TACHES.tour(TACHE_DONNEES):
            verifier_donnees()
    except OSError:
        pass                                  # déjà dit : ETAT["donnees_ecriture"] vaut False, la tâche est en erreur
    taches = [asyncio.create_task(surveiller_donnees())]
    if reprise:
        taches.append(reprise)
    if ETAT["journal"] is not None:
        taches.append(asyncio.create_task(ETAT["journal"].planifier_purge()))
    # 0.12.0 : copie de nuit des deux bases (00:50, maison.HEURES_COPIE) dans <données>/copies
    taches.append(asyncio.create_task(maison.planifier_copie(APPLI, bases_a_copier(cfg.data), cfg.data / "copies")))
    # 0.2.0 : sauvegarde de Gramps chaque nuit (02:30), si le compte de Racines est configuré
    taches.append(asyncio.create_task(sauvegarde.boucle(_gramps_ou_rien, cfg.data, noter=_noter_sauvegarde)))
    yield
    for t in taches:
        t.cancel()
    await asyncio.gather(*taches, return_exceptions=True)


app = FastAPI(title=APPLI, version=__version__, lifespan=cycle, docs_url=None, redoc_url=None)


# ================================================================ sécurité

_ANNULER_JOURNAL = re.compile(r"^/api/journal/\d+/annuler$")


@app.middleware("http")
async def _ancien_annuler(request: Request, appel):
    """0.11.0 : en 0.10, `POST /api/journal/<n>/annuler` voulait dire « annuler le GESTE n » ; c'est maintenant « la LIGNE n du Journal ».
    Un écran resté ouvert d'avant la mise à jour enverrait le numéro d'un geste : il tomberait sur une autre ligne. Le nouvel écran envoie
    toujours `{le, phrase}` (la date et la phrase de la ligne) : sans ces deux textes, l'appel est refusé, rien n'est annulé."""
    if request.method == "POST" and _ANNULER_JOURNAL.match(request.url.path):
        try:
            corps = json.loads((await request.body()) or b"null")
        except ValueError:
            corps = None
        if not (isinstance(corps, dict) and isinstance(corps.get("le"), str) and isinstance(corps.get("phrase"), str)):
            return JSONResponse({"detail": "Recharge la page : Racines a été mis à jour."}, status_code=409)
    return await appel(request)


@app.middleware("http")
async def garde(request: Request, appel):
    # /externe/… n'est pas gardé ici : chaque route y vérifie son jeton elle-même (jeton commun, ou RACINES_CARNET_JETON).
    chemin = request.url.path
    if chemin.startswith("/api/"):
        if chemin not in PUBLIQUES and not ETAT["sessions"].connecte(request.cookies):
            return JSONResponse({"detail": "Connexion nécessaire."}, status_code=401)
        # 0.11.0 : toute écriture venue d'un autre site est refusée, quelle que soit la route
        if request.method not in ("GET", "HEAD", "OPTIONS") and chemin != "/api/connexion":
            try:
                _origine_permise(request)
            except HTTPException as exc:
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    reponse = await appel(request)
    if chemin.startswith(("/api/", "/externe/")) and not chemin.startswith("/api/immich/vignette/"):
        reponse.headers["Cache-Control"] = "no-store"         # 0.5.3 : la vignette Immich garde son cache privé
    return reponse


def _origine_permise(request: Request) -> None:
    """Origin / Sec-Fetch-Site ne doivent pas montrer un autre site (le middleware l'applique à toute écriture sous /api/)."""
    # Sec-Fetch-Site est posé par le navigateur lui-même : fiable même derrière Tailscale Serve ou un relais qui
    # réécrit Host. Sans lui (vieux navigateur, programme), on compare Origin et Host.
    site = request.headers.get("sec-fetch-site")
    if site:
        if site not in ("same-origin", "none"):
            raise HTTPException(403, "Demande venue d'un autre site : refusée.")
        return
    origine = request.headers.get("origin")
    if origine:
        hote = origine.split("://", 1)[-1].split("/", 1)[0]
        if hote != request.headers.get("host"):
            raise HTTPException(403, "Demande venue d'un autre site : refusée.")


class LectureSeule(Exception):
    """Écriture refusée : l'appli tourne en lecture seule (MAISON_LECTURE_SEULE, ou RACINES_LECTURE_SEULE pour elle seule)."""


def exiger_ecriture(quoi: str = "") -> None:
    """À appeler en tête de toute route, et de toute fonction, qui écrit chez un service extérieur
    (Gramps Web, carnet…). Le refus arrive avant toute trace dans le Journal."""
    if ETAT["cfg"].lecture_seule:
        raise LectureSeule(f"Mode lecture seule : rien n'est écrit{' dans ' + quoi if quoi else ''}.")
    # 0.11.0 : un dossier de données qui refuse l'écriture ne garderait aucune trace du geste (ni registre, ni Journal) : rien ne part
    if ETAT.get("donnees_ecriture") is False:
        raise LectureSeule("Le dossier de données refuse l'écriture : Racines ne pourrait pas noter le geste, donc rien n'est "
                           "écrit. Vois « À traiter » (Dossier de données).")


# ================================================================ Journal commun (0.11.0, charte § 11)
# Un seul historique, `journal.db`, routes du socle (GET /api/journal, POST /api/journal/{id}/annuler…). Une ligne par chose
# faite, en phrase du quotidien. Origine : « ecran » (un geste de l'écran), « automatique » (la sauvegarde de nuit, la reprise des
# réglages), « externe » (0.13.0 : un nom ou un mariage écrit à la demande de carnet). Jamais de secret ni de valeur personnelle dans `avant` / `apres`
# (seulement de quoi défaire : numéro de geste et empreinte, clé d'une suggestion, uid et identifiant d'un contact).

def _noter(quoi: str, phrase: str, origine: str = "ecran", service: str | None = None, avant: dict | None = None,
           apres: dict | None = None, annulable: bool = False, detail: str | None = None):
    """Écrit au Journal commun ; rend le numéro de la ligne (None si le Journal est absent ou en panne : une panne du Journal
    n'empêche jamais le geste, il est déjà fait)."""
    j = ETAT.get("journal")
    if j is None:
        return None
    try:
        return j.ecrire(quoi, phrase, origine, service, avant=avant, apres=apres, annulable=annulable, detail=detail)
    except Exception as exc:                                       # noqa: BLE001
        journal.warning("geste fait, mais non noté au Journal (%s)", maison.message_erreur(exc))
        return None


def _noter_sauvegarde(phrase: str, detail: str) -> None:
    _noter("sauvegarde", phrase, "automatique", "gramps", detail=detail)


def _libelle_reglage(cle: str) -> str:
    return REGLAGES_LIBELLES.get(cle, "Un réglage")


def _noter_reglages(avant: dict, apres: dict, debut: str = "Réglage modifié") -> None:
    """Écrit au Journal ce qui a changé : une ligne annulable pour les réglages ordinaires, une ligne qui ne garde AUCUNE
    valeur (et n'est pas annulable) pour les secrets (il n'y en a pas ici, mais la règle est commune)."""
    changes = [k for k in apres if apres[k] != avant.get(k)]
    ordinaires = [k for k in changes if k not in REGLAGES_SECRETS]
    secrets = [k for k in changes if k in REGLAGES_SECRETS]
    if ordinaires:
        noms = ", ".join(_libelle_reglage(k) for k in ordinaires)
        _noter("reglage", f"{debut} : {noms}", "ecran", avant={k: avant.get(k) for k in ordinaires},
               apres={k: apres[k] for k in ordinaires}, annulable=True)
    if secrets:
        noms = ", ".join(_libelle_reglage(k) for k in secrets)
        _noter("reglage-secret", f"{debut} : {noms}", "ecran")


def _defaire_reglage(avant, apres) -> None:
    """Annuleur du Journal : remet l'ancienne valeur seulement si la valeur actuelle est encore celle d'après (vérifié et
    écrit sous le même verrou). Permis en lecture seule : les réglages sont internes à l'appli (charte § 8)."""
    try:
        ETAT["reglages"].changer_si(apres or {}, avant or {})
    except maison.ValeurChangee as exc:
        raise historique.PlusAnnulable("Ce réglage a changé depuis : rien n'a été remis.") from exc


def _decrire_ligne(ligne) -> dict:
    """`le` et `phrase` d'une ligne du Journal : l'écran les renvoie à l'annulation (R1 : une ligne qui a changé n'est pas défaite)."""
    j = ETAT.get("journal")
    r = j.ligne(ligne) if j is not None and ligne else None
    return {"le": r["le"], "phrase": r["phrase"]} if r else {}


def _registre() -> Transactions:
    """Le registre des transactions (journal.sqlite), ouvert au démarrage ou, à défaut, au premier besoin."""
    if ETAT.get("registre") is None:
        ETAT["registre"] = Transactions(ETAT["cfg"].data / "journal.sqlite")
    return ETAT["registre"]


def _defaire_geste(avant, _apres) -> None:
    """Annuleur du Journal pour « geste » : défait le geste dans Gramps (Atelier.annuler : relit Gramps, renvoie à Gramps les
    transactions du geste en UN envoi, refusé en entier si un objet du geste a changé depuis), SEULEMENT si la ligne est encore celle
    du geste du registre (numéro ET empreinte). Un refus devient une phrase (PlusAnnulable) ; rien n'est alors touché."""
    numero = (avant or {}).get("geste")
    marque = (avant or {}).get("empreinte")
    if not isinstance(numero, int):
        raise historique.PlusAnnulable("Cette ligne ne peut plus être annulée.")
    g = gj.geste_leger(_registre(), numero)
    if g is None:
        raise historique.PlusAnnulable("Ce geste n'est plus connu de Racines : rien n'a été défait.")
    if marque != gj.empreinte(g):
        raise historique.PlusAnnulable("Cette ligne n'est plus celle d'un geste de Racines (l'historique a été restauré "
                                       "depuis) : rien n'est défait.")
    exiger_ecriture("Gramps")
    try:
        _atelier().annuler(numero)
    except (Refus, GesteEnLecture) as exc:
        raise historique.PlusAnnulable(str(exc)) from exc
    suite = _registre().suite(numero).get("carnet")
    if suite:                                  # 0.7.0 : la liaison posée dans carnet par « Ajouter à l'arbre » est retirée avec la fiche
        try:
            r = _carnet().retirer(suite["uid"], suite["ident"])
            if isinstance(r, dict) and r.get("retire") is False:
                _noter("liaison-restee", "Fiche retirée, mais carnet n'avait plus ce lien : rien retiré de son côté.", "ecran", "carnet")
        except Exception as exc:               # noqa: BLE001 — la fiche est retirée : le reste se dit sur une ligne à part
            _noter("liaison-restee", "Fiche retirée, mais carnet garde le lien d'un contact vers elle.", "ecran", "carnet",
                   detail=maison.message_erreur(exc))
        _oublier_lus()


def _defaire_liaison_carnet(avant, apres) -> None:
    """Annuleur de « Relier à une fiche… » (un contact de carnet relié à une fiche) : carnet est relu, et le lien n'est retiré que
    s'il est encore celui de la ligne."""
    uid, ident = (avant or {}).get("uid"), (avant or {}).get("ident")
    ident_avant = (avant or {}).get("ident_avant") or ""
    if not uid or not ident:
        raise historique.PlusAnnulable("Cette ligne ne peut plus être annulée.")
    exiger_ecriture("carnet")
    try:
        c = next((x for x in _carnet().contacts() if x.get("uid") == uid), None)
    except Exception as exc:                                       # noqa: BLE001
        raise historique.PlusAnnulable(f"carnet ne répond pas : rien n'a été retiré ({maison.message_erreur(exc)}).") from exc
    if c is None or c.get("arbre") != ident:
        raise historique.PlusAnnulable("Ce contact n'est plus relié à cette fiche : rien n'a été retiré.")
    r = _carnet().retirer(uid, ident)
    if isinstance(r, dict) and r.get("retire") is False:
        _oublier_lus()
        raise historique.PlusAnnulable("carnet n'avait plus ce lien : rien retiré.")
    if ident_avant:                                  # le contact était relié à une autre fiche : ce lien-là revient
        try:
            _carnet().lier(uid, ident_avant)
        except Exception as exc:                     # noqa: BLE001
            _oublier_lus()
            raise historique.PlusAnnulable("Lien retiré, mais carnet n'a pas pu remettre le précédent "
                                           f"({maison.message_erreur(exc)}).") from exc
    _oublier_lus()


# ================================================================ fiches « Connexion » (0.10.0, contrat 3)
# Une fiche par service extérieur : ce que l'appli y lit, ce qu'elle y écrit, la variable qui le relie, et un essai
# LÉGER (rien d'écrit, rien de payant, rien de réveillé). Le dossier de données n'est pas un service : sa ligne d'état est dans
# Réglages. Le socle n'a qu'un service : l'Anneau (annuaire et sauvegardes, pour « Restaurer »).
SERVICES = maison.Services(APPLI)
SERVICES.ajouter(
    "anneau", "L'Anneau", genre="maison", cible="anneau",
    lit="L'annuaire des adresses des applis et les sauvegardes de nuit des réglages, pour « Restaurer ».",
    ecrit="Rien.",
    regle=lambda: bool(maison.jeton_a_envoyer()), reglage="MAISON_JETON",
    essai=lambda: maison.essai_http(maison.adresse_anneau()),
)


def _essai_gramps():
    from .bascule import essais
    return essais.essai_gramps(_gramps())


def _derniere_ecriture_gramps():
    """Le moment du dernier geste écrit dans Gramps (registre des transactions), pour la fiche."""
    registre = ETAT.get("registre")
    return registre.dernier() if registre is not None else None


SERVICES.ajouter(
    "gramps", "Gramps Web", genre="exterieur", cible=None,
    lit="Tout l'arbre (personnes, familles, événements, lieux), à chaque écran ; la sauvegarde de nuit.",
    ecrit="Chaque geste de Racines (ajouter, modifier, relier, retirer, supprimer, Annuler), noté au Journal de Réglages.",
    regle=lambda: bool(os.environ.get("RACINES_GRAMPS_PASSWORD")),
    reglage="RACINES_GRAMPS_URL, RACINES_GRAMPS_UTILISATEUR, RACINES_GRAMPS_PASSWORD",
    essai=_essai_gramps, derniere_ecriture=_derniere_ecriture_gramps,
)


def _essai_carnet():
    return _carnet().essai()


SERVICES.ajouter(
    "carnet", "carnet", genre="maison", cible="carnet",
    lit="Les contacts (nom, dates, lien vers l'arbre et Immich), pour « À traiter ».",
    ecrit="La liaison d'un contact à une fiche de l'arbre ; une date tranchée (iCloud, par carnet).",
    regle=lambda: bool(os.environ.get("RACINES_CARNET_JETON")), reglage="RACINES_CARNET_URL, RACINES_CARNET_JETON",
    essai=_essai_carnet,
    reglages_lien=[("groupes_carnet", REGLAGES_LIBELLES["groupes_carnet"])],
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


@app.middleware("http")
async def _meme_origine_des_fiches(request: Request, appel):
    """0.11.0 : « Vérifier » d'une fiche (POST /api/maison/services/{id}/verifier) est une écriture comme les autres : le contrôle
    de même origine de la garde passe AVANT la route du socle (ajouté après `monter_services`, donc plus extérieur). L'Anneau
    appelle depuis son serveur : aucun en-tête de navigateur, donc rien à refuser."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith(maison.CHEMIN_SERVICES + "/"):
        try:
            _origine_permise(request)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return await appel(request)


# 0.8.0 (contrat 4) : nombres « À traiter » lus par l'Anneau ; le MÊME calcul que l'écran (_calcul_a_traiter)
TUILES_A_TRAITER = (("noms", "Noms à séparer"), ("genres", "Genre manquant"), ("liens", "Liens suggérés"), ("doublons", "Doublons probables"),
                    ("incoherences", "Incohérences"), ("desaccords", "Dates différentes de carnet"),
                    ("visages", "Visages hors de l'arbre"), ("contacts", "Contacts hors de l'arbre"),
                    (ID_TUILE_DONNEES, "Dossier de données"))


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


# ================================================================ Gramps (le moteur de la sauvegarde de nuit)

def _gramps_ou_rien():
    if not os.environ.get("RACINES_GRAMPS_PASSWORD"):
        return None
    from .bascule import __main__ as commande
    return commande.gramps()


# ================================================================ état du dossier de données et de l'écriture (0.11.0)

@app.get("/api/etat")
def etat():
    """Les lignes d'état de Réglages : le dossier de données accepte-t-il l'écriture ? l'appli est-elle en lecture seule ?
    la sauvegarde de nuit de Gramps (dernière faite et relue). Aucun nom de variable, aucun chemin."""
    cfg: Config = ETAT["cfg"]
    return {"donnees_ecriture": bool(ETAT.get("donnees_ecriture")), "lecture_seule": cfg.lecture_seule,
            "origine_lecture_seule": cfg.origine_lecture_seule, "sauvegarde": sauvegarde.derniere(cfg.data)}


@app.get("/api/changelog")
def changelog():
    """Les 10 dernières versions (Markdown brut, jamais d'HTML) : {"version", "versions": [{version, date, titre, texte}]}."""
    cfg: Config = ETAT["cfg"]
    return {"version": __version__, "versions": maison.lire_changelog(cfg.changelog or CHANGELOG, 10)}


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
        atelier = Atelier(_gramps(), _registre(), lecture_seule=cfg.lecture_seule, immich=_immich_ou_rien())
        # 0.11.0 : chaque geste qui écrit dans Gramps laisse une ligne au Journal commun (même transaction que sa clé de reprise)
        atelier.noter = lambda ident: gj.noter(ETAT.get("journal"), atelier.registre, ident)
        atelier.decrire = _decrire_ligne
        ETAT["atelier"] = atelier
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
    ecartees = _registre().ecartees()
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
    cle = str(corps.get("cle", ""))
    ligne = gj.noter_ecartee(ETAT.get("journal"), cle) if _registre().ecarter(cle) else None
    return {"ok": True, "ligne": ligne, **_decrire_ligne(ligne)}


@app.get("/api/a-traiter")
def a_traiter():
    """0.4.0 : ce qui reste à régler dans l'arbre, relu en direct (une ligne disparaît dès qu'elle est réglée).
    Écarter (« Non », « Laisser ainsi ») passe par /api/suggestions/ecarter, avec la clé de la ligne."""
    return _calcul_a_traiter()


def _calcul_a_traiter() -> dict:
    arbre = _arbre()
    ecartees = _registre().ecartees()
    noms = [x for x in arbre.noms_a_separer() if x["cle"] not in ecartees]
    # 0.12.0 : rien n'est deviné, le genre se choisit sur place ; « Je ne sais pas » range la personne à part (registre de
    # Racines, rien dans Gramps). Un genre posé ensuite la retire des deux listes.
    sans_genre = arbre.sans_genre()
    genres = [x for x in sans_genre if x["cle"] not in ecartees]
    genres_laisses = [x for x in sans_genre if x["cle"] in ecartees]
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
        groupes = set(ETAT["reglages"].publics().get("groupes_carnet") or [])     # 0.8.0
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
    # 0.11.0 : le dossier de données qui refuse l'écriture est une alerte (jamais acceptable), comptée comme le reste
    donnees = [] if ETAT.get("donnees_ecriture", True) else [{"cle": "donnees", "texte": "Le dossier de données refuse "
               "l'écriture : les gestes de Racines ne laisseraient plus de trace. Libère de la place ou rends le dossier à "
               "nouveau inscriptible, puis attends l'essai suivant (toutes les heures)."}]
    total = len(noms) + len(genres) + len(liens) + len(doublons) + len(incoherences) + len(desaccords) + len(donnees)
    return {"noms": noms, "genres": genres, "genres_laisses": genres_laisses, "liens": liens, "doublons": doublons, "incoherences": incoherences, "visages": visages,
            "contacts": contacts, "desaccords": desaccords, "donnees": donnees, "erreurs": erreurs, "total": total}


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
            "coches": ETAT["reglages"].publics().get("groupes_carnet") or []}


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
        _registre().poser_suite(r["geste"], {"carnet": {"uid": uid, "ident": ident}})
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
    uid, ident = str(corps.get("uid", "")), controles.id_carnet(arbre, h)
    _oublier_lus()
    try:                                       # 0.11.0 : carnet est lu AVANT, pour savoir ce que l'annulation devra remettre
        c = next((x for x in _carnet().contacts() if x.get("uid") == uid), None)
    except Exception as exc:                   # noqa: BLE001
        raise HTTPException(409, str(exc) or exc.__class__.__name__) from exc
    if c is None:
        raise HTTPException(404, "Contact inconnu de carnet : rien n'a été relié.")
    avant_ident = str(c.get("arbre") or "")
    if avant_ident == ident:                   # déjà relié à cette fiche : rien à écrire, rien à annuler
        return {"ok": True, "ligne": None, "deja": True}
    try:
        _carnet().lier(uid, ident)
    except Exception as exc:                   # noqa: BLE001
        raise HTTPException(409, str(exc)) from exc
    _oublier_lus()
    donnees = {"uid": uid, "ident": ident, "ident_avant": avant_ident}
    ligne = _noter("liaison", f"Contact de carnet relié à la fiche « {arbre.nom(h)} »."
                   + (" (il l'était à une autre fiche)" if avant_ident else ""), "ecran", "carnet",
                   avant=donnees, apres={"uid": uid, "ident": ident}, annulable=True)
    return {"ok": True, "ligne": ligne, **_decrire_ligne(ligne)}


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
    ligne = _noter("date-carnet", f"Date « {d['champ']} » écrite dans carnet (celle de l'arbre est gardée).", "ecran", "carnet",
                   detail="La date a été écrite dans les contacts (iCloud) par carnet : Racines ne peut pas la remettre.")
    return {"ok": True, "carnet": r, "ligne": ligne}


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
    ecartees = _registre().ecartees()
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
    h = ETAT["reglages"].publics().get("personne_depart", "")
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
    vue["depart"] = ETAT["reglages"].publics().get("personne_depart", "")
    vue["nom"] = arbre.nom(h)
    return vue


@app.get("/api/lieux")
def lieux():
    arbre = _arbre()
    return {"lieux": sorted({arbre.nom_lieu(h) for h in arbre.lieux} - {""}, key=sans_accents)}


# ================================================================ réglages (0.6.0)
# Réglages internes de l'appli : les changer ou les restaurer est permis même en lecture seule
# (la lecture seule ne protège que les services extérieurs).

@app.get("/api/reglages")
def lire_reglages():
    # 0.11.0 : `noms` : la table des libellés, la même que celle du Journal ; aucun réglage n'est secret (REGLAGES_SECRETS)
    return {"reglages": ETAT["reglages"].vue(), "noms": REGLAGES_LIBELLES}


@app.put("/api/reglages")
def changer_reglages(corps=Body(...)):
    if not isinstance(corps, dict):
        raise HTTPException(400, "Réglages attendus sous la forme {clé: valeur}.")
    reglages = ETAT["reglages"]
    try:
        avant, apres = reglages.changer_avec_avant(corps)
    except maison.ValeurRefusee as exc:
        return JSONResponse({"detail": f"Valeur refusée : {exc}.", "champ": exc.champ}, status_code=400)
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, f"Valeur refusée : {exc}.") from exc
    _noter_reglages(avant, apres)
    return {"reglages": reglages.vue()}


# ================================================================ demandé par carnet (0.13.0)
# carnet ne touche jamais à Gramps : il demande à Racines, qui écrit, note au Journal et sait annuler. Jeton DÉDIÉ
# RACINES_CARNET_JETON (déjà partagé par les deux applis) : le jeton commun n'ouvre pas l'écriture de l'arbre.

def _porte_carnet(request: Request) -> None:
    jeton = os.environ.get("RACINES_CARNET_JETON", "").strip()
    if not jeton:
        raise HTTPException(404, "Not Found")                 # jeton vide : porte fermée
    if not maison.jeton_valide(maison.jeton_propose(request.headers), (jeton,)):
        raise HTTPException(401, "Jeton de carnet manquant ou invalide.")
    exiger_ecriture("Gramps")


def _poignee_de(arbre: Arbre, ident) -> str:
    """Identifiant que carnet connaît → poignée Gramps (fiches fusionnées comprises)."""
    from .arbre import controles
    h = controles.index_carnet(arbre).get(str(ident or ""))
    if not h:
        raise HTTPException(409, "Cette personne n'est plus dans l'arbre.")
    return h


@app.post("/externe/carnet/nom")
def externe_carnet_nom(request: Request, corps: dict = Body(...)):
    """{personne, attendu, prenoms, nom} → {ok, ecrit}."""
    _porte_carnet(request)
    h = _poignee_de(_arbre(), corps.get("personne"))
    r = _atelier().nom_depuis_carnet(h, str(corps.get("attendu") or ""), str(corps.get("prenoms") or ""), str(corps.get("nom") or ""))
    return {"ok": True, "ecrit": r["geste"] is not None}


@app.post("/externe/carnet/mariage")
def externe_carnet_mariage(request: Request, corps: dict = Body(...)):
    """{a, b, date} → {ok, ecrit}. Seulement pour un couple sans date dans l'arbre."""
    _porte_carnet(request)
    arbre = _arbre()
    r = _atelier().mariage_depuis_carnet(_poignee_de(arbre, corps.get("a")), _poignee_de(arbre, corps.get("b")),
                                         str(corps.get("date") or ""))
    return {"ok": True, "ecrit": r["geste"] is not None}


# ================================================================ sauvegarde (contrat de sauvegarde 1)

@app.get("/externe/sauvegarde")
def externe_sauvegarde(request: Request):
    """Lue chaque nuit par l'Anneau, avec le jeton commun. Réglages publics et version seulement."""
    acceptes = maison.jetons()
    if not acceptes:
        raise HTTPException(404, "Not Found")                 # MAISON_JETON vide : porte fermée
    if not maison.jeton_valide(maison.jeton_propose(request.headers), acceptes):
        raise HTTPException(401, "Jeton commun manquant ou invalide.")
    return maison.sauvegarde(APPLI, __version__, ETAT["reglages"].publics(), exclus=EXCLUS_SAUVEGARDE)


def _demander_anneau(le: str = "") -> dict:
    """Demande à l'Anneau ; ses pannes deviennent des messages clairs (404 rien à restaurer, 503 injoignable)."""
    if le:
        try:
            if not JOUR.match(le):
                raise ValueError(le)
            date.fromisoformat(le)                                # « 2026-13-45 » a la bonne forme mais n'est pas une date
        except ValueError as exc:
            raise HTTPException(400, "Date attendue sous la forme AAAA-MM-JJ.") from exc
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
            "differences": maison.differences(ETAT["reglages"].publics(), sauve["reglages"], EXCLUS_SAUVEGARDE)}


@app.post("/api/restaurer")
def restaurer(corps: dict = Body(...)):
    le = str(corps.get("le", ""))
    if not le:
        raise HTTPException(400, "Choisis la date de la sauvegarde à restaurer.")
    sauve = _demander_anneau(le)
    reglages = ETAT["reglages"]
    avant: dict = {}                           # valeurs d'avant, prises sous le verrou à chaque changement
    appliques, ignores = [], []
    for d in maison.differences(reglages.publics(), sauve["reglages"], EXCLUS_SAUVEGARDE):
        try:
            d_avant, _ = reglages.changer_avec_avant({d["cle"]: d["sauve"]})
            avant.setdefault(d["cle"], d_avant[d["cle"]])
            appliques.append(d["cle"])
        except (TypeError, ValueError):
            ignores.append(d["cle"])          # valeur d'une ancienne version qui n'a plus le bon type
    journal.warning("réglages restaurés depuis la sauvegarde du %s : %s", le, ", ".join(appliques) or "aucun")
    if appliques:
        apres_tout = reglages.tout()
        _noter_reglages(avant, {k: apres_tout[k] for k in appliques},
                        f"Réglages restaurés depuis la sauvegarde du {historique.date_courte(le)}")
    return {"le": le, "appliques": appliques, "ignores": ignores, "reglages": reglages.vue()}


# ================================================================ Journal commun (0.11.0)
# AVANT la route qui sert l'interface (adresse fourre-tout), APRÈS la garde et la lecture seule.
historique.monter(app, lambda r: "sessions" in ETAT and ETAT["sessions"].connecte(r.cookies), exiger_ecriture)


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
