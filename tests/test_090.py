"""0.9.0 : la fiche en brouillon, enregistrée d'un coup (un seul geste, un seul Annuler). Arbre INVENTÉ
(tests/faux_gramps.py : Armand et Berthe ORME en couple, enfants Camille et Denis ; Gaëlle FRÊNE seule avec Hugo ;
Olga CYPRÈS sans famille ; Léa et Marc BOULEAU frère et sœur sans parents)."""
from __future__ import annotations

import pytest

from app.arbre.gestes import Atelier, LectureSeule, Refus
from app.arbre.transactions import Transactions
from tests.test_gestes import api, arbre, atelier, client, fiche, mem, noms  # noqa: F401  (fixtures partagées)


def personne(mem, nom):
    a = arbre(mem)
    return next(h for h in a.personnes if a.nom(h) == nom)


def test_toute_une_famille_d_un_coup_et_un_seul_annuler(atelier, mem):
    depart = mem.instantane()
    r = atelier.enregistrer_fiche("po", {
        "identite": {"prenoms": "Olga Marie", "nom": "CYPRÈS", "surnom": "", "genre": 0,
                     "naissance": {"date": "1970", "lieu": "Montval"}, "deces": {"decede": False}},
        "ajouts": [
            {"id": "c1", "type": "conjoint", "nouvelle": {"prenoms": "Basile", "nom": "IF", "genre": 1}},
            {"id": "e1", "type": "enfant", "nouvelle": {"prenoms": "Jade", "nom": "IF", "genre": 0,
                                                       "naissance": {"date": "2001"}}, "avec": "brouillon:c1"},
            {"id": "e2", "type": "enfant", "nouvelle": {"prenoms": "Noé", "nom": "IF", "genre": 1},
             "avec": "brouillon:c1"},
            {"id": "p1", "type": "parent", "nouvelle": {"prenoms": "René", "nom": "CYPRÈS", "genre": 1},
             "avec": "nouvelle"},
            {"id": "p2", "type": "parent", "nouvelle": {"prenoms": "Rose", "nom": "SAULE", "genre": 0},
             "avec": "brouillon:p1"},
            {"id": "f1", "type": "frere", "nouvelle": {"prenoms": "Paul", "nom": "CYPRÈS", "genre": 1},
             "avec": "brouillon:p1"},
        ],
    })
    assert r["geste"] and r["libelle"].startswith("Fiche de Olga CYPRÈS")
    assert len(atelier.registre.liste()) == 1                          # un seul geste au journal
    f = fiche(mem, "po")
    assert f["prenoms"] == "Olga Marie" and f["naissance_detail"]["date"] == "1970"
    assert noms(f["conjoints"]) == ["Basile IF"] and f["conjoints"][0]["en_couple"]
    assert noms(f["enfants"]) == ["Jade IF", "Noé IF"] and {e["avec"] for e in f["enfants"]} == {"Basile IF"}
    assert noms(f["parents"]) == ["René CYPRÈS", "Rose SAULE"]
    assert len({p["famille"] for p in f["parents"]}) == 1             # les deux nouveaux parents ensemble
    assert noms(f["freres"]) == ["Paul CYPRÈS"] and f["freres"][0]["par_les_parents"]
    jade = personne(mem, "Jade IF")
    assert fiche(mem, jade)["naissance_detail"]["date"] == "2001"
    atelier.annuler(r["geste"])
    assert mem.instantane() == depart


def test_parents_designes_l_un_l_autre(atelier, mem):
    atelier.enregistrer_fiche("po", {"ajouts": [
        {"id": "a", "type": "parent", "nouvelle": {"prenoms": "René"}, "avec": "brouillon:b"},
        {"id": "b", "type": "parent", "nouvelle": {"prenoms": "Rose", "genre": 0}, "avec": "brouillon:a"},
    ]})
    f = fiche(mem, "po")
    assert noms(f["parents"]) == ["René", "Rose"] and len({p["famille"] for p in f["parents"]}) == 1


def test_avec_qui_manquant_rien_n_est_ecrit(atelier, mem):
    atelier.lier("pa", "conjoint", cible="po")                        # Armand : deux familles → ambigu
    avant = mem.instantane()
    with pytest.raises(Refus) as e:
        atelier.enregistrer_fiche("pa", {"ajouts": [
            {"id": "x1", "type": "enfant", "nouvelle": {"prenoms": "Fanny"}}]})
    assert e.value.champ == "x1.avec"
    assert mem.instantane() == avant


def test_une_ligne_fausse_bloque_tout_avant_ecriture(atelier, mem):
    avant = mem.instantane()
    with pytest.raises(Refus) as e:
        atelier.enregistrer_fiche("po", {
            "identite": {"prenoms": "Olga Changée"},
            "ajouts": [{"id": "c1", "type": "conjoint", "nouvelle": {"prenoms": "Basile"}},
                       {"id": "e1", "type": "enfant", "nouvelle": {"prenoms": "Jade", "naissance": {"date": "printemps"}},
                        "avec": "brouillon:c1"}]})
    assert e.value.champ == "e1.naissance"
    assert mem.instantane() == avant
    with pytest.raises(Refus) as e:
        atelier.enregistrer_fiche("po", {"ajouts": [{"id": "n", "type": "enfant", "nouvelle": {"prenoms": " "}}]})
    assert e.value.champ == "n.prenoms"
    assert mem.instantane() == avant


def test_echec_pendant_l_ecriture_defait_tout(atelier, mem):
    """Camille est déjà enfant d'Armand : vu seulement à l'écriture (« avec » le conjoint du brouillon) → tout défait."""
    avant = mem.instantane()
    with pytest.raises(Refus) as e:
        atelier.enregistrer_fiche("pa", {"ajouts": [
            {"id": "c1", "type": "conjoint", "nouvelle": {"prenoms": "Ninon", "genre": 0}},
            {"id": "e1", "type": "enfant", "cible": "pc", "avec": "brouillon:c1"}]})
    assert e.value.champ == "e1.cible" and "déjà enfant" in str(e.value)
    assert mem.instantane() == avant
    assert atelier.registre.liste() == []


def test_personne_de_l_arbre_deja_liee_refusee_d_avance(atelier, mem):
    avant = mem.instantane()
    with pytest.raises(Refus) as e:
        atelier.enregistrer_fiche("pc", {"ajouts": [{"id": "p", "type": "parent", "cible": "pa"}]})
    assert e.value.champ == "p.cible" and "déjà parent" in str(e.value)
    with pytest.raises(Refus, match="deux fois"):
        atelier.enregistrer_fiche("po", {"ajouts": [{"id": "a", "type": "conjoint", "cible": "pd"},
                                                    {"id": "b", "type": "frere", "cible": "pd"}]})
    assert mem.instantane() == avant


def test_trois_parents_ensemble_refuses(atelier, mem):
    with pytest.raises(Refus) as e:
        atelier.enregistrer_fiche("po", {"ajouts": [
            {"id": "a", "type": "parent", "nouvelle": {"prenoms": "A"}, "avec": "nouvelle"},
            {"id": "b", "type": "parent", "nouvelle": {"prenoms": "B"}, "avec": "brouillon:a"},
            {"id": "c", "type": "parent", "nouvelle": {"prenoms": "C"}, "avec": "brouillon:a"}]})
    assert e.value.champ in ("b.avec", "c.avec")
    with pytest.raises(Refus, match="ne convient pas"):
        atelier.enregistrer_fiche("po", {"ajouts": [
            {"id": "a", "type": "enfant", "nouvelle": {"prenoms": "A"}, "avec": "brouillon:z"}]})


def test_ajout_et_retrait_dans_le_meme_geste(atelier, mem):
    r = atelier.enregistrer_fiche("pc", {
        "retraits": [{"type": "parent", "autre": "pa", "famille": "fab"}],
        "ajouts": [{"id": "s", "type": "frere", "nouvelle": {"prenoms": "Gilles", "nom": "ORME"}}]})
    f = fiche(mem, "pc")
    assert noms(f["parents"]) == ["Berthe ORME"]
    assert "Gilles ORME" in noms(f["freres"])
    with pytest.raises(Refus, match="à la fois"):
        atelier.enregistrer_fiche("pc", {"retraits": [{"type": "frere", "autre": "pd"}],
                                         "ajouts": [{"id": "x", "type": "conjoint", "cible": "pd"}]})
    atelier.annuler(r["geste"])
    assert noms(fiche(mem, "pc")["parents"]) == ["Armand ORME", "Berthe ORME"]


def test_mariage_dans_le_lot(atelier, mem):
    atelier.enregistrer_fiche("pa", {"couples": [{"famille": "fab", "mariage": {"date": "1964", "lieu": "Montval"},
                                                  "divorce": {"date": "", "lieu": ""}}]})
    c = fiche(mem, "pa")["conjoints"][0]
    assert c["mariage"]["date"] == "1964" and c["mariage"]["lieu"] == "Montval"


def test_choix_proposes_par_la_fiche(atelier, mem):
    a = arbre(mem)
    o = atelier.options_ajout(a, "pa")
    assert o["enfant"]["defaut"] == "fab" and [x["valeur"] for x in o["enfant"]["options"]] == ["fab", "nouvelle"]
    assert atelier.options_ajout(a, "po")["parent"]["defaut"] == "nouvelle"
    assert atelier.options_ajout(a, "ph")["parent"]["defaut"] == "fg"          # Hugo seul enfant de Gaëlle
    atelier.lier("pa", "conjoint", cible="po")
    assert atelier.options_ajout(arbre(mem), "pa")["enfant"]["defaut"] is None


def test_lecture_seule(mem, tmp_path):
    seule = Atelier(client(mem), Transactions(tmp_path / "j.sqlite"), lecture_seule=True)
    with pytest.raises(LectureSeule):
        seule.enregistrer_fiche("po", {"ajouts": [{"id": "a", "type": "conjoint", "nouvelle": {"prenoms": "B"}}]})
    assert mem.ecritures() == []


def test_api_fiche_d_un_coup(api, mem):
    f = api.get("/api/personnes/po").json()
    assert f["choix_ajout"]["enfant"]["defaut"] == "nouvelle"
    r = api.post("/api/personnes/po/fiche", json={"ajouts": [
        {"id": "c1", "type": "conjoint", "nouvelle": {"prenoms": "Basile", "nom": "IF", "genre": 1}},
        {"id": "e1", "type": "enfant", "nouvelle": {"prenoms": "Jade", "nom": "IF"}, "avec": "brouillon:c1"}]})
    assert r.status_code == 200
    corps = r.json()
    assert corps["geste"] and noms(corps["fiche"]["enfants"]) == ["Jade IF"]
    assert len(api.get("/api/journal").json()["lignes"]) == 1
    refus = api.post("/api/personnes/po/fiche", json={"ajouts": [
        {"id": "z", "type": "enfant", "nouvelle": {"prenoms": "Y", "naissance": {"date": "??"}}, "avec": "nouvelle"}]})
    assert refus.status_code == 409 and refus.json()["champ"] == "z.naissance"
