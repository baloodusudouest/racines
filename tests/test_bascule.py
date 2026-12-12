"""Tranche 1 : bascule Treemich → Gramps Web, sans réseau (faux services écrits d'après les vraies API)."""
from __future__ import annotations

import json

import httpx
import pytest

from app.bascule import __main__ as commande
from app.bascule.gramps import Gramps, LectureSeule
from app.bascule.rapport import comparer, faits_gramps, faits_treemich
from app.bascule.traduction import AUTRE, traduire
from app.bascule.treemich import Treemich
from tests.faux_services import FauxGramps, FauxTreemich


def lecteur(faux):
    return Treemich("http://treemich", "a@b", "secret", transport=httpx.MockTransport(faux))


def client_gramps(faux, lecture_seule=False):
    return Gramps("http://gramps", "racines", "secret", lecture_seule=lecture_seule,
                  transport=httpx.MockTransport(faux))


@pytest.fixture()
def instantane():
    return lecteur(FauxTreemich()).instantane()


def familles_par_membres(plan):
    tid = {f"tm{p}": p for p in plan.arbre.personnes}
    res = {}
    for f in plan.familles:
        parents = frozenset(tid[h] for h in (f["father_handle"], f["mother_handle"]) if h)
        enfants = frozenset(tid[c["ref"]] for c in f["child_ref_list"])
        res[(parents, enfants)] = f
    return res


# ------------------------------------------------------------ lecture de Treemich

def test_le_lecteur_ne_fait_que_des_get_et_lit_toutes_les_pages():
    faux = FauxTreemich()
    inst = lecteur(faux).instantane()
    assert {m for m, c in faux.appels if c != "/auth/login"} == {"GET"}
    assert len(inst["relations"]) == len(faux.relations)       # deux pages lues
    assert set(inst["evenements"]) == {x["id"] for x in faux.personnes}
    assert inst["personnes"][0]["profile"]["givenName"] == "Armand"   # brut, rien retiré


def test_session_expiree_une_reconnexion():
    faux = FauxTreemich()
    t = lecteur(faux)
    t.instantane()
    faux.expirer_une_fois = True
    t.instantane()
    assert faux.connexions == 2


# ------------------------------------------------------------ règles de traduction (conseil, point 3)

def test_familles_selon_les_regles(instantane):
    plan = traduire(instantane)
    f = familles_par_membres(plan)
    texte = lambda fam: fam["type"]
    # couple marié avec ses deux enfants
    assert texte(f[(frozenset({"pa", "pb"}), frozenset({"pc", "pd"}))]) == "Married"
    # remariage : une famille par couple, divorce en événement
    remariage = f[(frozenset({"pa", "pe"}), frozenset({"pf"}))]
    assert texte(remariage) == "Married" and len(remariage["event_ref_list"]) == 2
    # parent seul
    assert (frozenset({"pg"}), frozenset({"ph"})) in f
    # deux parents sans lien de couple
    assert texte(f[(frozenset({"pi", "pj"}), frozenset({"pk"}))]) == "Unknown"
    # fratrie sans parents
    assert (frozenset(), frozenset({"pl", "pm"})) in f
    # fratrie mixte : famille sans parents, et à vérifier
    assert (frozenset(), frozenset({"pc", "pn"})) in f
    assert any("(pn)" in ligne and "fratrie" in ligne for ligne in plan.a_verifier)
    # trois parents : couple po + pp, et pq seul
    assert (frozenset({"po", "pp"}), frozenset({"pr"})) in f
    assert (frozenset({"pq"}), frozenset({"pr"})) in f
    assert any("3 parents" in ligne for ligne in plan.a_verifier)


def test_personnes_traduites(instantane):
    plan = traduire(instantane)
    pers = {o["handle"]: o for o in plan.objets if o["_class"] == "Person"}
    pa, pn, pb = pers["tmpa"], pers["tmpn"], pers["tmpb"]
    attributs = lambda o: {a["type"]: a["value"] for a in o["attribute_list"]}
    assert attributs(pa) == {"treemich": "pa", "Immich": "im-pa"}
    assert pa["gender"] == 1 and pers["tmpb"]["gender"] == 0
    assert pn["gender"] == AUTRE and attributs(pn)["genre treemich"] == "OTHER"
    assert pb["death_ref_index"] == 1                    # décès sans date gardé
    assert any(o["_class"] == "Place" and o["title"] == "Villeneuve" and o["lat"] == "44.4" for o in plan.objets)
    assert any("BAPTISM" in e for e in plan.arbre.ecarts)                    # listé, pas perdu en silence
    assert any("absent" in e for e in plan.arbre.ecarts)
    assert "favoriteColor" in plan.arbre.champs_inconnus["personne"]
    assert any("ps" in ligne for ligne in plan.a_verifier)                   # sans nom de famille


def test_poignees_stables(instantane):
    assert [o["handle"] for o in traduire(instantane).objets] == [o["handle"] for o in traduire(instantane).objets]


def test_l_essai_est_equivalent(instantane):
    resultat = commande.resume_essai(instantane, "x.json")
    c = resultat["comparaison"]
    assert c["equivalent"], c["ecarts"]
    assert c["comptes"]["couples"] == [3, 3]
    assert c["comptes"]["liens_parent_enfant"][0] == c["comptes"]["liens_parent_enfant"][1] == 12
    assert c["fratries_deduites"] == 0


def test_fratrie_non_ecrite_dans_treemich_comptee_a_part():
    faux = FauxTreemich(relations=[x for x in FauxTreemich().relations if x["type"] != "SIBLING_OF"])
    c = commande.resume_essai(lecteur(faux).instantane(), "x.json")["comparaison"]
    assert c["equivalent"], c["ecarts"]
    assert c["fratries_deduites"] == 1           # pc / pd : enfants des mêmes parents, Sillage la verra désormais


def test_le_rapport_voit_un_lien_perdu(instantane):
    plan = traduire(instantane)
    personnes = [o for o in plan.objets if o["_class"] == "Person"]
    evenements = [o for o in plan.objets if o["_class"] == "Event"]
    familles = json.loads(json.dumps(plan.familles))
    for f in familles:
        f["child_ref_list"] = [c for c in f["child_ref_list"] if c["ref"] != "tmph"]
    g, _ = faits_gramps(personnes, familles, evenements)
    c = comparer(faits_treemich(plan.arbre), g)
    assert not c["equivalent"]
    assert any("pg → ph" in e for e in c["ecarts"])


# ------------------------------------------------------------ écriture dans Gramps

@pytest.fixture()
def cli(tmp_path, monkeypatch):
    monkeypatch.setenv("RACINES_DATA", str(tmp_path))
    monkeypatch.delenv("MAISON_LECTURE_SEULE", raising=False)
    monkeypatch.delenv("RACINES_LECTURE_SEULE", raising=False)
    faux_t, faux_g = FauxTreemich(), FauxGramps()
    monkeypatch.setattr(commande, "treemich", lambda: lecteur(faux_t))
    monkeypatch.setattr(commande, "gramps", lambda: client_gramps(faux_g, commande.maison.lecture_seule(
        "RACINES_LECTURE_SEULE")))
    return tmp_path, faux_t, faux_g


def test_bascule_complete(cli, capsys):
    dossier, faux_t, faux_g = cli
    assert commande.main(["instantane"]) == 0
    assert commande.main(["essai"]) == 0
    assert commande.main(["ecrire"]) == 0
    assert faux_g.ecritures == 1                                   # une seule transaction
    rapport = json.loads((dossier / "bascule" / "rapport.json").read_text())
    assert rapport["comparaison"]["equivalent"], rapport["comparaison"]["ecarts"]
    assert {m for m, _ in faux_t.appels if _ != "/auth/login"} == {"GET"}   # Treemich jamais modifié
    assert commande.main(["comparer"]) == 0
    assert "Équivalent" in capsys.readouterr().out


def test_ecrire_refuse_un_gramps_qui_n_est_pas_vide(cli):
    dossier, _, faux_g = cli
    commande.main(["instantane"])
    faux_g.objets["people"]["x"] = {"handle": "x", "attribute_list": []}
    with pytest.raises(SystemExit, match="déjà des personnes"):
        commande.main(["ecrire"])
    assert faux_g.ecritures == 0


def test_lecture_seule_n_ecrit_rien(cli, monkeypatch, capsys):
    _, _, faux_g = cli
    commande.main(["instantane"])
    monkeypatch.setenv("RACINES_LECTURE_SEULE", "oui")
    assert commande.main(["ecrire"]) == 2
    assert faux_g.ecritures == 0
    assert "lecture seule" in capsys.readouterr().err


def test_jeton_expire_redemande_une_fois():
    faux = FauxGramps()
    g = client_gramps(faux)
    assert g.est_vide()
    g._jeton = "perime"
    assert g.est_vide()
    assert faux.jetons == 2


def test_lecture_seule_du_client():
    with pytest.raises(LectureSeule):
        client_gramps(FauxGramps(), lecture_seule=True).ajouter([])


# ------------------------------------------------------------ 0.1.1 : essais des fiches Connexion, avec les comptes

def test_essais_connexion_avec_les_comptes():
    from app.bascule import essais
    ok, message = essais.essai_treemich(lecteur(FauxTreemich()))
    assert ok and "accepté" in message
    ok, message = essais.essai_gramps(client_gramps(FauxGramps()))
    assert ok and "API 3.27.0" in message and "0 personne" in message


def test_essai_gramps_mauvais_mot_de_passe():
    from app.bascule import essais

    def refuse(requete):
        return httpx.Response(401) if requete.url.path == "/api/token/" else httpx.Response(200, json={})
    with pytest.raises(RuntimeError, match="refuse la connexion"):
        essais.essai_gramps(client_gramps(refuse))


# ------------------------------------------------------------ 0.1.2 : champs vus sur le vrai Treemich, choix de Julien

def test_nom_en_majuscules_coupe_sinon_a_verifier():
    from app.bascule.traduction import _couper
    assert _couper("Léon ORME") == ("Léon", "ORME")
    assert _couper("Anne Lise DE LA FONTE") == ("Anne Lise", "DE LA FONTE")
    assert _couper("Jean-Léon ROCHE-NOIRE") == ("Jean-Léon", "ROCHE-NOIRE")
    assert _couper("Léon Orme") == ("Léon Orme", "")
    assert _couper("SACHA") == ("SACHA", "")
    personnes = [{"id": "x1", "name": "Léon ORME", "profile": {"givenName": "Léon ORME", "surname": ""}},
                 {"id": "x2", "name": "Lucie Orme", "profile": {"givenName": "Lucie Orme", "surname": ""}}]
    plan = traduire(lecteur(FauxTreemich(personnes=personnes, relations=[], evenements={})).instantane())
    noms = {o["handle"]: o["primary_name"] for o in plan.objets if o["_class"] == "Person"}
    assert (noms["tmx1"]["first_name"], noms["tmx1"]["surname_list"][0]["surname"]) == ("Léon", "ORME")
    assert noms["tmx2"]["surname_list"][0]["surname"] == ""
    assert [l for l in plan.a_verifier if "x2" in l] and not [l for l in plan.a_verifier if "x1" in l]


def test_amitie_laissee_dans_treemich_et_champs_surveilles():
    personnes = [{"id": "a", "name": "A", "profile": {"givenName": "Ana", "surname": "IF", "nicknames": ["Nana"],
                                                      "id": "a", "externalIds": {}},
                  "birthDate": "1950-03-04", "displayName": None, "hasRelationship": True, "thumbnailPath": None},
                 {"id": "b", "name": "B", "profile": {"givenName": "Bob", "surname": "IF"}}]
    evenements = {"b": [{"eventType": "BIRTH", "year": 1920, "month": None, "day": None, "dateQualifier": "ABOUT",
                         "endYear": None, "notes": None, "citations": [], "customLabel": None, "familyId": None}]}
    relations = [{"fromPersonId": "a", "toPersonId": "b", "type": "FRIEND_OF", "familyId": None},
                 {"fromPersonId": "b", "toPersonId": "a", "type": "FRIEND_OF", "familyId": None}]
    plan = traduire(lecteur(FauxTreemich(personnes=personnes, relations=relations, evenements=evenements)).instantane())
    assert not any(plan.arbre.champs_inconnus.values())
    assert any("1 lien(s) d'amitié laissé(s)" in e for e in plan.arbre.ecarts)
    assert not any("FRIEND_OF" in e for e in plan.arbre.ecarts)
    assert any("dateQualifier" in e and "ABOUT" in e for e in plan.arbre.ecarts)     # jamais perdu en silence
    pa = next(o for o in plan.objets if o["handle"] == "tma")
    assert pa["primary_name"]["nick"] == "Nana"
    assert plan.arbre.personnes["a"].naissance == (1950, 3, 4)                         # birthDate de secours


# ------------------------------------------------------------ 0.2.1 : types en texte, écriture ratée retirée

def test_types_gramps_envoyes_en_texte(instantane):
    """Vu sur la vraie installation : un type en objet sans « value » perd son texte dans Gramps."""
    def types(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("type", "role"):
                    assert isinstance(v, str), (k, v)
                types(v)
        elif isinstance(o, list):
            for v in o:
                types(v)
    plan = traduire(instantane)
    types(plan.objets)


def test_ecriture_relue_avec_les_attributs(cli):
    dossier, _, faux_g = cli
    commande.main(["instantane"])
    assert commande.main(["ecrire"]) == 0
    p = next(iter(faux_g.objets["people"].values()))
    assert any(a["type"] == "treemich" and a["value"] for a in p["attribute_list"])


def test_annuler_ecriture_ne_retire_que_la_bascule(cli):
    from app import sauvegarde
    from app.bascule.gramps import ErreurGramps
    dossier, _, faux_g = cli
    commande.main(["instantane"])
    commande.main(["ecrire"])
    g = client_gramps(faux_g)
    faux_g.objets["people"]["autre"] = {"handle": "autre", "attribute_list": []}
    with pytest.raises(ErreurGramps, match="ne viennent pas de la bascule"):
        sauvegarde.annuler_ecriture(g, pause=0)
    assert faux_g.suppressions == 0
    del faux_g.objets["people"]["autre"]
    n = sauvegarde.annuler_ecriture(g, pause=0)
    assert n["people"] == 19 and faux_g.suppressions == 1 and g.est_vide()
    assert commande.main(["ecrire"]) == 0                       # la bascule peut être refaite
