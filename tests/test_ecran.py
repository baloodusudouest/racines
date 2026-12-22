"""Tests d'écran (0.1.0) : Racines dans un vrai navigateur, sur PC, iPhone et petit téléphone (360 px).

À chaque écran : aucune erreur de page, aucune erreur ni avertissement dans la console, aucun débordement horizontal.
L'arbre affiché est INVENTÉ (faux Gramps, aucune personne réelle). 0.11.0 : l'écran Bascule n'existe plus ; menu, À traiter, Réglages,
Connexion, version et journal des versions sont éprouvés sur PC, iPhone et petit téléphone.
Sautés si Playwright ou l'interface compilée manquent (la CI les installe : voir .github/workflows/tests.yml).
"""
from __future__ import annotations

import json
import os
import re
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


def ouvrir(navigateur, adresse, taille, page_hash="arbre", tolere=()):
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
def test_menu_dans_l_ordre_et_sans_bascule(navigateur, adresse, taille):
    """0.11.0 : À traiter en premier, puis Arbre et Personnes, puis Connexion et Réglages en dernier ; plus de Bascule."""
    page, erreurs = ouvrir(navigateur, adresse, taille, "arbre", tolere=VIGNETTES)
    noms = page.evaluate("""() => [...document.querySelectorAll('nav[aria-label=Sections] a')]
        .map((a) => a.getAttribute('aria-label') || a.textContent.trim().replace(/\\s+/g, ' '))""")
    assert [re.sub(r",? ?\d+$", "", n) for n in noms] == ["À traiter", "Arbre", "Personnes", "Connexion", "Réglages"]
    assert "Bascule" not in " ".join(noms)
    if taille == "pc":
        assert page.locator("nav[aria-label=Sections] img[src='/icone.svg']").count() == 1
        assert "Racines" in page.locator("nav[aria-label=Sections]").inner_text()
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_l_appli_s_ouvre_sur_l_arbre(navigateur, adresse):
    from app import main
    main.ETAT["reglages"].changer({"personne_depart": ""})
    page, erreurs = ouvrir(navigateur, adresse, "pc", "", tolere=VIGNETTES)
    page.get_by_text("Choisis la personne au centre de l'arbre.").wait_for()
    page.close()


def test_une_adresse_inconnue_revient_a_l_arbre(navigateur, adresse):
    page, erreurs = ouvrir(navigateur, adresse, "pc", "bascule")
    page.wait_for_function("location.hash === '#/arbre'")
    page.close()


def test_le_rail_montre_le_meme_nombre_que_l_anneau(navigateur, adresse):
    from app import main
    memoire = main._atelier().g.client._transport.handler
    if not any(not (p.get("primary_name") or {}).get("surname_list") for p in memoire.objets["Person"].values()):
        memoire.modifier_a_cote("Person", "pd", primary_name={"_class": "Name", "first_name": "Denis Gaspard Orme",
                                                               "nick": "", "surname_list": []})
    page, erreurs = ouvrir(navigateur, adresse, "pc", "arbre", tolere=VIGNETTES)
    compteur = page.locator("nav[aria-label=Sections] [data-compteur]")
    compteur.wait_for()
    total = page.evaluate("fetch('/api/maison/a-traiter').then((r) => r.json()).then((j) => j.total)")      # le calcul de l'Anneau
    assert int(compteur.inner_text()) == total > 0
    page.close()


@pytest.mark.parametrize("taille", ["pc", "iphone"])
def test_version_en_bas_du_rail_ou_de_reglages_puis_changelog(navigateur, adresse, taille):
    from app import __version__
    page, erreurs = ouvrir(navigateur, adresse, taille, "reglages" if taille == "iphone" else "arbre", tolere=VIGNETTES)
    bouton = page.get_by_role("button", name=f"Nouveautés de la version {__version__}")
    bouton.last.wait_for() if taille == "iphone" else bouton.first.wait_for()
    (bouton.last if taille == "iphone" else bouton.first).click()
    dialogue = page.get_by_role("dialog")
    dialogue.get_by_role("heading", name=f"Nouveautés · {__version__}").wait_for()
    dialogue.get_by_text("charte commune 0.17.0").first.wait_for()
    corps = dialogue.inner_text()
    assert not re.search(r"\b20\d\d-\d\d-\d\d\b", corps) and "<script" not in corps      # dates communes, jamais de HTML
    page.keyboard.press("Escape")
    dialogue.wait_for(state="detached")
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
def test_reglages_par_blocs_et_lignes_d_etat(navigateur, adresse, donnees, taille):
    """0.11.0 : Restaurer, Journal, lignes d'état (dont la sauvegarde de Gramps), version, déconnexion ; aucun bloc « Dossier de
    données » ni bouton témoin ; aucun nom de variable ni date machine."""
    (donnees / "sauvegardes").mkdir(exist_ok=True)
    (donnees / "sauvegardes" / "derniere.json").write_text(json.dumps({
        "le": "2026-12-13T01:30:00+00:00", "fichier": "gramps-20261213-023000.gramps", "taille": 51234,
        "gardes": 3, "retires": [], "comparaison": {"equivalent": False, "ecarts": ["Lien parent absent"], "comptes": {}}}))
    page, erreurs = ouvrir(navigateur, adresse, taille, "reglages", tolere=VIGNETTES)
    # attendre que les blocs soient lus (le CI lisait les titres avant la fin du chargement)
    page.locator("main h2", has_text="Restaurer les réglages").first.wait_for()
    page.locator("main h2", has_text="État").first.wait_for()
    titres = [t.strip() for t in page.locator("main h2").all_inner_texts()]
    assert titres.index("Restaurer les réglages") < titres.index("Journal") < titres.index("État")
    assert "Dossier de données" not in titres
    page.get_by_text("Sauvegarde de Gramps", exact=True).wait_for()
    page.get_by_text("1 écart(s) à la relecture").wait_for()
    texte = page.locator("main").inner_text()
    assert "témoin" not in texte.lower() and "RACINES_" not in texte and "MAISON_" not in texte
    assert not re.search(r"\b20\d\d-\d\d-\d\d(T|\b)", texte) and "gramps-2026" not in texte
    page.get_by_role("button", name="Se déconnecter").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_connexion_une_fiche_par_service_sans_treemich(navigateur, adresse):
    page, erreurs = ouvrir(navigateur, adresse, "pc", "connexion", tolere=("Failed to load resource", "409"))
    for nom in ("L'Anneau", "Gramps Web", "carnet", "Immich"):
        page.locator("[id^=tuile-]").filter(has_text=nom).first.wait_for()
    assert page.locator("[id^=tuile-]").count() == 4
    assert "Treemich" not in page.locator("main").inner_text()
    page.locator("#tuile-carnet").click()
    page.get_by_role("form", name="Réglage : carnet").wait_for()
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
    page.get_by_role("button", name="Supprimer", exact=True).wait_for()          # appui maintenu (BoutonMaintenu), plus de nom à retaper
    assert page.get_by_label("Pour confirmer").count() == 0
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
    avant = len(main._atelier().registre.liste())
    page.get_by_role("region", name="Enregistrer la fiche").get_by_role("button", name="Enregistrer").click()
    page.get_by_text("Jade IF", exact=True).wait_for()
    page.get_by_text("Basile IF", exact=True).wait_for()
    page.get_by_text("René", exact=True).wait_for()
    assert len(main._atelier().registre.liste()) == avant + 1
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
    page.on("dialog", lambda d: erreurs.append("fenêtre du navigateur : " + d.message))    # 0.11.0 : plus de confirm()
    page.get_by_role("link", name="← Personnes").click()                 # « Abandonner ? » dans la page → Rester : on reste
    question = page.get_by_role("alertdialog", name="Changements non enregistrés")
    question.wait_for()
    question.get_by_role("button", name="Rester").click()
    question.wait_for(state="detached")
    assert "personne/po" in page.url and ligne.get_by_label("Prénoms", exact=True).input_value() == "Paul"
    page.get_by_role("link", name="← Personnes").click()                 # → Abandonner : on part, rien n'est écrit
    page.get_by_role("alertdialog", name="Changements non enregistrés").get_by_role("button", name="Abandonner").click()
    page.get_by_role("region", name="Modifiées récemment").wait_for()
    assert all("409" in e for e in erreurs)                           # le refus attendu, rien d'autre
    page.close()


def test_geste_puis_annuler_depuis_le_bandeau(navigateur, adresse):
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "personne/ph")
    page.get_by_role("heading", name="Hugo FRÊNE").wait_for()
    page.get_by_role("button", name="Modifier la fiche").click()
    page.get_by_role("button", name="parent", exact=True).click()
    ligne = page.get_by_role("group", name="Nouveau parent")
    ligne.get_by_role("button", name="Déjà dans l'arbre").click()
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
    page.locator("#noms").wait_for()
    page.locator("#noms").click()
    page.get_by_role("region", name="Noms à séparer").wait_for()
    page.get_by_role("button", name="Laisser ainsi").first.wait_for()
    assert page.locator("#visages").count() == 0 or int(page.locator("#visages .chiffre").inner_text()) > 0     # une tuile à 0 n'est pas affichée
    assert page.locator("main").get_by_text("Rien à traiter.").count() == 0
    sans_debordement(page)
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
def test_012_genre_manquant_choisi_sur_place(navigateur, adresse, taille):
    from app import main
    r = main._atelier().creer({"prenoms": "Sacha", "nom": "SANSGENRE " + taille})
    page, erreurs = ouvrir(navigateur, adresse, taille, "a-traiter?tuile=genres")
    liste = page.get_by_role("region", name="Genre manquant")
    ligne = liste.get_by_role("group", name="Genre de Sacha SANSGENRE " + taille)
    ligne.wait_for()
    sans_debordement(page)
    ligne.get_by_role("button", name="Femme").click()
    ligne.wait_for(state="detached")
    assert main._arbre().fiche(r["poignee"])["genre_code"] == 0
    assert erreurs == []
    page.close()


@pytest.mark.parametrize("taille", TAILLES)
def test_012_je_ne_sais_pas_puis_retrouver(navigateur, adresse, taille):
    from app import main
    r = main._atelier().creer({"prenoms": "Sacha", "nom": "DOUTE " + taille})
    page, erreurs = ouvrir(navigateur, adresse, taille, "a-traiter?tuile=genres")
    nom = "Genre de Sacha DOUTE " + taille
    ligne = page.get_by_role("region", name="Genre manquant").get_by_role("group", name=nom)
    ligne.get_by_role("button", name="Je ne sais pas").click()
    ligne.wait_for(state="detached")
    page.get_by_role("button", name=re.compile(r"^Voir .* en inconnu$")).click()
    laissee = page.get_by_role("list", name="Laissées en inconnu").get_by_role("group", name=nom)
    laissee.wait_for()
    assert laissee.get_by_role("button", name="Je ne sais pas").count() == 0
    sans_debordement(page)
    laissee.get_by_role("button", name="Homme").click()
    laissee.wait_for(state="detached")
    assert main._arbre().fiche(r["poignee"])["genre_code"] == 1
    assert erreurs == []
    page.close()


def test_012_genre_manquant_en_lecture_seule_dit_pourquoi(navigateur, adresse):
    import dataclasses

    from app import main
    main._atelier().creer({"prenoms": "Sacha", "nom": "LECTURE"})
    avant = main.ETAT["cfg"]
    main.ETAT["cfg"] = dataclasses.replace(avant, lecture_seule=True)
    try:
        page, erreurs = ouvrir(navigateur, adresse, "iphone", "a-traiter?tuile=genres")
        ligne = page.get_by_role("group", name="Genre de Sacha LECTURE")
        ligne.get_by_role("button", name="Homme").click(force=True)        # aria-disabled : le clic dit pourquoi
        ligne.get_by_text("Lecture seule : rien n'est écrit dans Gramps.").wait_for()
        sans_debordement(page)
        assert erreurs == []
        page.close()
    finally:
        main.ETAT["cfg"] = avant


def test_050_doublon_fusionne_depuis_a_traiter(navigateur, adresse):
    from app import main
    main._atelier().creer({"prenoms": "Olga", "nom": "cyprès"})
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "a-traiter")
    page.locator("#doublons").click()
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
    page.locator("#doublons.tuile-visee").wait_for()          # la tuile du contrat 4 (id « doublons »)
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_081_groupes_de_carnet_sur_la_fiche_carnet(navigateur, adresse):
    page, erreurs = ouvrir(navigateur, adresse, "iphone", "connexion", tolere=("409", "Failed to load resource"))
    page.locator("#tuile-carnet").click()
    page.get_by_role("form", name="Réglage : carnet").wait_for()
    sans_debordement(page)
    assert erreurs == []
    page.close()


def test_a_traiter_rien_quand_tout_est_a_zero(navigateur, adresse):
    """« Rien à traiter. », sans bouton ni tuile (les listes sont simulées vides côté serveur)."""
    from app import main
    vide = {"noms": [], "genres": [], "liens": [], "doublons": [], "incoherences": [], "desaccords": [], "visages": [], "contacts": [],
            "donnees": [], "erreurs": {}, "total": 0}
    vrai = main._calcul_a_traiter
    main._calcul_a_traiter = lambda: vide
    try:
        page, erreurs = ouvrir(navigateur, adresse, "iphone", "a-traiter", tolere=VIGNETTES)
        page.get_by_text("Rien à traiter.").wait_for()
        assert page.locator("main button").count() == 0
        sans_debordement(page)
        assert erreurs == []
        page.close()
    finally:
        main._calcul_a_traiter = vrai
        main.A_TRAITER.oublier()


def test_dossier_de_donnees_refuse_alerte_dans_a_traiter(navigateur, adresse):
    from app import main
    main.ETAT["donnees_ecriture"] = False
    main.A_TRAITER.oublier()
    try:
        page, erreurs = ouvrir(navigateur, adresse, "iphone", "a-traiter?tuile=donnees", tolere=VIGNETTES)
        page.get_by_role("region", name="Dossier de données").wait_for()
        page.get_by_text("refuse l'écriture", exact=False).first.wait_for()
        page.close()
    finally:
        main.ETAT["donnees_ecriture"] = True
        main.A_TRAITER.oublier()


def test_r1_un_ecran_d_une_autre_version_se_recharge_une_seule_fois(navigateur, adresse):
    """Le serveur annonce une version que l'interface ne porte pas : rechargement, une seule fois (jamais de boucle)."""
    from app import main
    vraie = main.__version__
    main.__version__ = "9.9.9"
    try:
        page = navigateur.new_page(viewport=TAILLES["pc"])
        chargements = []
        page.on("load", lambda: chargements.append(1))
        page.goto(adresse + "/#/arbre")
        page.fill("#mot-de-passe", MDP)
        page.click("button[type=submit]")
        page.wait_for_function("performance.getEntriesByType('navigation')[0].type === 'reload'")
        page.get_by_role("heading", level=1).wait_for()
        page.wait_for_timeout(500)
        assert len(chargements) == 2
        page.close()
    finally:
        main.__version__ = vraie
