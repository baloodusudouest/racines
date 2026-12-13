"""0.2.0 : sauvegarde Gramps XML (relue et comparée), purge, vider et restaurer (répétition de restauration)."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import sauvegarde
from app.bascule import __main__ as commande
from app.bascule.gramps import ErreurGramps, Gramps, LectureSeule
from tests.faux_services import FauxGramps, FauxTreemich
from tests.test_bascule import client_gramps, lecteur


@pytest.fixture()
def gramps_plein():
    from app.bascule.traduction import traduire
    faux = FauxGramps()
    g = client_gramps(faux)
    g.ajouter(traduire(lecteur(FauxTreemich()).instantane()).objets)
    return faux, g


def test_le_fichier_gramps_se_relit_comme_l_arbre_en_ligne(gramps_plein, tmp_path):
    faux, g = gramps_plein
    r = sauvegarde.sauvegarder(g, tmp_path, maintenant=datetime(2026, 12, 13, 2, 30))
    assert r["fichier"] == "gramps-20261213-023000.gramps"
    assert (tmp_path / "sauvegardes" / r["fichier"]).read_bytes()[:2] == b"\x1f\x8b"     # XML compressé
    assert r["comparaison"]["equivalent"], r["comparaison"]["ecarts"]
    assert r["comparaison"]["comptes"]["personnes"][0] == 19
    assert sauvegarde.derniere(tmp_path)["fichier"] == r["fichier"]


def test_lire_xml_dates_partielles_genre_autre_et_poignees(gramps_plein, tmp_path):
    faux, g = gramps_plein
    r = sauvegarde.sauvegarder(g, tmp_path)
    personnes, familles, evenements = sauvegarde.lire_xml(tmp_path / "sauvegardes" / r["fichier"])
    pn = next(p for p in personnes if p["handle"] == "tmpn")
    assert pn["gender"] == 3                                                  # « X » : autre
    assert {a["type"] for a in pn["attribute_list"]} >= {"treemich", "genre treemich"}
    pc = next(p for p in personnes if p["handle"] == "tmpc")
    naissance = next(e for e in evenements if e["handle"] == pc["event_ref_list"][pc["birth_ref_index"]]["ref"])
    assert naissance["date"]["dateval"][:3] == [0, 9, 1966]                   # mois seulement


def test_une_sauvegarde_incomplete_est_signalee(gramps_plein, tmp_path, monkeypatch):
    faux, g = gramps_plein
    xml = faux.xml
    monkeypatch.setattr(faux, "xml", lambda: xml().replace('<childref hlink="_tmph"/>', ""))
    with pytest.raises(ErreurGramps, match="ne redonne pas l'arbre"):
        sauvegarde.sauvegarder(g, tmp_path)
    d = sauvegarde.derniere(tmp_path)
    assert not d["comparaison"]["equivalent"]
    assert any("absent de la sauvegarde" in e for e in d["comparaison"]["ecarts"])


def test_purge_trente_jours_sept_au_moins(tmp_path):
    d = sauvegarde.dossier(tmp_path)
    vieux = time.time() - 40 * 86400
    for i in range(10):
        f = d / f"gramps-202610{i:02d}-023000.gramps"
        f.write_bytes(b"x")
        os.utime(f, (vieux, vieux))
    assert len(sauvegarde.purger(d)) == 3
    assert len(list(d.glob("gramps-*.gramps"))) == 7


def test_vider_puis_restaurer(gramps_plein, tmp_path):
    faux, g = gramps_plein
    sauvegarde.sauvegarder(g, tmp_path)
    fichier = sorted((tmp_path / "sauvegardes").glob("gramps-*.gramps"))[-1]
    sauvegarde.vider(g, tmp_path, pause=0)
    assert faux.suppressions == 1 and g.est_vide()
    c = sauvegarde.restaurer(g, fichier, pause=0)
    assert faux.imports == 1
    assert c["equivalent"], c["ecarts"]


def test_vider_refuse_sans_sauvegarde_recente_ou_avec_du_travail_neuf(gramps_plein, tmp_path):
    faux, g = gramps_plein
    with pytest.raises(ErreurGramps, match="sauvegarder"):
        sauvegarde.vider(g, tmp_path, pause=0)
    sauvegarde.sauvegarder(g, tmp_path)
    etat = json.loads((tmp_path / "sauvegardes" / "derniere.json").read_text())
    etat["le"] = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    (tmp_path / "sauvegardes" / "derniere.json").write_text(json.dumps(etat))
    with pytest.raises(ErreurGramps, match="plus d'une heure"):
        sauvegarde.vider(g, tmp_path, pause=0)
    sauvegarde.sauvegarder(g, tmp_path)
    faux.objets["people"]["neuf"] = {"handle": "neuf", "attribute_list": []}
    with pytest.raises(ErreurGramps, match="après la bascule"):
        sauvegarde.vider(g, tmp_path, pause=0)
    assert faux.suppressions == 0


def test_restaurer_refuse_un_gramps_plein(gramps_plein, tmp_path):
    faux, g = gramps_plein
    sauvegarde.sauvegarder(g, tmp_path)
    fichier = sorted((tmp_path / "sauvegardes").glob("gramps-*.gramps"))[-1]
    with pytest.raises(ErreurGramps, match="arbre vide"):
        sauvegarde.restaurer(g, fichier, pause=0)
    assert faux.imports == 0


def test_lecture_seule_ni_vider_ni_restaurer(gramps_plein, tmp_path):
    faux, g = gramps_plein
    sauvegarde.sauvegarder(g, tmp_path)
    ls = client_gramps(faux, lecture_seule=True)
    with pytest.raises(LectureSeule):
        sauvegarde.vider(ls, tmp_path, pause=0)
    assert faux.suppressions == 0


def test_commande_sauvegarder_et_verifier(tmp_path, monkeypatch, capsys):
    faux = FauxGramps()
    from app.bascule.traduction import traduire
    client_gramps(faux).ajouter(traduire(lecteur(FauxTreemich()).instantane()).objets)
    monkeypatch.setenv("RACINES_DATA", str(tmp_path))
    monkeypatch.setattr(commande, "gramps", lambda: client_gramps(faux))
    assert commande.main(["sauvegarder"]) == 0
    assert commande.main(["verifier-sauvegarde"]) == 0
    assert "équivalent" in capsys.readouterr().out


def test_boucle_de_nuit_une_fois(tmp_path, monkeypatch, gramps_plein):
    import asyncio
    faux, g = gramps_plein
    monkeypatch.setattr(sauvegarde.maison, "prochaine_copie", lambda h: datetime.now(timezone.utc))
    asyncio.run(sauvegarde.boucle(lambda: g, tmp_path, tours=1))
    assert sauvegarde.derniere(tmp_path)["comparaison"]["equivalent"]
    asyncio.run(sauvegarde.boucle(lambda: None, tmp_path, tours=1))      # Gramps non configuré : rien


def test_etat_de_tache_illisible_on_juge_sur_le_resultat(gramps_plein, tmp_path):
    """Vu le 13/12/2026 : GET /api/tasks/<id> a rendu une réponse non JSON pendant `vider`."""
    faux, g = gramps_plein
    sauvegarde.sauvegarder(g, tmp_path)
    fichier = sorted((tmp_path / "sauvegardes").glob("gramps-*.gramps"))[-1]
    faux.taches_illisibles = 10**6
    sauvegarde.vider(g, tmp_path, pause=0)
    assert g.est_vide()
    c = sauvegarde.restaurer(g, fichier, pause=0)
    assert c["equivalent"]


def test_message_de_connexion_dit_quel_compte():
    def refuse(requete):
        return httpx.Response(403, json={"error": {"message": "Invalid username or password"}})
    g = Gramps("http://g", "julien", "faux", transport=httpx.MockTransport(refuse))
    with pytest.raises(ErreurGramps, match="« julien ».*Invalid username or password"):
        g.est_vide()


def test_03_dates_entre_et_personnes_sans_attribut_relues(tmp_path):
    """0.3.0 : Racines écrit « entre … et … » (<daterange>) et des personnes sans attribut « treemich » ;
    la sauvegarde les relit et les compare par poignée."""
    from app.bascule.rapport import faits_gramps
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<database xmlns="http://gramps-project.org/xml/1.7.2/">
  <events><event handle="_n1" id="E1"><type>Birth</type><daterange start="1920" stop="1925"/></event></events>
  <people><person handle="_z1" id="I1"><gender>F</gender><name type="Birth Name"><first>Zoé</first></name>
    <eventref hlink="_n1" role="Primary"/></person></people>
  <families></families>
</database>"""
    (tmp_path / "f.gramps").write_text(xml)
    personnes, familles, evenements = sauvegarde.lire_xml(tmp_path / "f.gramps")
    faits, sans_id = faits_gramps(personnes, familles, evenements, par_poignee=True)
    assert faits.personnes == {"z1"} and sans_id == []
    assert faits.naissances["z1"] == (1920, 0, 0)
