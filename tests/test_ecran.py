"""Tests d'écran (0.1.0) : Racines dans un vrai navigateur, sur PC, iPhone et petit téléphone (360 px).

À chaque écran : aucune erreur de page, aucune erreur ni avertissement dans la console, aucun débordement horizontal.
L'essai de bascule affiché est fabriqué depuis l'arbre INVENTÉ des faux services (aucune personne réelle).
Sautés si Playwright ou l'interface compilée manquent (la CI les installe : voir .github/workflows/tests.yml).
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest

pw = pytest.importorskip("playwright.sync_api")
STATIQUE = Path(__file__).resolve().parents[1] / "app" / "static"
pytestmark = pytest.mark.skipif(not (STATIQUE / "index.html").exists(),
                                reason="interface non compilée (cd frontend && npx vite build)")

MDP = "mot-de-passe-ecran"
TAILLES = {"pc": {"width": 1366, "height": 900}, "iphone": {"width": 390, "height": 844},
           "petit": {"width": 360, "height": 740}}


@pytest.fixture(scope="module")
def donnees(tmp_path_factory):
    return tmp_path_factory.mktemp("ecran")


@pytest.fixture(scope="module")
def adresse(donnees):
    import uvicorn

    from app import main
    from app.config import Config
    main.ETAT.clear()
    main.ETAT["cfg"] = Config(password=MDP, data=donnees, static=STATIQUE, attente_connexion=False)
    main.ETAT["lire_anneau"] = lambda adresse, jeton: {"dates": []}
    # Tranche 2 : un faux Gramps (arbre inventé) derrière les écrans Personnes et Fiche
    from app.bascule.gramps import Gramps
    from tests.faux_gramps import GrampsMemoire, arbre_depart
    memoire = GrampsMemoire()
    memoire.semer(arbre_depart())
    main.ETAT["fabrique_gramps"] = lambda: Gramps("http://gramps", "racines", "x",
                                                  transport=httpx.MockTransport(memoire))
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    serveur = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=serveur.run, daemon=True).start()
    for _ in range(200):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    serveur.should_exit = True
    main.ETAT.clear()


@pytest.fixture(scope="module")
def navigateur():
    with pw.sync_playwright() as p:
        chrome = os.environ.get("CHROME") or shutil.which("google-chrome")
        b = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"]) if chrome else p.chromium.launch()
        yield b
        b.close()


def ouvrir(navigateur, adresse, taille, page_hash="bascule", tolere=()):
    page = navigateur.new_page(viewport=TAILLES[taille])
    erreurs = []
    page.on("pageerror", lambda e: erreurs.append(f"exception : {e}"))

    def console(m):
        if m.type in ("error", "warning") and not any(t in m.text for t in tolere):
            erreurs.append(f"console {m.type} : {m.text}")
    page.on("console", console)
    page.goto(adresse + "/#/" + page_hash)
    page.fill("#mot-de-passe", MDP)
    page.click("button[type=submit]")
    page.get_by_role("heading", level=1).wait_for()
    return page, erreurs


def sans_debordement(page):
    assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")


@pytest.mark.parametrize("taille", TAILLES)
def test_bascule_pas_commencee(navigateur, adresse, donnees, taille):
    shutil.rmtree(donnees / "bascule", ignore_errors=True)
    page, erreurs = ouvrir(navigateur, adresse, taille)
    page.get_by_text("La bascule n'a pas encore commencé.").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
def test_bascule_essai_affiche(navigateur, adresse, donnees, taille):
    from app.bascule.__main__ import resume_essai
    from app.bascule.treemich import Treemich
    from tests.faux_services import FauxTreemich
    inst = Treemich("http://t", "a@b", "x", transport=httpx.MockTransport(FauxTreemich())).instantane()
    (donnees / "bascule").mkdir(exist_ok=True)
    (donnees / "bascule" / "treemich-20261212-170000.json").write_text(json.dumps(inst))
    (donnees / "bascule" / "essai.json").write_text(json.dumps(resume_essai(inst, "treemich-20261212-170000.json")))
    page, erreurs = ouvrir(navigateur, adresse, taille)
    page.get_by_text("Essai à blanc (rien écrit)").wait_for()
    page.get_by_text("Équivalent", exact=True).wait_for()
    page.get_by_role("region", name="À vérifier").wait_for()
    page.get_by_role("region", name="Non repris").wait_for()
    page.get_by_role("region", name="Champs pas encore traduits").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
def test_liste_de_plus_de_5_lignes_repliee_au_depart(navigateur, adresse, donnees, taille):
    """0.10.0 : une liste de plus de 5 éléments est repliée au départ, s'ouvre au clic, se referme, et l'appli n'en garde aucune
    mémoire ; une liste d'écarts (« à corriger ») reste ouverte."""
    from app.bascule.__main__ import resume_essai
    from app.bascule.treemich import Treemich
    from tests.faux_services import FauxTreemich
    inst = Treemich("http://t", "a@b", "x", transport=httpx.MockTransport(FauxTreemich())).instantane()
    (donnees / "bascule").mkdir(exist_ok=True)
    fichier = donnees / "bascule" / "essai.json"
    avant = fichier.read_text() if fichier.exists() else None
    essai = resume_essai(inst, "treemich-20261212-170000.json")
    essai["a_verifier"] = [f"Ligne à vérifier {i}" for i in range(1, 8)]
    fichier.write_text(json.dumps(essai))
    try:
        page, erreurs = ouvrir(navigateur, adresse, taille)
        region = page.get_by_role("region", name="À vérifier")
        region.wait_for()
        liste = region.locator("details[data-repliable]")
        assert int(liste.locator("summary [aria-label$='éléments']").inner_text()) == 7
        assert not liste.evaluate("(d) => d.open")                                # plus de 5 : repliée au départ
        assert not region.get_by_text("Ligne à vérifier 1").is_visible()
        liste.locator("summary").click()
        assert liste.evaluate("(d) => d.open")
        region.get_by_text("Ligne à vérifier 1").wait_for(state="visible")
        sans_debordement(page)
        liste.locator("summary").click()
        assert not liste.evaluate("(d) => d.open")
        liste.locator("summary").click()                                           # rouverte, puis rechargement : aucune mémoire
        page.reload()
        region.wait_for()
        assert not region.locator("details[data-repliable]").evaluate("(d) => d.open")
        assert erreurs == []
        page.close()
    finally:
        if avant is None:
            fichier.unlink()
        else:
            fichier.write_text(avant)


@pytest.mark.parametrize("taille", TAILLES)
def test_bascule_sauvegarde_affichee(navigateur, adresse, donnees, taille):
    (donnees / "sauvegardes").mkdir(exist_ok=True)
    (donnees / "sauvegardes" / "derniere.json").write_text(json.dumps({
        "le": "2026-12-13T01:30:00+00:00", "fichier": "gramps-20261213-023000.gramps", "taille": 51234,
        "gardes": 3, "retires": [], "comparaison": {"equivalent": False, "ecarts": ["Lien parent → enfant absent de "
                                                    "la sauvegarde : t-un-identifiant-tres-long-sans-espace-aucun"],
                                                    "comptes": {}}}))
    page, erreurs = ouvrir(navigateur, adresse, taille)
    page.get_by_role("region", name="Sauvegarde de Gramps").wait_for()
    page.get_by_text("1 écart(s)").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
@pytest.mark.parametrize("ecran", ["reglages", "connexion"])
def test_autres_ecrans(navigateur, adresse, taille, ecran):
    page, erreurs = ouvrir(navigateur, adresse, taille, ecran, tolere=("Failed to load resource",))
    page.wait_for_timeout(300)
    sans_debordement(page)
    assert erreurs == []
    page.close()


# ------------------------------------------------------------------ tranche 2 : Personnes et Fiche
@pytest.mark.parametrize("taille", TAILLES)
def test_personnes_recherche_et_ajout(navigateur, adresse, taille):
    page, erreurs = ouvrir(navigateur, adresse, taille, "personnes")
    page.get_by_role("region", name="Modifiées récemment").wait_for()
    page.get_by_placeholder("Rechercher : prénom, nom, surnom, année…").fill("bouleau")
    page.get_by_text("2 trouvées").wait_for()
    page.get_by_role("button", name="Ajouter une personne").click()
    page.get_by_role("form", name="Nouvelle personne").wait_for()
    page.get_by_label("Naissance", exact=True).fill("vers 1920")
    page.get_by_text("Compris : vers 1920").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
def test_fiche_liens_ajout_et_suppression(navigateur, adresse, taille):
    page, erreurs = ouvrir(navigateur, adresse, taille, "personne/pa")
    page.get_by_role("heading", name="Armand ORME").wait_for()
    page.get_by_role("link", name="Camille ORME").first.wait_for()
    page.get_by_role("button", name="Supprimer…").click()
    page.get_by_text("Pour confirmer, tape « Armand ORME »").wait_for()
    page.get_by_role("button", name="Garder").click()
    page.get_by_role("button", name="Modifier la fiche").click()
    page.get_by_role("button", name="Mariage").click()
    page.get_by_label("Lieu du mariage").wait_for()
    page.get_by_role("button", name="enfant", exact=True).click()
    page.get_by_role("group", name="Nouvel enfant").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
def test_090_brouillon_enregistre_d_un_coup_puis_annule(navigateur, adresse, taille):
    """0.9.0 : conjoint + enfant (avec le conjoint du brouillon) + parent, écrits d'un coup ; un seul Annuler."""
    from app import main
    page, erreurs = ouvrir(navigateur, adresse, taille, "personne/po")
    page.get_by_role("heading", name="Olga CYPRÈS").wait_for()
    page.get_by_role("button", name="Modifier la fiche").click()
    page.get_by_role("button", name="conjoint", exact=True).click()
    conjoint = page.get_by_role("group", name="Nouveau conjoint")
    conjoint.get_by_label("Prénoms", exact=True).fill("Basile")
    conjoint.get_by_label("Nom", exact=True).fill("IF")
    page.get_by_role("button", name="enfant", exact=True).click()
    enfant = page.get_by_role("group", name="Nouvel enfant")
    assert enfant.get_by_label("Nom", exact=True).input_value() == "CYPRÈS"          # nom de la fiche pré-rempli
    enfant.get_by_label("Prénoms", exact=True).fill("Jade")
    enfant.get_by_label("Nom", exact=True).fill("IF")
    enfant.get_by_label("Naissance").fill("2001")
    enfant.get_by_text("Compris : 2001").wait_for()
    assert "avec Basile IF" in enfant.get_by_label("Avec qui ?").evaluate("e => e.selectedOptions[0].text")
    page.get_by_role("button", name="parent", exact=True).click()
    page.get_by_role("group", name="Nouveau parent").get_by_label("Prénoms", exact=True).fill("René")
    page.get_by_text("3 changements").wait_for()
    sans_debordement(page)
    avant = len(main._atelier().journal.liste())
    page.get_by_role("region", name="Enregistrer la fiche").get_by_role("button", name="Enregistrer").click()
    page.get_by_text("Jade IF", exact=True).wait_for()
    page.get_by_text("Basile IF", exact=True).wait_for()
    page.get_by_text("René", exact=True).wait_for()
    assert len(main._atelier().journal.liste()) == avant + 1
    page.get_by_role("status").get_by_role("button", name="Annuler").click()
    page.get_by_text("Annulé : Fiche de Olga CYPRÈS").wait_for()
    page.get_by_text("Jade IF", exact=True).wait_for(state="detached")
    assert erreurs == []
    page.close()


def test_090_refus_garde_le_brouillon_et_quitter_demande(navigateur, adresse):
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "personne/po")
    page.get_by_role("heading", name="Olga CYPRÈS").wait_for()
    page.get_by_role("button", name="Modifier la fiche").click()
    page.get_by_role("button", name="frère ou sœur").click()
    ligne = page.get_by_role("group", name="Nouveau frère ou nouvelle sœur")
    ligne.get_by_label("Prénoms", exact=True).fill("Paul")
    ligne.get_by_label("Naissance").fill("printemps 1970")
    page.get_by_role("region", name="Enregistrer la fiche").get_by_role("button", name="Enregistrer").click()
    page.get_by_text("le brouillon est gardé").wait_for()
    assert ligne.get_by_label("Prénoms", exact=True).input_value() == "Paul"
    page.once("dialog", lambda d: d.dismiss())                         # « Abandonner ? » → Non : on reste
    page.get_by_role("link", name="← Personnes").click()
    page.wait_for_timeout(300)
    assert "personne/po" in page.url and ligne.get_by_label("Prénoms", exact=True).input_value() == "Paul"
    page.once("dialog", lambda d: d.accept())                          # → Oui : on part, rien n'est écrit
    page.get_by_role("link", name="← Personnes").click()
    page.get_by_role("region", name="Modifiées récemment").wait_for()
    assert all("409" in e for e in erreurs)                           # le refus attendu, rien d'autre
    page.close()


def test_geste_puis_annuler_depuis_le_bandeau(navigateur, adresse):
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "personne/ph")
    page.get_by_role("heading", name="Hugo FRÊNE").wait_for()
    page.get_by_role("button", name="Modifier la fiche").click()
    page.get_by_role("button", name="parent", exact=True).click()
    ligne = page.get_by_role("group", name="Nouveau parent")
    ligne.get_by_role("tab", name="Déjà dans l'arbre").click()
    ligne.get_by_placeholder("Prénom, nom, année…").fill("olga")
    ligne.get_by_role("button", name="Olga CYPRÈS").click()
    page.get_by_role("region", name="Enregistrer la fiche").get_by_role("button", name="Enregistrer").click()
    page.get_by_text("Olga CYPRÈS", exact=True).wait_for()
    page.get_by_role("status").get_by_role("button", name="Annuler").click()
    page.get_by_text("Annulé : Fiche de Hugo FRÊNE").wait_for()
    page.get_by_text("Olga CYPRÈS", exact=True).wait_for(state="detached")
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_032_suggestion_et_demi_freres(navigateur, adresse):
    from app import main
    a = main._atelier()
    a.lier("ph", "parent", cible="pa", famille="nouvelle")
    a.delier("pa", "conjoint", "pb")
    a.lier("pa", "conjoint", cible="po")
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "personne/po")
    page.get_by_role("region", name="Suggestions").wait_for()
    page.get_by_role("button", name="Oui, relier").click()
    page.get_by_role("region", name="Suggestions").wait_for(state="detached")
    page.goto(adresse + "/#/personne/ph")
    page.get_by_text("demi-sœur par Armand ORME").first.wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
def test_040_a_traiter(navigateur, adresse, taille):
    from app import main
    memoire = main._atelier().g.client._transport.handler       # le faux Gramps de l'écran
    if not any(not (p.get("primary_name") or {}).get("surname_list") for p in memoire.objets["Person"].values()):
        memoire.modifier_a_cote("Person", "pd", primary_name={"_class": "Name", "first_name": "Denis Gaspard Orme",
                                                               "nick": "", "surname_list": []})
    page, erreurs = ouvrir(navigateur, adresse, taille, "a-traiter")
    page.get_by_role("region", name="Noms à séparer").wait_for()
    page.get_by_role("button", name="Laisser ainsi").first.wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_050_doublon_fusionne_depuis_a_traiter(navigateur, adresse):
    from app import main
    main._atelier().creer({"prenoms": "Olga", "nom": "cyprès"})
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "a-traiter")
    page.get_by_role("region", name="Doublons probables").wait_for()
    page.get_by_role("button", name="Garder plutôt l'autre").first.click()
    page.get_by_role("button", name="Fusionner…").first.click()
    page.get_by_role("group", name="Confirmer la fusion").get_by_role("button", name="Fusionner").click()
    page.get_by_text("Fusion de").first.wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_052_bouton_demi_frere(navigateur, adresse):
    from app import main
    a = main._atelier()
    r = a.creer({"prenoms": "Lise", "nom": "TEST", "genre": 0})
    a.lier(r["poignee"], "parent", cible="pg", famille="nouvelle")
    a.lier("pa", "frere", cible=r["poignee"], famille="nouvelle")
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "personne/pa")
    page.get_by_text("sans parent commun écrit").first.wait_for()
    page.get_by_role("button", name="Demi-sœur par Gaëlle FRÊNE").click()
    page.get_by_text("demi-sœur par Gaëlle FRÊNE").first.wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


# ------------------------------------------------------------------ 0.6.0 : arbre 2D
VIGNETTES = ("Failed to load resource",)      # vignette Immich absente du faux service : 404 voulu


@pytest.mark.parametrize("taille", TAILLES)
def test_060_arbre_centre_et_recentrer(navigateur, adresse, taille):
    page, erreurs = ouvrir(navigateur, adresse, taille, "arbre/pa", tolere=VIGNETTES)
    page.get_by_role("region", name="Arbre").wait_for()
    page.get_by_role("button", name="Camille ORME").first.click()
    page.get_by_role("heading", name="Camille ORME").wait_for()
    page.get_by_role("button", name="Armand ORME").first.wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_060_arbre_choisir_le_depart(navigateur, adresse):
    from app import main
    main.ETAT["reglages"].changer({"personne_depart": ""})
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "arbre", tolere=VIGNETTES)
    page.get_by_text("Choisis la personne au centre de l'arbre.").wait_for()
    page.get_by_placeholder("Aller à une personne…").fill("olga")
    page.get_by_role("button", name="Olga").first.click()
    page.get_by_role("heading", name="Olga", exact=False).wait_for()
    depart = main.ETAT["reglages"].tout()["personne_depart"]
    assert main._arbre().nom(depart).lower().startswith("olga")
    assert erreurs == []
    page.close()


def test_060_appui_long_puis_toucher_relie(navigateur, adresse):
    from app import main
    a = main._atelier()
    r = a.creer({"prenoms": "Tom", "nom": "ESSAI"})
    a.lier("pa", "conjoint", cible=r["poignee"])                 # Tom visible sur la ligne d'Armand
    page, erreurs = ouvrir(navigateur, adresse, "pc", "arbre/pa", tolere=VIGNETTES)
    tom = page.get_by_role("button", name="Tom ESSAI").first
    tom.wait_for()
    tom.scroll_into_view_if_needed()          # la ligne d'Armand déborde du cadre quand d'autres tests l'ont remplie
    boite = tom.bounding_box()
    page.mouse.move(boite["x"] + 20, boite["y"] + 20)
    page.mouse.down()
    page.wait_for_timeout(800)
    page.mouse.up()
    page.get_by_text("Touche la personne à relier à").wait_for()
    page.get_by_role("button", name="Camille ORME").first.click()
    page.get_by_role("region", name="Relier").get_by_role("button", name="son enfant").click()
    page.get_by_role("region", name="Relier").wait_for(state="detached")
    from tests.test_gestes import noms
    assert "Tom ESSAI" in noms(main._arbre().fiche("pc")["parents"])
    assert erreurs == []
    page.close()


def test_080_ouvert_sur_une_tuile(navigateur, adresse):
    """0.8.0 (contrat 4) : l'Anneau ouvre « #/a-traiter?tuile=doublons » : l'écran À traiter, sur la tuile."""
    from app import main
    main._atelier().creer({"prenoms": "Olga", "nom": "cyprès"})
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "a-traiter?tuile=doublons")
    page.get_by_role("region", name="Doublons probables").wait_for()
    page.locator("#doublons.tuile-visee").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_081_groupes_de_carnet_dans_reglages(navigateur, adresse):
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "reglages", tolere=("409",))
    page.get_by_text("Groupes de carnet dans « À traiter »").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()
