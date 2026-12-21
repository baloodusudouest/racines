"""0.11.0 (charte 0.17.0) : Journal commun, état du dossier de données, changelog, même origine, secrets (§ 3.9),
Bascule et fiche Treemich retirées. Arbre, contacts et valeurs INVENTÉS (adresses en 192.0.2.x : plage réservée à la documentation)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from app import main
from app.arbre import gestes_au_journal as gj
from tests.aides_journal import annuler_ligne
from tests.test_gestes import api, arbre, atelier, client, fiche, mem, noms  # noqa: F401
from tests.test_tranche4 import faux  # noqa: F401

RACINE = Path(__file__).resolve().parents[1]


def lignes(api, **q):
    return api.get("/api/journal", params=q).json()["lignes"]


# ------------------------------------------------------------------ Journal commun : un geste, une ligne, Annuler
def test_un_geste_laisse_une_ligne_et_annuler_la_defait(api, mem):
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    ls = lignes(api)
    assert len(ls) == 1 and ls[0]["id"] == r["ligne"] and ls[0]["annulable"] and ls[0]["origine"] == "ecran"
    assert ls[0]["service"] == "gramps"
    avant = len(mem.ecritures())
    assert annuler_ligne(api, r['ligne']).status_code == 200
    assert len(mem.ecritures()) > avant                                      # Gramps a reçu l'annulation
    assert main._registre().lire(r["geste"])["etat"] == "annulé"
    ls = lignes(api)
    assert ls[0]["phrase"].startswith("Annulé") and not ls[0]["annulable"] and ls[1]["annulee"]
    assert annuler_ligne(api, r['ligne']).status_code == 409     # déjà annulée


def test_annuler_refuse_si_gramps_a_change(api, mem):
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    mem.modifier_a_cote("Person", "pa", gramps_id="X9")                      # quelqu'un a touché la fiche depuis
    a = annuler_ligne(api, r['ligne'])
    assert a.status_code == 409 and a.json()["detail"]
    assert main._registre().lire(r["geste"])["etat"] != "annulé"


def test_la_ligne_et_sa_cle_de_reprise_sont_dans_la_meme_transaction(api, mem):
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    g = gj.geste_leger(main._registre(), r["geste"])
    base = sqlite3.connect(main.ETAT["cfg"].data / "journal.db")
    cles = [x[0] for x in base.execute("SELECT cle FROM migrations")]
    assert gj.cle(g) in cles and gj.cle(g).startswith("racines-geste-")


def test_la_reprise_de_l_ancien_historique_ne_double_rien(api, mem):
    registre = main._registre()
    ancien = registre.ajouter("Ancien geste d'avant la 0.11.0", "pa", [], "fait")
    arrete = registre.ajouter("Un geste annulé d'avant", "pa", [], "annulé")
    j = main.ETAT["journal"]
    assert gj.rattraper(registre, j) >= 1
    assert gj.rattraper(registre, j) == 0                                     # clé + empreinte : rien de plus
    par_phrase = {x["phrase"]: x for x in lignes(api)}
    assert par_phrase["Ancien geste d'avant la 0.11.0"]["annulable"]
    assert not par_phrase["Un geste annulé d'avant (annulé)"]["annulable"]
    assert ancien and arrete


def test_restauration_de_l_arbre_rend_les_lignes_orphelines_non_annulables(api, mem):
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    main._registre().marquer(r["geste"], "périmé")                            # ce que fait « restaurer » en console
    gj.rattraper(main._registre(), main.ETAT["journal"])
    assert not lignes(api)[0]["annulable"]
    assert annuler_ligne(api, r['ligne']).status_code == 409


def test_une_ligne_dont_l_empreinte_ne_correspond_plus_n_est_pas_annulee(api, mem):
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    with sqlite3.connect(main.ETAT["cfg"].data / "journal.sqlite") as c:       # le registre a été remplacé par une autre version
        c.execute("UPDATE gestes SET libelle = 'Autre chose' WHERE id = ?", (r["geste"],))
    a = annuler_ligne(api, r['ligne'])
    assert a.status_code == 409 and "plus celle" in a.json()["detail"]


def test_ecarter_une_suggestion_se_note_et_s_annule(api, mem):
    cle = "lien:ph:pa"
    assert api.post("/api/suggestions/ecarter", json={"cle": cle}).status_code == 200
    ls = lignes(api)
    assert ls[0]["annulable"] and "refusé" in ls[0]["phrase"]
    assert cle in main._registre().ecartees()
    assert api.post("/api/suggestions/ecarter", json={"cle": cle}).status_code == 200      # déjà écartée : pas de 2e ligne
    assert len(lignes(api)) == 1
    assert annuler_ligne(api, ls[0]['id']).status_code == 200
    assert cle not in main._registre().ecartees()


def test_un_reglage_modifie_se_note_et_s_annule(api):
    api.put("/api/reglages", json={"personne_depart": "pa"})
    ls = lignes(api)
    assert "Personne au centre de l'arbre" in ls[0]["phrase"] and ls[0]["annulable"]
    assert annuler_ligne(api, ls[0]['id']).status_code == 200
    assert api.get("/api/reglages").json()["reglages"]["personne_depart"] == ""
    corps = api.get("/api/reglages").json()
    assert corps["noms"]["groupes_carnet"] and set(corps["reglages"]) == {"personne_depart", "groupes_carnet"}


def test_annuler_un_reglage_change_depuis_est_refuse(api):
    api.put("/api/reglages", json={"personne_depart": "pa"})
    ligne = lignes(api)[0]["id"]
    api.put("/api/reglages", json={"personne_depart": "pb"})
    assert annuler_ligne(api, ligne).status_code == 409
    assert api.get("/api/reglages").json()["reglages"]["personne_depart"] == "pb"


def test_restaurer_des_reglages_se_note(api):
    main.ETAT["lire_anneau"] = lambda *a, **k: {"version": "0.10.0", "dates": ["2026-12-19"],
                                                 "reglages": {"personne_depart": "pb"}}
    r = api.post("/api/restaurer", json={"le": "2026-12-19"}).json()
    assert r["appliques"] == ["personne_depart"]
    assert lignes(api)[0]["phrase"].startswith("Réglages restaurés depuis la sauvegarde du ")
    assert api.get("/api/restaurer", params={"le": "2026-13-45"}).status_code == 400


def test_carnet_relier_se_note_et_s_annule(faux, api, mem):  # noqa: F811
    r = api.post("/api/carnet/relier", json={"uid": "c-zoe", "poignee": "pd"})
    assert r.status_code == 200 and faux.liaisons
    ligne = r.json()["ligne"]
    assert lignes(api)[0]["id"] == ligne and lignes(api)[0]["annulable"]
    assert annuler_ligne(api, ligne).status_code == 200
    assert faux.liaisons == []


def test_carnet_relier_refuse_si_le_contact_n_est_plus_relie_a_cette_fiche(faux, api, mem):  # noqa: F811
    ligne = api.post("/api/carnet/relier", json={"uid": "c-zoe", "poignee": "pd"}).json()["ligne"]
    faux.contacts[2]["arbre"] = "autre"                                         # carnet a changé depuis
    assert annuler_ligne(api, ligne).status_code == 409


def test_annuler_un_ajout_depuis_carnet_retire_aussi_la_liaison(faux, api, mem):  # noqa: F811
    r = api.post("/api/carnet/ajouter", json={"uid": "c-zoe"}).json()
    assert faux.liaisons
    assert annuler_ligne(api, r['ligne']).status_code == 200
    assert faux.liaisons == []


def test_trancher_vers_carnet_se_note_sans_annulation_possible(faux, api, mem):  # noqa: F811
    api.put("/api/personnes/pb", json={"naissance": {"date": "3 mars 1942"}})        # une date complète : écrivable dans carnet
    d = api.get("/api/a-traiter").json()["desaccords"][0]
    r = api.post("/api/carnet/trancher", json={"garder": "arbre", "cle": d["cle"]})
    assert r.status_code == 200
    ligne = next(x for x in lignes(api) if x["id"] == r.json()["ligne"])
    assert ligne["service"] == "carnet" and not ligne["annulable"]


def test_la_sauvegarde_de_nuit_laisse_une_ligne_automatique(api):
    main._noter_sauvegarde("Sauvegarde de Gramps faite et relue : 3 copie(s) gardée(s).", "fichier gramps-2026.gramps")
    ls = lignes(api, origine="automatique")
    assert ls and ls[0]["service"] == "gramps" and not ls[0]["annulable"]


# ------------------------------------------------------------------ état, tuile « donnees », changelog
def test_etat_et_tuile_donnees_quand_le_dossier_refuse_l_ecriture(api, monkeypatch):
    assert api.get("/api/etat").json()["donnees_ecriture"] is True
    assert "donnees" not in {t["id"] for t in api.get("/api/maison/a-traiter").json()["tuiles"] if t["nombre"]}
    monkeypatch.setattr(main, "_essai_ecriture", lambda d: "ecriture")
    with pytest.raises(OSError):
        main.verifier_donnees()
    corps = api.get("/api/etat").json()
    assert corps["donnees_ecriture"] is False and "sauvegarde" in corps
    tuile = next(t for t in api.get("/api/maison/a-traiter").json()["tuiles"] if t["id"] == "donnees")
    assert tuile["nombre"] == 1
    assert [x["cle"] for x in api.get("/api/a-traiter").json()["donnees"]] == ["donnees"]
    monkeypatch.setattr(main, "_essai_ecriture", lambda d: "ok")
    assert main.verifier_donnees() is True
    assert api.get("/api/etat").json()["donnees_ecriture"] is True


def test_un_fichier_d_essai_qui_ne_s_efface_pas_n_est_pas_un_refus(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "unlink", lambda self, *a, **k: (_ for _ in ()).throw(OSError("non")))
    assert main._essai_ecriture(tmp_path) == "effacement" and main._inscriptible(tmp_path)


def test_changelog(api):
    corps = api.get("/api/changelog").json()
    assert corps["version"] == main.__version__ and corps["versions"][0]["version"] == main.__version__
    assert not any(balise in corps["versions"][0]["texte"] for balise in ("<p>", "<ul", "<li>", "<script"))     # Markdown brut, jamais d'HTML


def test_le_dockerfile_copie_le_changelog():
    assert "COPY CHANGELOG.md" in (RACINE / "Dockerfile").read_text()


# ------------------------------------------------------------------ même origine
@pytest.mark.parametrize("methode, chemin", [
    ("post", "/api/personnes"), ("put", "/api/reglages"), ("post", "/api/suggestions/ecarter"),
    ("post", "/api/journal/1/annuler"), ("post", "/api/restaurer"), ("post", "/api/carnet/relier"),
    ("post", "/api/maison/services/gramps/verifier")])
def test_une_ecriture_venue_d_un_autre_site_est_refusee(api, methode, chemin):
    r = getattr(api, methode)(chemin, json={}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    r = getattr(api, methode)(chemin, json={}, headers={"Origin": "https://autre.example", "Host": "racines.local"})
    assert r.status_code == 403


def test_la_vraie_route_de_verification_d_une_fiche_suit_la_meme_regle(api):
    assert api.post("/api/maison/services/anneau/verifier", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert api.post("/api/maison/services/anneau/verifier", headers={"Sec-Fetch-Site": "same-origin"}).status_code != 403


# ------------------------------------------------------------------ Connexion : fiches (Treemich et Bascule retirés)
def test_les_fiches_de_connexion(api):
    fiches = api.get("/api/maison/services").json()
    ids = [f["id"] for f in fiches["services"]]
    assert ids == ["anneau", "gramps", "carnet", "immich"] and "treemich" not in ids
    carnet = next(f for f in fiches["services"] if f["id"] == "carnet")
    assert carnet["reglages"] == [{"cle": "groupes_carnet", "nom": "Groupes de carnet dans « À traiter »"}]
    assert all(f["reglages"] == [] for f in fiches["services"] if f["id"] != "carnet")


@pytest.mark.parametrize("chemin", ["/api/bascule", "/api/essai-ecriture"])
def test_l_ecran_bascule_et_l_essai_d_ecriture_n_existent_plus(api, chemin):
    assert api.get(chemin).status_code == 404 and api.post(chemin).status_code in (404, 405)


def test_la_commande_de_bascule_reste():
    import app.bascule.__main__ as commande
    assert callable(commande.main) or hasattr(commande, "gramps")


# ------------------------------------------------------------------ secrets (charte § 3.9)
SECRETS = {"RACINES_PASSWORD": "mdp-invente-7c1e", "RACINES_GRAMPS_PASSWORD": "gramps-invente-4b2d",
           "RACINES_CARNET_JETON": "carnet-invente-8a9f", "RACINES_IMMICH_CLE": "immich-invente-3e6c",
           "MAISON_JETON": "commun-invente-5d0b", "ANNEAU_CLE": "anneau-invente-1f7a"}


def test_secrets_jamais_dans_l_api(api, mem, monkeypatch):
    for k, v in SECRETS.items():
        monkeypatch.setenv(k, v)
    api.put("/api/reglages", json={"personne_depart": "pa"})
    api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"})
    main.ETAT["lire_anneau"] = lambda *a, **k: {"version": "0.10.0", "reglages": {"personne_depart": "pb"},
                                                 "dates": ["2026-12-19"]}
    chemins = ["/api/reglages", "/api/etat", "/api/changelog", "/api/journal", "/api/journal?origine=ecran", "/api/session",
               "/api/personnes", "/api/personnes/pa", "/api/a-traiter", "/api/arbre", "/api/maison/services",
               "/api/maison/a-traiter", "/api/restaurer", "/api/restaurer?le=2026-12-19", "/api/carnet/groupes", "/api/lieux"]
    for chemin in chemins:
        rep = api.get(chemin)
        assert rep.status_code in (200, 409), (chemin, rep.status_code)
        for valeur in SECRETS.values():
            assert valeur not in rep.text, (chemin, "valeur d'un secret")
        assert "192.0.2." not in rep.text, chemin
    api.cookies.clear()
    assert all(v not in api.get("/health").text for v in SECRETS.values())
    assert not any(v in json.dumps(main.ETAT["reglages"].tout()) for v in SECRETS.values())
    for nom in SECRETS:
        assert not main.maison.est_secret(nom) or nom not in main.REGLAGES_DEFAUTS
    assert main.REGLAGES_SECRETS == ()


def test_les_fiches_de_connexion_ne_montrent_aucune_adresse_privee(api, monkeypatch):
    monkeypatch.setenv("RACINES_GRAMPS_URL", "http://192.0.2.9:5000")
    monkeypatch.setenv("RACINES_CARNET_URL", "http://192.0.2.10:8120")
    assert "192.0.2." not in api.get("/api/maison/services").text


# ------------------------------------------------------------------ fichiers communs non retouchés (empreintes)
def test_les_fichiers_communs_ne_sont_pas_retouches():
    from app import journal as historique
    from app import maison
    assert maison.empreinte_calculee() == maison.empreinte_ecrite()
    assert maison.empreinte_calculee(historique.__file__) == maison.empreinte_ecrite(historique.__file__)
    dossier = RACINE / "frontend" / "src" / "lib" / "services"
    for nom in maison.FICHIERS_INTERFACE:
        texte = (dossier / nom).read_text(encoding="utf-8")
        corps, _, marque = texte.rpartition(maison.MARQUE_INTERFACE)
        import hashlib
        assert hashlib.sha256(corps.encode("utf-8")).hexdigest()[:16] == marque.replace("-->", "").strip(), nom


def test_la_sauvegarde_de_nuit_ecrit_au_journal(tmp_path):
    """Une sauvegarde faite ou ratée laisse une ligne « automatique » (réussite : copies gardées ; échec : la raison)."""
    from app import sauvegarde
    lignes_ecrites = []
    sauvegarde._noter(lambda phrase, detail: lignes_ecrites.append((phrase, detail)), "Sauvegarde de Gramps faite", "détail")
    assert lignes_ecrites == [("Sauvegarde de Gramps faite", "détail")]
    sauvegarde._noter(None, "rien", "rien")          # sans Journal : aucune erreur


# ------------------------------------------------------------------ corrections après la revue (R1 à R7)
def test_r1_l_ancien_appel_sans_corps_est_refuse_et_rien_n_est_annule(api, mem):
    """En 0.10, POST /api/journal/<n>/annuler voulait dire « le geste n » : un écran resté ouvert tomberait sur une autre ligne."""
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    assert r["le"] and r["phrase"] and r["phrase"] == lignes(api)[0]["phrase"]          # la réponse du geste porte de quoi annuler
    ecritures = len(mem.ecritures())
    for corps in (None, {}, {"le": r["le"]}, {"phrase": r["phrase"]}):
        rep = api.post(f"/api/journal/{r['ligne']}/annuler", **({"json": corps} if corps is not None else {}))
        assert rep.status_code == 409 and "Recharge la page" in rep.json()["detail"]
    assert len(mem.ecritures()) == ecritures and main._registre().lire(r["geste"])["etat"] != "annulé"
    ok = api.post(f"/api/journal/{r['ligne']}/annuler", json={"le": r["le"], "phrase": r["phrase"]})
    assert ok.status_code == 200 and main._registre().lire(r["geste"])["etat"] == "annulé"


def test_r1_une_ligne_qui_a_change_n_est_pas_annulee(api, mem):
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    assert api.post(f"/api/journal/{r['ligne']}/annuler", json={"le": r["le"], "phrase": "Autre phrase"}).status_code == 409
    assert main._registre().lire(r["geste"])["etat"] != "annulé"


def test_r2_relier_lit_carnet_avant(faux, api, mem):  # noqa: F811
    # déjà relié à cette fiche : rien d'écrit, aucune ligne
    r = api.post("/api/carnet/relier", json={"uid": "c-armand", "poignee": "pa"}).json()
    assert r["ligne"] is None and r["deja"] and lignes(api) == []
    # relié à une autre fiche : l'ancien lien est gardé, l'annulation le remet
    r = api.post("/api/carnet/relier", json={"uid": "c-berthe", "poignee": "pd"}).json()
    avant = main._decrire_ligne(r["ligne"])
    with main.ETAT["journal"]._connexion() as c:
        brut = c.execute("SELECT avant FROM lignes WHERE id = ?", (r["ligne"],)).fetchone()["avant"]
    assert json.loads(brut)["ident_avant"] == "pb" and avant
    assert annuler_ligne(api, r["ligne"]).status_code == 200
    assert next(c for c in faux.contacts if c["uid"] == "c-berthe")["arbre"] == "pb"
    # contact inconnu : refus clair
    assert api.post("/api/carnet/relier", json={"uid": "inconnu", "poignee": "pd"}).status_code == 404


def test_r3_donnees_refusees_aucun_geste_n_part(api, mem):
    main.ETAT["donnees_ecriture"] = False
    avant = len(mem.ecritures())
    r = api.post("/api/personnes", json={"prenoms": "Zoé", "nom": "ESSAI"})
    assert r.status_code == 409 and "dossier de données refuse l'écriture" in r.json()["detail"]
    assert len(mem.ecritures()) == avant


def test_r3_registre_qui_echoue_le_geste_est_defait_dans_gramps(atelier, mem, monkeypatch):  # noqa: F811
    from app.arbre.gestes import Refus
    avant = len(arbre(mem).personnes)

    def casse(*a, **k):
        raise OSError("disque plein")
    monkeypatch.setattr(atelier.registre, "ajouter", casse)
    with pytest.raises(Refus, match="Rien n'a été gardé dans Gramps"):
        atelier.creer({"prenoms": "Zoé", "nom": "ESSAI"})
    assert len(arbre(mem).personnes) == avant


def test_r4_carnet_n_avait_plus_le_lien(faux, api, mem, monkeypatch):  # noqa: F811
    from app.carnet import Carnet
    ligne = api.post("/api/carnet/relier", json={"uid": "c-zoe", "poignee": "pd"}).json()["ligne"]
    monkeypatch.setattr(Carnet, "retirer", lambda self, uid, ident: {"ok": True, "retire": False})
    a = annuler_ligne(api, ligne)
    assert a.status_code == 409 and "carnet n'avait plus ce lien" in a.json()["detail"]
    # la suite d'« Ajouter à l'arbre » : la fiche est retirée, la liaison restée se dit sur une ligne à part
    r = api.post("/api/carnet/ajouter", json={"uid": "c-zoe"}).json()
    assert annuler_ligne(api, r["ligne"]).status_code == 200
    assert any(x["phrase"].startswith("Fiche retirée, mais carnet n'avait plus ce lien") for x in lignes(api))


def test_r5_un_geste_qui_entre_pendant_le_rattrapage_n_est_pas_un_orphelin(api, mem, monkeypatch):
    registre, j = main._registre(), main.ETAT["journal"]
    vrai = gj._legers
    nouveau = {}

    def legers_puis_course(reg):
        liste = vrai(reg)                                 # le registre est lu…
        ident = reg.ajouter("Geste arrivé pendant le rattrapage", "pa", [], "fait")
        nouveau["ligne"] = gj.noter(j, reg, ident)        # …puis un geste entre, avec sa ligne
        return liste
    monkeypatch.setattr(gj, "_legers", legers_puis_course)
    gj.invalider_orphelines(registre, j)
    monkeypatch.setattr(gj, "_legers", vrai)
    assert next(x for x in lignes(api) if x["id"] == nouveau["ligne"])["annulable"]


def test_r6_gramps_a_defait_mais_le_registre_ne_note_pas(api, mem, monkeypatch):
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()

    def casse(*a, **k):
        raise OSError("disque plein")
    monkeypatch.setattr(main._registre(), "marquer", casse)
    a = api.post(f"/api/journal/{r['ligne']}/annuler", json={"le": r["le"], "phrase": r["phrase"]})
    assert a.status_code == 409 and a.json()["detail"].startswith("Défait dans Gramps, mais pas noté")


def test_r7_la_console_rend_les_lignes_non_annulables(api, mem, tmp_path):
    from app.bascule import __main__ as commande
    r = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    assert lignes(api)[0]["annulable"]
    commande._perimer_journal(main.ETAT["cfg"].data)           # ce que font « vider » et « restaurer »
    assert not next(x for x in lignes(api) if x["id"] == r["ligne"])["annulable"]
