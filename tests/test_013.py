"""0.13.0 : un nom ou une date de mariage écrits à la demande de carnet (jeton dédié). Arbre INVENTÉ."""
from __future__ import annotations

import pytest

from tests.aides_journal import annuler_ligne
from tests.test_gestes import api, fiche, mem  # noqa: F401

ENTETE = {"Authorization": "Bearer jeton-dedie"}


@pytest.fixture()
def porte(api, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RACINES_CARNET_JETON", "jeton-dedie")
    monkeypatch.setenv("MAISON_JETON", "jeton-commun")
    api.cookies.clear()                                  # carnet n'a pas de session

    def appeler(quoi, **corps):
        return api.post(f"/externe/carnet/{quoi}", json=corps, headers=ENTETE)
    return appeler


def _entrer(api):  # noqa: F811
    api.post("/api/connexion", json={"mot_de_passe": "mot-de-passe-de-test"})


@pytest.mark.parametrize("quoi", ["nom", "mariage"])
def test_porte_fermee_sans_le_jeton_dedie(porte, api, mem, monkeypatch, quoi):  # noqa: F811
    url = f"/externe/carnet/{quoi}"
    for entete in ({}, {"Authorization": "Bearer faux"}, {"Authorization": "Bearer jeton-commun"}):
        assert api.post(url, json={}, headers=entete).status_code == 401
    monkeypatch.setenv("RACINES_CARNET_JETON", "")
    assert api.post(url, json={}, headers={"Authorization": "Bearer "}).status_code == 404
    assert mem.ecritures() == []


def test_nom_ecrit_note_et_annulable(porte, api, mem):  # noqa: F811
    r = porte("nom", personne="ph", attendu="Hugo FRÊNE", prenoms="Hugues", nom="FRESNE")
    assert r.status_code == 200 and r.json() == {"ok": True, "ecrit": True}
    assert (fiche(mem, "ph")["prenoms"], fiche(mem, "ph")["nom_famille"]) == ("Hugues", "FRESNE")
    # la même demande une deuxième fois (réponse perdue) : rien de plus
    assert porte("nom", personne="ph", attendu="Hugo FRÊNE", prenoms="Hugues", nom="FRESNE").json()["ecrit"] is False
    _entrer(api)
    [l] = [x for x in api.get("/api/journal").json()["lignes"] if "depuis carnet" in x["phrase"]]
    assert l["origine"] == "externe" and l["annulable"]
    assert annuler_ligne(api, l["id"]).status_code == 200 and fiche(mem, "ph")["nom"] == "Hugo FRÊNE"


def test_nom_refuse_sans_rien_ecrire(porte, mem):  # noqa: F811
    for corps, texte in ((dict(personne="ph", attendu="Hugo PIN", prenoms="A", nom="B"), "a changé"),
                         (dict(personne="ph", attendu="Hugo FRÊNE", prenoms="Hugo", nom=" "), "un prénom et un nom"),
                         (dict(personne="inconnu", attendu="", prenoms="A", nom="B"), "n'est plus")):
        r = porte("nom", **corps)
        assert r.status_code == 409 and texte in r.json()["detail"]
    noms = {"_class": "Name", "first_name": "Hugo", "surname_list": [{"surname": "FRÊNE"}, {"surname": "PIN"}]}
    mem.modifier_a_cote("Person", "ph", primary_name=noms)
    assert "plusieurs noms" in porte("nom", personne="ph", attendu="Hugo FRÊNE PIN", prenoms="Hugo", nom="PIN").json()["detail"]
    assert mem.ecritures() == []


def test_identifiant_connu_de_carnet(porte, mem):  # noqa: F811
    mem.modifier_a_cote("Person", "ph", attribute_list=[{"_class": "Attribute", "type": "id fusionné", "value": "vieil-id"}])
    assert porte("nom", personne="vieil-id", attendu="Hugo FRÊNE", prenoms="Hugues", nom="FRÊNE").json()["ecrit"]


def test_mariage_rempli_jamais_ecrase(porte, mem):  # noqa: F811
    mem.modifier_a_cote("Family", "fab", type="Married", event_ref_list=[])
    assert porte("mariage", a="pb", b="pa", date="12/06/1962").json() == {"ok": True, "ecrit": True}
    f = mem.objets["Family"]["fab"]
    ev = mem.objets["Event"][f["event_ref_list"][-1]["ref"]]
    assert ev["type"] == "Marriage" and ev["date"]["dateval"][:3] == [12, 6, 1962]
    assert porte("mariage", a="pa", b="pb", date="12/06/1962").json()["ecrit"] is False
    r = porte("mariage", a="pa", b="pb", date="13/06/1962")
    assert r.status_code == 409 and "a déjà une date" in r.json()["detail"]
    for corps, texte in ((dict(a="pa", b="ph", date="12/06/1962"), "Ce couple"), (dict(a="pa", b="pa", date="1962"), "Ce couple"),
                         (dict(a="pa", b="pb", date=""), "Il faut une date")):
        r = porte("mariage", **corps)
        assert r.status_code == 409 and texte in r.json()["detail"]


def test_lecture_seule(porte, mem):  # noqa: F811
    import dataclasses

    from app import main
    main.ETAT["cfg"] = dataclasses.replace(main.ETAT["cfg"], lecture_seule=True)
    r = porte("nom", personne="ph", attendu="Hugo FRÊNE", prenoms="A", nom="B")
    assert r.status_code == 409 and "lecture seule" in r.json()["detail"] and mem.ecritures() == []
