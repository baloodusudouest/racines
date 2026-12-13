"""0.8.0 : contrat 4 (« À traiter » lu par l'Anneau) et groupes de carnet choisis dans Réglages. Données INVENTÉES."""
from __future__ import annotations

import httpx

from app import main
from app.carnet import Carnet
from tests.test_gestes import api, arbre, atelier, client, fiche, mem, noms  # noqa: F401
from tests.test_tranche4 import FauxCarnet, contact, faux  # noqa: F401


def _groupes(faux_carnet):
    base = faux_carnet.__call__

    def transport(r):
        if r.url.path == "/racines/groupes":
            noms_ = sorted({g for c in faux_carnet.contacts for g in c.get("groupes", [])})
            return httpx.Response(200, json={"groupes": [{"nom": g, "nombre": 1} for g in noms_]})
        return base(r)
    main.ETAT["fabrique_carnet"] = lambda: Carnet("http://carnet", "jeton-commun", transport=httpx.MockTransport(transport))


def test_groupes_choisis(api, faux, mem):  # noqa: F811
    faux.contacts += [contact("c-coll", "Rose", "SAULE", immich="im-rose", proche=False) | {"groupes": ["Collègues"]},
                      contact("c-fam", "Léa", "CHÊNE", immich="im-lea", proche=False) | {"groupes": ["Famille", "Collègues"]}]
    _groupes(faux)
    main._oublier_lus()
    vus = [c["uid"] for c in api.get("/api/a-traiter").json()["contacts"]]
    assert vus == ["c-zoe"]                         # départ : « Sans groupe » seul (Zoé n'a pas de groupe)
    g = api.get("/api/carnet/groupes").json()
    assert [x["nom"] for x in g["groupes"]] == ["(sans groupe)", "Collègues", "Famille"] and g["coches"] == ["(sans groupe)"]
    r = api.put("/api/reglages", json={"groupes_carnet": ["Famille"]})
    assert r.status_code == 200
    main._oublier_lus()
    vus = [c["uid"] for c in api.get("/api/a-traiter").json()["contacts"]]
    assert vus == ["c-fam", "c-zoe"]                # un groupe coché suffit ; Zoé est proche : toujours montrée


def test_visage_d_un_contact_cache_cache_aussi(api, faux, mem):  # noqa: F811
    faux.contacts.append(contact("c-yann", "Yann", "LEROUX", immich="im-yann", proche=False) | {"groupes": ["Collègues"]})
    main._oublier_lus()
    assert api.get("/api/a-traiter").json()["visages"] == []


def test_contrat_4(api, faux, mem, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ANNEAU_CLE", "cle-anneau")
    monkeypatch.setenv("MAISON_JETON", "jeton-maison")
    main.A_TRAITER.oublier()
    from fastapi.testclient import TestClient
    sans = TestClient(main.app)                                                    # sans cookie de session
    assert sans.get("/api/maison/a-traiter").status_code == 401
    assert sans.get("/api/maison/a-traiter", headers={"Authorization": "Bearer jeton-maison"}).status_code == 401
    r = sans.get("/api/maison/a-traiter", headers={"Authorization": "Bearer cle-anneau"}).json()
    ecran = api.get("/api/a-traiter").json()
    assert {t["id"]: t["nombre"] for t in r["tuiles"]} == {i: len(ecran[i]) for i, _ in main.TUILES_A_TRAITER}
    assert r["lien"] == "#/a-traiter" and r["tuiles"][0]["lien"].startswith("#/a-traiter?tuile=")
    avant = {t["id"]: t["nombre"] for t in r["tuiles"]}["desaccords"]
    d = ecran["desaccords"][0]
    assert api.post("/api/carnet/trancher", json={"cle": d["cle"], "garder": "carnet"}).status_code == 200
    main._oublier_lus()
    r = sans.get("/api/maison/a-traiter", headers={"Authorization": "Bearer cle-anneau"}).json()
    assert {t["id"]: t["nombre"] for t in r["tuiles"]}["desaccords"] == avant - 1      # oublier() après le geste
