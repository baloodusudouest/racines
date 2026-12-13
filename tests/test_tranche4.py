"""Tranche 4 (0.7.0) : incohérences, visages Immich et contacts carnet hors de l'arbre, dates différentes de carnet.
Arbre, visages et contacts INVENTÉS."""
from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from app.arbre import controles
from app.carnet import Carnet
from app.immich import Immich
from tests.test_gestes import api, arbre, atelier, client, fiche, mem, noms  # noqa: F401


class FauxCarnet:
    """Routes /racines/ de carnet 3.20 (jeton commun)."""
    def __init__(self, contacts):
        self.contacts = contacts
        self.liaisons: list[tuple[str, str]] = []
        self.dates: list[tuple] = []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        if r.headers.get("authorization") != "Bearer jeton-commun":
            return httpx.Response(401)
        if r.url.path == "/racines/contacts":
            return httpx.Response(200, json={"contacts": self.contacts})
        corps = json.loads(r.content or b"{}")
        if r.url.path == "/racines/liaison":
            if any(t == corps["treemich"] for _, t in self.liaisons):
                return httpx.Response(409, json={"detail": "déjà liée à un autre contact"})
            self.liaisons.append((corps["uid"], corps["treemich"]))
            for c in self.contacts:
                if c["uid"] == corps["uid"]:
                    c["treemich"] = corps["treemich"]
            return httpx.Response(200, json={"ok": True})
        if r.url.path == "/racines/deliaison":
            self.liaisons = [x for x in self.liaisons if x != (corps["uid"], corps["treemich"])]
            for c in self.contacts:
                if c["uid"] == corps["uid"] and c["treemich"] == corps["treemich"]:
                    c["treemich"] = ""
            return httpx.Response(200, json={"ok": True, "retire": True})
        if r.url.path == "/racines/date":
            self.dates.append((corps["uid"], corps["champ"], corps["date"], corps.get("attendu")))
            return httpx.Response(200, json={"ok": True, "date": corps["date"], "ecrit": True})
        return httpx.Response(404)


def contact(uid, prenom, nom, naissance="", treemich="", immich="", proche=True, decede=False, deces=""):
    return {"uid": uid, "nom": f"{prenom} {nom}", "prenom": prenom, "nom_famille": nom, "naissance": naissance,
            "decede": decede, "deces": deces, "treemich": treemich, "immich_id": immich, "proche": proche}


# ------------------------------------------------------------------ incohérences
def test_incoherences_detectees_sans_faux_positif(atelier, mem):  # noqa: F811
    jour = date(2026, 12, 13)
    atelier.modifier("pc", {"naissance": {"date": "1950"}})            # Camille née avant Berthe (1942) ? non : 8 ans
    atelier.modifier("pd", {"naissance": {"date": "1935"}})            # Denis né avant ses parents
    atelier.modifier("pb", {"deces": {"date": "mars 1960", "decede": True}})   # mère morte avant Camille (1950 ?) non
    atelier.lier("ph", "parent", cible="pa")
    atelier.modifier("ph", {"naissance": {"date": "1990"}})            # Hugo né en 1990, Armand vivant : rien
    atelier.modifier("pg", {"naissance": {"date": "1900"}})            # Gaëlle : plus de 110 ans, jamais signalé
    atelier.modifier("pl", {"naissance": {"date": "2030"}})            # futur
    atelier.modifier("pm", {"naissance": {"date": "vers 1900"}})       # qualificatif : jamais signalé
    codes = {(x["code"], x["poignee"], x["autre"]) for x in controles.incoherences(arbre(mem), jour)}
    assert ("parent-jeune", "pc", "pa") in codes and ("parent-jeune", "pc", "pb") in codes
    assert ("avant-parent", "pd", "pa") in codes and ("avant-parent", "pd", "pb") in codes
    assert ("futur", "pl", "naissance") in codes
    assert not [c for c in codes if c[1] in ("ph", "pm", "pg")]
    atelier.modifier("pc", {"naissance": {"date": "1966"}})
    atelier.modifier("pb", {"deces": {"date": "1960", "decede": True}})
    codes = {(x["code"], x["poignee"]) for x in controles.incoherences(arbre(mem), jour)}
    assert ("apres-deces", "pc") in codes                              # née en 1966, mère morte en 1960


def test_precision_commune():
    assert not controles._avant((1950, 0, 0), (1950, 3, 12)) and controles._avant((1949, 0, 0), (1950, 0, 0))
    assert not controles._difference((0, 3, 12), (1950, 3, 12)) and controles._difference((0, 3, 12), (1950, 3, 11))
    assert not controles._difference((1950, 3, 0), (1950, 0, 0))


# ------------------------------------------------------------------ visages, contacts, dates (API)
@pytest.fixture()
def faux(api, mem, monkeypatch):  # noqa: F811
    from app import main
    monkeypatch.setenv("RACINES_CARNET_JETON", "jeton-commun")
    main._oublier_lus()
    carnet = FauxCarnet([
        contact("c-armand", "Armand", "ORME", naissance="1940-05-02", treemich="pa"),       # désaccord (1940 seul)
        contact("c-berthe", "Berthe", "ORME", naissance="1943-01-01", treemich="pb"),       # désaccord d'année
        contact("c-zoe", "Zoé", "PIN", naissance="1999-08-08", immich="im-zoe"),           # hors de l'arbre
        contact("c-artisan", "Rémi", "ROBINET", proche=False),                            # pas proche : jamais
    ])
    main.ETAT["fabrique_carnet"] = lambda: Carnet("http://carnet", "jeton-commun", transport=httpx.MockTransport(carnet))

    def immich(r):
        if r.url.path == "/api/people":
            return httpx.Response(200, json={"people": [{"id": "im-po", "name": "Olga CYPRÈS"},
                                                        {"id": "im-yann", "name": "Yann LEROUX", "birthDate": "1980-04-02"},
                                                        {"id": "im-cache", "name": "Inès CACHÉE", "isHidden": True},
                                                        {"id": "im-zoe", "name": "Zoé PIN"},
                                                        {"id": "im-x", "name": ""}], "hasNextPage": False})
        return httpx.Response(404)
    main.ETAT["fabrique_immich"] = lambda: Immich("http://immich", "cle", transport=httpx.MockTransport(immich))
    return carnet


def test_a_traiter_tranche_4(api, faux, mem):  # noqa: F811
    r = api.get("/api/a-traiter").json()
    assert r["erreurs"] == {}
    # Olga est déjà reliée ; Inès est masquée dans Immich ; Zoé est déjà montrée par son contact
    assert [v["nom"] for v in r["visages"]] == ["Yann LEROUX"]
    assert r["total"] == len(r["noms"]) + len(r["liens"]) + len(r["doublons"]) + len(r["incoherences"]) + 1
    assert [c["uid"] for c in r["contacts"]] == ["c-zoe"]
    d = {(x["uid"], x["champ"]) for x in r["desaccords"]}
    assert d == {("c-berthe", "naissance")}                                         # 1940 ne contredit pas 1940-05-02


def test_visage_ajoute_puis_relie(api, faux, mem):  # noqa: F811
    r = api.post("/api/immich/ajouter", json={"immich": "im-yann", "nom": "Yann LEROUX", "naissance": "1980-04-02"}).json()
    f = r["fiche"]
    assert f["prenoms"] == "Yann" and f["nom_famille"] == "LEROUX" and f["naissance_detail"]["date"] == "2 avril 1980"
    assert f["liens_maison"] == {"Immich": "im-yann"}
    assert api.get("/api/a-traiter").json()["visages"] == []
    refus = api.post("/api/immich/relier", json={"poignee": "pa", "immich": "im-yann"})
    assert refus.status_code == 409


def test_contact_ajoute_et_relie_dans_carnet(api, faux, mem):  # noqa: F811
    r = api.post("/api/carnet/ajouter", json={"uid": "c-zoe"}).json()
    assert "relié" in r["carnet"] and faux.liaisons == [("c-zoe", r["poignee"])]
    assert r["fiche"]["liens_maison"] == {"Immich": "im-zoe"}
    assert api.get("/api/a-traiter").json()["contacts"] == []


def test_contact_relie_a_une_fiche(api, faux, mem):  # noqa: F811
    assert api.post("/api/carnet/relier", json={"uid": "c-zoe", "poignee": "pl"}).status_code == 200
    assert faux.liaisons == [("c-zoe", "pl")]


def test_trancher_une_date(api, faux, mem):  # noqa: F811
    d = api.get("/api/a-traiter").json()["desaccords"][0]
    assert d["carnet"] == "1er janvier 1943" and d["arbre"] == "1942" and d["vers_carnet"] == ""
    assert d["pourquoi"] == "date incomplète"
    assert api.post("/api/carnet/trancher", json={"cle": d["cle"], "garder": "arbre"}).status_code == 409
    assert api.post("/api/carnet/trancher", json={"cle": "date|autre", "garder": "carnet"}).status_code == 409
    r = api.post("/api/carnet/trancher", json={"cle": d["cle"], "garder": "carnet"})
    assert r.status_code == 200 and r.json()["fiche"]["naissance_detail"]["date"] == "1er janvier 1943"
    assert api.get("/api/a-traiter").json()["desaccords"] == []
    api.put("/api/personnes/pb", json={"naissance": {"date": "3 mars 1942"}})
    d = api.get("/api/a-traiter").json()["desaccords"][0]
    r = api.post("/api/carnet/trancher", json={"cle": d["cle"], "garder": "arbre"})
    assert r.status_code == 200 and faux.dates == [("c-berthe", "naissance", "1942-03-03", "1943-01-01")]
    api.put("/api/personnes/pb", json={"naissance": {"date": "3 mars 1900"}})          # iCloud perdrait l'année
    d = api.get("/api/a-traiter").json()["desaccords"][0]
    assert d["vers_carnet"] == "" and "iCloud" in d["pourquoi"]


def test_dates_qualifiees_et_adoption_jamais_signalees(atelier, mem):  # noqa: F811
    atelier.modifier("pd", {"naissance": {"date": "1935"}})            # Denis né avant ses parents…
    for f in mem.objets["Family"].values():                          # … mais adopté par les deux
        for ref in f.get("child_ref_list") or []:
            if ref["ref"] == "pd":
                ref["frel"] = ref["mrel"] = "Adopted"
    assert not [x for x in controles.incoherences(arbre(mem), date(2026, 12, 13)) if x["poignee"] == "pd"]
    ev = arbre(mem).evenement(arbre(mem).personnes["pa"], "birth_ref_index")
    assert controles.date_exacte(ev) is not None
    mem.objets["Event"][ev["handle"]]["date"]["quality"] = 1          # estimée
    assert controles.date_exacte(arbre(mem).evenement(arbre(mem).personnes["pa"], "birth_ref_index")) is None


def test_annuler_l_ajout_retire_la_liaison(api, faux, mem):  # noqa: F811
    r = api.post("/api/carnet/ajouter", json={"uid": "c-zoe"}).json()
    assert faux.liaisons == [("c-zoe", r["poignee"])]
    a = api.post(f"/api/journal/{r['geste']}/annuler").json()
    assert "retirée" in a["carnet"] and faux.liaisons == []
    assert [c["uid"] for c in api.get("/api/a-traiter").json()["contacts"]] == ["c-zoe"]


def test_liaison_ratee_propose_la_fiche_creee(api, faux, mem):  # noqa: F811
    faux.liaisons.append(("c-autre", "x"))
    faux_lier = faux.__call__

    def refuse(r):
        if r.url.path == "/racines/liaison":
            return httpx.Response(409, json={"detail": "carnet occupé"})
        return faux_lier(r)
    from app import main
    main.ETAT["fabrique_carnet"] = lambda: Carnet("http://carnet", "jeton-commun", transport=httpx.MockTransport(refuse))
    r = api.post("/api/carnet/ajouter", json={"uid": "c-zoe"}).json()
    assert "n'a pas pu relier" in r["carnet"]
    c = api.get("/api/a-traiter").json()["contacts"][0]
    assert c["uid"] == "c-zoe" and c["suggestion"]["poignee"] == r["poignee"]


def test_carnet_muet_n_empeche_rien(api, mem, monkeypatch):  # noqa: F811
    from app import main
    monkeypatch.setenv("RACINES_CARNET_JETON", "")
    main.ETAT.pop("fabrique_carnet", None)
    main._oublier_lus()
    r = api.get("/api/a-traiter").json()
    assert "carnet" in r["erreurs"] and "visages" in r["erreurs"] and r["contacts"] == []
