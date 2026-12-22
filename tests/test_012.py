"""0.12.0 : tuile « Genre manquant » d'À traiter, copie de nuit des bases, appui maintenu au Journal. Personnes INVENTÉES."""
from __future__ import annotations

import pytest

from app import main, maison
from app.arbre import gestes_au_journal as gj
from app.arbre.transactions import Transactions
from tests.test_gestes import api, arbre, atelier, client, fiche, mem, noms  # noqa: F401


def a_creer(api, prenoms, genre=None):
    corps = {"prenoms": prenoms, "nom": "ESSAI", "naissance": {"date": "1901", "lieu": ""}}
    if genre is not None:
        corps["genre"] = genre
    return api.post("/api/personnes", json=corps).json()


def nombres_anneau(api):
    main.A_TRAITER.oublier()
    r = api.get("/api/maison/a-traiter").json()
    return r, {t["id"]: t["nombre"] for t in r["tuiles"]}


def test_genre_manquant_meme_nombre_a_l_ecran_et_pour_l_anneau(api):
    assert api.get("/api/a-traiter").json()["genres"] == []
    a_creer(api, "Sacha")                       # sans genre
    a_creer(api, "Dominique", 2)                # inconnu choisi
    a_creer(api, "Camille", 0)
    a_creer(api, "Claude", 3)                   # « autre » est un genre posé
    ecran = api.get("/api/a-traiter").json()
    assert [x["nom"] for x in ecran["genres"]] == ["Dominique ESSAI", "Sacha ESSAI"]
    assert ecran["genres"][0]["naissance"] == "1901"
    anneau, nombres = nombres_anneau(api)
    assert nombres["genres"] == len(ecran["genres"]) == 2
    assert anneau["total"] == sum(nombres.values())


@pytest.mark.parametrize("genre", [0, 1])
def test_poser_le_genre_retire_la_personne_et_s_annule_avec_appui_maintenu(api, genre):
    h = a_creer(api, "Sacha")["poignee"]
    r = api.put(f"/api/personnes/{h}", json={"genre": genre}).json()
    assert r["fiche"]["genre_code"] == genre
    assert api.get("/api/a-traiter").json()["genres"] == []
    assert nombres_anneau(api)[1]["genres"] == 0
    ligne = next(x for x in api.get("/api/journal").json()["lignes"] if x["id"] == r["ligne"])
    assert ligne["annulable"] and ligne["maintenir"]               # annuler efface un genre qui n'existait pas avant
    assert api.post(f"/api/journal/{r['ligne']}/annuler", json={"le": r["le"], "phrase": r["phrase"]}).status_code == 200
    assert [x["poignee"] for x in api.get("/api/a-traiter").json()["genres"]] == [h]


def test_poser_le_genre_en_lecture_seule_est_refuse(api, mem, monkeypatch):
    h = a_creer(api, "Sacha")["poignee"]
    import dataclasses
    monkeypatch.setitem(main.ETAT, "cfg", dataclasses.replace(main.ETAT["cfg"], lecture_seule=True))
    avant = len(mem.ecritures())
    assert api.put(f"/api/personnes/{h}", json={"genre": 0}).status_code == 409
    assert len(mem.ecritures()) == avant
    assert [x["poignee"] for x in api.get("/api/a-traiter").json()["genres"]] == [h]


def marque(api, ligne):
    return next(x for x in api.get("/api/journal").json()["lignes"] if x["id"] == ligne).get("maintenir", False)


def test_changer_un_genre_deja_pose_ne_demande_pas_l_appui_maintenu(api):
    h = a_creer(api, "Sacha", 0)["poignee"]
    r = api.put(f"/api/personnes/{h}", json={"genre": 1}).json()
    assert not marque(api, r["ligne"])


def test_poser_le_genre_d_une_personne_sans_prenom_ni_nom(api, mem):
    mem.modifier_a_cote("Person", "po", gender=2, primary_name={"_class": "Name", "first_name": "", "nick": "",
                                                                 "surname_list": []})
    r = api.put("/api/personnes/po", json={"genre": 0})
    assert r.status_code == 200 and r.json()["fiche"]["genre_code"] == 0
    assert api.put("/api/personnes/po", json={"prenoms": "", "nom": ""}).status_code == 409    # toucher au nom : refusé


def test_les_anciennes_lignes_sont_marquees_une_seule_fois(api):
    """Registre et Journal d'avant la 0.12.0 : sans la colonne « ajoute » ni la marque des lignes."""
    import sqlite3
    r = a_creer(api, "Sacha", 1)
    registre, j = main.ETAT["registre"], main.ETAT["journal"]

    def comme_avant():
        with j._transaction() as c:
            c.execute("UPDATE lignes SET maintenir = 0")
    with sqlite3.connect(registre.chemin) as c:
        c.execute("ALTER TABLE gestes DROP COLUMN ajoute")
    comme_avant()
    with j._transaction() as c:
        c.execute("DELETE FROM migrations WHERE cle = ?", (gj.CLE_MAINTENIR,))
    Transactions(registre.chemin)                              # à l'ouverture : colonne ajoutée et remplie
    gj.rattraper(registre, j)
    assert marque(api, r["ligne"])
    comme_avant()
    gj.rattraper(registre, j)
    assert not marque(api, r["ligne"])                         # le rattrapage ne repasse pas


def test_je_ne_sais_pas_sort_du_nombre_sans_toucher_gramps_et_s_annule(api, mem):
    h = a_creer(api, "Sacha")["poignee"]
    avant = len(mem.ecritures())
    r = api.post("/api/suggestions/ecarter", json={"cle": f"genre|{h}"}).json()
    ecran = api.get("/api/a-traiter").json()
    assert ecran["genres"] == [] and [x["poignee"] for x in ecran["genres_laisses"]] == [h]
    anneau, nombres = nombres_anneau(api)
    assert nombres["genres"] == 0 and anneau["total"] == sum(nombres.values())
    assert len(mem.ecritures()) == avant                           # rien dans Gramps
    ligne = next(x for x in api.get("/api/journal").json()["lignes"] if x["id"] == r["ligne"])
    assert ligne["phrase"] == "Genre laissé inconnu" and ligne["annulable"]
    assert api.post(f"/api/journal/{r['ligne']}/annuler", json={"le": r["le"], "phrase": r["phrase"]}).status_code == 200
    ecran = api.get("/api/a-traiter").json()
    assert [x["poignee"] for x in ecran["genres"]] == [h] and ecran["genres_laisses"] == []


def test_un_genre_pose_apres_je_ne_sais_pas(api):
    h = a_creer(api, "Sacha")["poignee"]
    api.post("/api/suggestions/ecarter", json={"cle": f"genre|{h}"})
    assert api.put(f"/api/personnes/{h}", json={"genre": 1}).json()["fiche"]["genre_code"] == 1
    ecran = api.get("/api/a-traiter").json()
    assert ecran["genres"] == [] and ecran["genres_laisses"] == []


def test_copie_de_nuit_des_deux_bases(api):
    a_creer(api, "Sacha", 1)
    data = main.ETAT["cfg"].data
    bases = main.bases_a_copier(data)
    assert [b.name for b in bases] == ["journal.db", "journal.sqlite"]
    r = maison.copier_bases(bases, data / "copies")
    assert r["ok"]
    assert sorted(p.name for p in (data / "copies").iterdir() if p.suffix == ".db") == [
        "journal-derniere.db", "journal-sqlite-derniere.db"]
    assert not any(p.is_symlink() for p in (data / "copies").iterdir())
    import sqlite3
    with sqlite3.connect(data / "copies" / "journal-sqlite-derniere.db") as c:
        assert c.execute("SELECT COUNT(*) FROM gestes").fetchone()[0] == 1
    with sqlite3.connect(data / "copies" / "journal-derniere.db") as c:
        assert c.execute("SELECT COUNT(*) FROM lignes").fetchone()[0] >= 1
    assert maison.heure_copie("racines") == "00:50"
