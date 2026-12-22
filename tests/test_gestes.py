"""Tranche 2 (0.3.0) : gestes sur l'arbre, leurs refus, leurs questions, et Annuler — sur un faux Gramps qui suit
gramps-web-api (tests/faux_gramps.py). Arbre INVENTÉ."""
from __future__ import annotations

import httpx
import pytest

from tests.aides_journal import annuler_ligne

from app.arbre import dates
from app.arbre.gestes import Atelier, Choix, LectureSeule, Refus
from app.arbre.transactions import Transactions
from app.arbre.modele import Arbre
from app.bascule.gramps import Gramps
from tests.faux_gramps import GrampsMemoire, arbre_depart


@pytest.fixture()
def mem():
    m = GrampsMemoire()
    m.semer(arbre_depart())
    return m


def client(mem):
    return Gramps("http://gramps", "racines", "secret", transport=httpx.MockTransport(mem))


@pytest.fixture()
def atelier(mem, tmp_path):
    return Atelier(client(mem), Transactions(tmp_path / "journal.sqlite"))


def arbre(mem) -> Arbre:
    return Arbre.lire(client(mem))


def fiche(mem, h):
    return arbre(mem).fiche(h)


def noms(liste):
    return sorted(x["nom"] for x in liste)


# ------------------------------------------------------------------ dates
@pytest.mark.parametrize("texte,attendu,modif", [
    ("12/03/1921", "12 mars 1921", 0), ("1er mars 1921", "1er mars 1921", 0), ("mars 1921", "mars 1921", 0),
    ("03/1921", "mars 1921", 0), ("1921", "1921", 0), ("vers 1920", "vers 1920", 3), ("env. 1920", "vers 1920", 3),
    ("avant 1950", "avant 1950", 1), ("après le 2 mai 1950", "après 2 mai 1950", 2),
    ("entre 1920 et 1925", "entre 1920 et 1925", 4), ("de 1920 à 1925", "de 1920 à 1925", 5),
    ("depuis 1920", "depuis 1920", 7), ("jusqu'à 1925", "jusqu'à 1925", 8),
])
def test_dates_comprises_et_aller_retour(texte, attendu, modif):
    d = dates.comprendre(texte)
    assert d["modifier"] == modif
    assert len(d["dateval"]) == (8 if modif in (4, 5) else 4)        # DATEVAL_MIN_LENGTH de gramps-web-api
    assert dates.afficher(d) == attendu
    assert dates.afficher(dates.comprendre(attendu)) == attendu


@pytest.mark.parametrize("texte", ["31/02/1921", "13/1921", "printemps 1920", "entre 1925 et 1920", "demain"])
def test_dates_incomprises_refusees(texte):
    with pytest.raises(dates.DateIncomprise):
        dates.comprendre(texte)


def test_jour_julien_comme_gramps():
    assert dates.comprendre("1er janvier 2000")["sortval"] == 2451545
    assert dates.comprendre("")is None


# ------------------------------------------------------------------ fiche
def test_fiche_liens_tires_des_familles(mem):
    f = fiche(mem, "pc")
    assert noms(f["parents"]) == ["Armand ORME", "Berthe ORME"]
    assert noms(f["freres"]) == ["Denis ORME"] and f["freres"][0]["par_les_parents"]
    assert f["naissance_detail"]["date"] == "1966"
    pa = fiche(mem, "pa")
    assert noms(pa["conjoints"]) == ["Berthe ORME"] and pa["conjoints"][0]["en_couple"]
    assert noms(pa["enfants"]) == ["Camille ORME", "Denis ORME"]
    assert fiche(mem, "po")["liens_maison"] == {"Immich": "im-po"}
    lea = fiche(mem, "pl")
    assert noms(lea["freres"]) == ["Marc BOULEAU"] and not lea["freres"][0]["par_les_parents"]


# ------------------------------------------------------------------ ajouter, modifier
def test_creer_une_personne_avec_naissance_et_lieu(atelier, mem):
    r = atelier.creer({"prenoms": "Zoé", "nom": "PIN", "genre": 0,
                       "naissance": {"date": "vers 1950", "lieu": "villeneuve"}})
    f = fiche(mem, r["poignee"])
    assert f["nom"] == "Zoé PIN" and f["genre"] == "femme"
    assert f["naissance_detail"] == {"date": "vers 1950", "lieu": "Villeneuve",
                                     "evenement": f["naissance_detail"]["evenement"]}
    assert len(mem.objets["Place"]) == 1                     # lieu existant repris (sans majuscules ni accents)
    p = mem.objets["Person"][r["poignee"]]
    assert p["birth_ref_index"] == 0                         # posé par Racines (POST /objects/ ne le calcule pas)
    assert p["gramps_id"].startswith("I")


def test_creer_refuse_sans_nom_ni_date_comprise(atelier, mem):
    avant = mem.instantane()
    with pytest.raises(Refus):
        atelier.creer({"prenoms": "", "nom": ""})
    with pytest.raises(Refus) as e:
        atelier.creer({"prenoms": "Zoé", "naissance": {"date": "un jour"}})
    assert e.value.champ == "naissance"
    assert mem.instantane() == avant and not mem.ecritures()


def test_modifier_identite_naissance_deces(atelier, mem):
    atelier.modifier("pd", {"prenoms": "Denis Basile", "surnom": "Dédé", "naissance": {"date": "4 avril 1968",
                            "lieu": "Agenville"}, "deces": {"date": "", "lieu": "", "decede": True}})
    f = fiche(mem, "pd")
    assert f["prenoms"] == "Denis Basile" and f["surnom"] == "Dédé"
    assert f["naissance_detail"]["date"] == "4 avril 1968" and f["naissance_detail"]["lieu"] == "Agenville"
    assert f["decede"] and f["deces_detail"]["date"] == ""
    p = mem.objets["Person"]["pd"]
    assert p["death_ref_index"] == 1                         # recalculé par Gramps au PUT
    atelier.modifier("pd", {"deces": {"date": "", "lieu": "", "decede": False}})
    assert not fiche(mem, "pd")["decede"]


def test_genre_autre_garde(atelier, mem):
    mem.modifier_a_cote("Person", "pg", gender=3)
    atelier.modifier("pg", {"prenoms": "Gaëlle", "genre": 3})
    assert mem.objets["Person"]["pg"]["gender"] == 3


def test_modifier_sans_changement_n_ecrit_rien(atelier, mem):
    r = atelier.modifier("pd", {"prenoms": "Denis", "nom": "ORME"})
    assert r["geste"] is None and not mem.ecritures()


# ------------------------------------------------------------------ relier
def test_ajout_d_un_second_parent_entre_dans_la_famille(atelier, mem):
    atelier.lier("ph", "parent", nouvelle={"prenoms": "Ivan", "nom": "FRÊNE", "genre": 1})
    f = fiche(mem, "ph")
    assert noms(f["parents"]) == ["Gaëlle FRÊNE", "Ivan FRÊNE"]
    assert len(mem.objets["Family"]) == 3                    # même famille (Hugo y était le seul enfant)


def test_ajout_d_un_parent_qui_toucherait_d_autres_enfants_demande(atelier, mem):
    atelier.lier("pg", "enfant", nouvelle={"prenoms": "Iris", "nom": "FRÊNE"})
    avant = mem.instantane()
    with pytest.raises(Choix) as c:
        atelier.lier("ph", "parent", cible="pa")
    valeurs = [o["valeur"] for o in c.value.options]
    assert valeurs == ["fg", "nouvelle"] and "Iris FRÊNE" in c.value.options[0]["libelle"]
    assert mem.instantane() == avant                         # question posée AVANT toute écriture
    atelier.lier("ph", "parent", cible="pa", famille="nouvelle")
    assert noms(fiche(mem, "ph")["parents"]) == ["Armand ORME", "Gaëlle FRÊNE"]
    freres = fiche(mem, "ph")["freres"]
    assert [x["nom"] for x in freres if not x["demi_par"]] == ["Iris FRÊNE"]
    assert sorted(x["nom"] for x in freres if x["demi_par"]) == ["Camille ORME", "Denis ORME"]     # 0.3.2


def test_jamais_de_parent_dans_une_famille_sans_parents(atelier, mem):
    atelier.lier("pl", "parent", cible="po")
    f = fiche(mem, "pl")
    assert noms(f["parents"]) == ["Olga CYPRÈS"]
    assert "Olga CYPRÈS" not in noms(fiche(mem, "pm")["parents"])


def test_deja_parent_refuse(atelier, mem):
    with pytest.raises(Refus, match="déjà parent"):
        atelier.lier("pc", "parent", cible="pa")


def test_enfant_avec_une_seule_famille_puis_plusieurs(atelier, mem):
    atelier.lier("pa", "enfant", nouvelle={"prenoms": "Élie", "nom": "ORME"})
    e = next(x for x in fiche(mem, "pa")["enfants"] if x["nom"] == "Élie ORME")
    assert noms(fiche(mem, e["poignee"])["parents"]) == ["Armand ORME", "Berthe ORME"]
    atelier.lier("pa", "conjoint", cible="po")
    with pytest.raises(Choix) as c:
        atelier.lier("pa", "enfant", nouvelle={"prenoms": "Fanny", "nom": "ORME"})
    assert len(c.value.options) == 3
    fam = [o["valeur"] for o in c.value.options if "Olga" in o["libelle"]][0]
    atelier.lier("pa", "enfant", nouvelle={"prenoms": "Fanny", "nom": "ORME"}, famille=fam)
    fanny = next(x for x in fiche(mem, "pa")["enfants"] if x["nom"] == "Fanny ORME")
    assert noms(fiche(mem, fanny["poignee"])["parents"]) == ["Armand ORME", "Olga CYPRÈS"]


def test_conjoint_nouveau_puis_deja_en_couple(atelier, mem):
    atelier.lier("po", "conjoint", nouvelle={"prenoms": "Basile", "nom": "IF", "genre": 1})
    f = mem.objets["Family"][fiche(mem, "po")["conjoints"][0]["famille"]]
    assert f["type"] == "Married" and f["mother_handle"] == "po"      # case mère pour une femme
    with pytest.raises(Refus, match="déjà en couple"):
        atelier.lier("pa", "conjoint", cible="pb")


def test_co_parents_deviennent_un_couple(atelier, mem):
    atelier.lier("ph", "parent", cible="pa")              # Hugo seul enfant de Gaëlle : Armand entre dans sa famille
    assert mem.objets["Family"]["fg"]["type"] == "Unknown"
    atelier.lier("pa", "conjoint", cible="pg")
    assert mem.objets["Family"]["fg"]["type"] == "Married"
    assert len(mem.objets["Family"]) == 3


def test_frere_ou_soeur(atelier, mem):
    atelier.lier("pc", "frere", nouvelle={"prenoms": "Gilles", "nom": "ORME"})
    g = next(x for x in fiche(mem, "pc")["freres"] if x["nom"] == "Gilles ORME")
    assert noms(fiche(mem, g["poignee"])["parents"]) == ["Armand ORME", "Berthe ORME"]
    atelier.lier("po", "frere", cible="pg")               # Olga sans parents : fratrie à part
    assert noms(fiche(mem, "po")["freres"]) == ["Gaëlle FRÊNE"]
    assert fiche(mem, "po")["parents"] == []


# ------------------------------------------------------------------ délier
def test_retirer_un_parent_garde_l_autre(atelier, mem):
    atelier.delier("pc", "parent", "pa")
    assert noms(fiche(mem, "pc")["parents"]) == ["Berthe ORME"]        # Ultron 1 : Camille garde sa mère
    assert noms(fiche(mem, "pd")["parents"]) == ["Armand ORME", "Berthe ORME"]
    assert fiche(mem, "pa")["conjoints"][0]["en_couple"]


def test_retirer_le_seul_parent_nettoie_la_famille(atelier, mem):
    atelier.delier("ph", "parent", "pg")
    assert fiche(mem, "ph")["parents"] == [] and "fg" not in mem.objets["Family"]


def test_retirer_un_conjoint_avec_enfants_garde_les_parents(atelier, mem):
    atelier.couple("fab", {"mariage": {"date": "20 juin 1964", "lieu": "Villeneuve"}})
    assert fiche(mem, "pa")["conjoints"][0]["mariage"]["date"] == "20 juin 1964"
    atelier.delier("pa", "conjoint", "pb")
    f = mem.objets["Family"]["fab"]
    assert f["type"] == "Unknown" and f["event_ref_list"] == []
    assert noms(fiche(mem, "pc")["parents"]) == ["Armand ORME", "Berthe ORME"]
    assert not any(e["type"] == "Marriage" for e in mem.objets["Event"].values())


def test_retirer_un_conjoint_sans_enfants_supprime_la_famille(atelier, mem):
    atelier.lier("po", "conjoint", cible="pm")
    atelier.delier("po", "conjoint", "pm")
    assert fiche(mem, "po")["conjoints"] == []


def test_retirer_frere(atelier, mem):
    with pytest.raises(Refus, match="lien parent"):
        atelier.delier("pc", "frere", "pd")
    atelier.delier("pl", "frere", "pm")
    assert "flm" not in mem.objets["Family"] and fiche(mem, "pl")["freres"] == []


# ------------------------------------------------------------------ supprimer
def test_supprimer_une_personne(atelier, mem):
    with pytest.raises(Refus) as e:
        atelier.supprimer("ph", "Hugo")
    assert e.value.champ == "confirmation"
    atelier.supprimer("ph", "hugo frene")
    assert "ph" not in mem.objets["Person"] and "fg" not in mem.objets["Family"]
    assert all(r["ref"] in mem.objets["Event"] for p in mem.objets["Person"].values()
               for r in p["event_ref_list"])
    atelier.supprimer("pb", "Berthe ORME")                  # « Married » à un seul parent → « Unknown »
    assert mem.objets["Family"]["fab"]["type"] == "Unknown"
    assert "npb" not in mem.objets["Event"]                  # sa naissance, orpheline, est partie


# ------------------------------------------------------------------ Annuler
def test_annuler_chaque_geste_revient_au_depart(atelier, mem):
    depart = mem.instantane()
    gestes = [
        atelier.creer({"prenoms": "Zoé", "nom": "PIN", "naissance": {"date": "1950", "lieu": "Montval"}}),
        atelier.lier("ph", "parent", nouvelle={"prenoms": "Ivan", "nom": "FRÊNE", "genre": 1}),
        atelier.lier("pa", "conjoint", cible="po"),
        atelier.couple("fab", {"mariage": {"date": "1964"}, "divorce": {"date": "1990"}}),
        atelier.delier("pc", "parent", "pa"),
        atelier.modifier("pd", {"prenoms": "Didier", "deces": {"date": "2020", "decede": True}}),
        atelier.supprimer("pm", "Marc BOULEAU"),
    ]
    for g in reversed(gestes):
        atelier.annuler(g["geste"])
    assert mem.instantane() == depart
    assert all(x["etat"] == "annulé" for x in atelier.registre.liste())


def test_annuler_refuse_si_l_objet_a_change(atelier, mem):
    g = atelier.lier("pa", "conjoint", cible="po")
    mem.modifier_a_cote("Person", "po", gender=2)            # le propriétaire change Olga dans Gramps Web
    avant = mem.instantane()
    with pytest.raises(Refus, match="modifiée depuis"):
        atelier.annuler(g["geste"])
    assert mem.instantane() == avant                         # rien n'a bougé : tout ou rien
    assert atelier.registre.lire(g["geste"])["etat"] == "fait"
    with pytest.raises(Refus, match="déjà annulé"):
        g2 = atelier.creer({"prenoms": "Zoé"})
        atelier.annuler(g2["geste"])
        atelier.annuler(g2["geste"])


def test_geste_rate_au_milieu_est_defait(atelier, mem):
    avant = mem.instantane()
    mem.refuser_prochain = "PUT"                             # le POST de la personne passe, le PUT échoue
    with pytest.raises(Refus, match="Rien n'a été gardé"):
        atelier.lier("ph", "parent", nouvelle={"prenoms": "Ivan", "nom": "FRÊNE"})
    assert mem.instantane() == avant
    assert atelier.registre.liste() == []


def test_412_recalcule_une_fois(atelier, mem, monkeypatch):
    vrai = atelier.g.modifier
    fois = {"n": 0}

    def une_fois_perime(sorte, objet, etag):
        if fois["n"] == 0:
            fois["n"] += 1
            mem.modifier_a_cote("Family", "fg", type="Unknown")
        return vrai(sorte, objet, etag)
    monkeypatch.setattr(atelier.g, "modifier", une_fois_perime)
    atelier.lier("ph", "parent", cible="pa")
    assert noms(fiche(mem, "ph")["parents"]) == ["Armand ORME", "Gaëlle FRÊNE"]


def test_put_etag_faible_controle_par_la_transaction(atelier, mem, monkeypatch):
    """0.3.1 : un ETag faible (proxy) n'empêche plus d'écrire : le PUT part sans If-Match et la transaction rendue
    est comparée à l'objet lu."""
    import app.bascule.gramps as g
    vrai = g.Gramps._appel

    def faible(self, methode, chemin, **kw):
        r = vrai(self, methode, chemin, **kw)
        if methode == "GET" and "etag" in r.headers:
            return httpx.Response(200, json=r.json(), headers={"ETag": "W/" + r.headers["etag"]})
        return r
    monkeypatch.setattr(g.Gramps, "_appel", faible)
    atelier.lier("ph", "parent", cible="pa")
    assert noms(fiche(mem, "ph")["parents"]) == ["Armand ORME", "Gaëlle FRÊNE"]


# ------------------------------------------------------------------ lecture seule
def test_lecture_seule_n_appelle_aucune_ecriture(mem, tmp_path):
    a = Atelier(client(mem), Transactions(tmp_path / "j.sqlite"), lecture_seule=True)
    for geste in (lambda: a.creer({"prenoms": "Zoé"}), lambda: a.lier("ph", "parent", cible="pa"),
                  lambda: a.delier("pc", "parent", "pa"), lambda: a.supprimer("ph", "Hugo FRÊNE"),
                  lambda: a.annuler(1)):
        with pytest.raises(LectureSeule):
            geste()
    assert mem.ecritures() == []


# ------------------------------------------------------------------ API
@pytest.fixture()
def api(mem, tmp_path):
    from fastapi.testclient import TestClient

    from app import main
    from app.config import Config
    main.ETAT.clear()
    main._oublier_lus()                  # 0.8.0 : listes de carnet et d'Immich gardées 60 s : pas d'un test à l'autre
    main.ETAT["cfg"] = Config(password="mot-de-passe-de-test", data=tmp_path, static=tmp_path,
                              attente_connexion=False, synchrone=True)
    main.ETAT["fabrique_gramps"] = lambda: client(mem)
    with TestClient(main.app) as c:
        c.post("/api/connexion", json={"mot_de_passe": "mot-de-passe-de-test"})
        yield c
    main.ETAT.clear()


def test_api_liste_recherche_fiche_et_geste(api, mem):
    r = api.get("/api/personnes", params={"q": "frene"}).json()
    assert [p["nom"] for p in r["personnes"]] == ["Gaëlle FRÊNE", "Hugo FRÊNE"]
    assert api.get("/api/personnes/pc").json()["parents"]
    c = api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa"}).json()
    assert c["fiche"]["nom"] == "Hugo FRÊNE" and c["geste"]
    j = api.get("/api/journal").json()["lignes"]
    assert j[0]["phrase"].startswith("Hugo FRÊNE : ajout d'un parent") and j[0]["id"] == c["ligne"] and j[0]["annulable"]
    assert annuler_ligne(api, c['ligne']).status_code == 200
    choix = api.post("/api/personnes/pa/liens", json={"type": "enfant", "nouvelle": {"prenoms": "X"}})
    assert choix.status_code == 200 and "choix" not in choix.json()
    assert api.get("/api/dates", params={"texte": "vers 1920"}).json() == {"ok": True, "compris": "vers 1920",
                                                                           "vide": False}
    refus = api.post("/api/personnes", json={"prenoms": "Z", "naissance": {"date": "?"}})
    assert refus.status_code == 409 and refus.json()["champ"] == "naissance"


# ------------------------------------------------------------------ 0.3.1 : ETag de cache (vraie installation)
def test_031_etag_de_cache_ne_bloque_plus(atelier, mem):
    """Vu le 13/12/2026 : l'ETag du GET était celui du cache, chaque PUT répondait 412 → « changé deux fois »."""
    mem.etag_de_cache = True
    depart = mem.instantane()
    r = atelier.lier("pa", "enfant", nouvelle={"prenoms": "Cyril", "nom": "ORME", "genre": 1})
    assert "Cyril ORME" in noms(fiche(mem, "pa")["enfants"])
    assert atelier.g.etag_douteux
    atelier.annuler(r["geste"])
    assert mem.instantane() == depart


def test_031_vraie_modification_a_cote_toujours_vue(atelier, mem, monkeypatch):
    """Sans ETag utilisable, une écriture faite à côté entre la lecture et le PUT est vue par la transaction rendue,
    défaite, et le geste repart."""
    mem.etag_de_cache = True
    atelier.g.etag_douteux = True
    vrai = atelier.g.modifier
    fois = {"n": 0}

    def a_cote(sorte, objet, etag):
        if fois["n"] == 0:
            fois["n"] += 1
            mem.modifier_a_cote("Family", "fg", type="Married")
        return vrai(sorte, objet, etag)
    monkeypatch.setattr(atelier.g, "modifier", a_cote)
    atelier.lier("ph", "parent", cible="pa")
    assert mem.objets["Family"]["fg"]["type"] == "Married"          # l'écriture d'à côté est gardée
    assert noms(fiche(mem, "ph")["parents"]) == ["Armand ORME", "Gaëlle FRÊNE"]


# ------------------------------------------------------------------ 0.3.2 : demi-frères, « aussi l'enfant de C ? »
def test_032_demi_freres_montres_sans_rien_ecrire(atelier, mem):
    atelier.lier("pa", "conjoint", cible="po")
    atelier.lier("pa", "enfant", nouvelle={"prenoms": "Fanny", "nom": "ORME"}, famille=[
        f for f in fiche(mem, "pa")["familles_comme_parent"] if "Olga" in f["libelle"]][0]["famille"])
    ecritures = len(mem.ecritures())
    f = fiche(mem, "pc")
    demi = [x for x in f["freres"] if x["demi_par"]]
    assert [x["nom"] for x in demi] == ["Fanny ORME"] and demi[0]["demi_par"] == "Armand ORME"
    assert len(mem.ecritures()) == ecritures


def test_032_aussi_l_enfant_du_conjoint(atelier, mem):
    atelier.lier("ph", "parent", cible="pa", famille="nouvelle")       # Hugo : Armand seul dans une autre famille
    atelier.supprimer("pg", "Gaëlle FRÊNE")
    atelier.delier("pa", "conjoint", "pb")
    atelier.lier("pa", "conjoint", cible="po")                         # Armand en couple avec Olga
    s = arbre(mem).suggestions()
    assert [(x["enfant"], x["conjoint"]) for x in s] == [("ph", "po")]
    assert fiche(mem, "po")["suggestions"] and fiche(mem, "ph")["suggestions"] and fiche(mem, "pa")["suggestions"]
    avant = mem.instantane()
    r = atelier.rattacher(s[0]["enfant"], s[0]["depuis"], s[0]["vers"])
    assert noms(fiche(mem, "ph")["parents"]) == ["Armand ORME", "Olga CYPRÈS"]
    assert s[0]["depuis"] not in mem.objets["Family"]                 # famille d'un seul parent vidée, supprimée
    assert arbre(mem).suggestions() == []
    atelier.annuler(r["geste"])
    assert mem.instantane() == avant
    with pytest.raises(Refus, match="ne convient plus"):
        atelier.rattacher("ph", s[0]["vers"], s[0]["depuis"])


def test_032_ecarter_une_suggestion(api, mem):
    api.post("/api/personnes/ph/liens", json={"type": "parent", "cible": "pa", "famille": "nouvelle"})
    api.post("/api/personnes/pa/liens/retirer", json={"type": "conjoint", "autre": "pb"})
    api.post("/api/personnes/pa/liens", json={"type": "conjoint", "cible": "po"})
    s = api.get("/api/personnes/po").json()["suggestions"]
    assert len(s) == 1
    api.post("/api/suggestions/ecarter", json={"cle": s[0]["cle"]})
    assert api.get("/api/personnes/po").json()["suggestions"] == []
    assert api.get("/api/suggestions").json()["suggestions"] == []


# ------------------------------------------------------------------ 0.3.3 : frère ou sœur sans parents écrits
def test_033_fratrie_sans_parents_suggere_les_parents(atelier, mem):
    """Léa et Marc : fratrie sans parents ; Léa reçoit des parents → « Marc est-il aussi l'enfant de… ? »."""
    atelier.lier("pl", "parent", cible="pa")
    atelier.lier("pl", "parent", cible="po")
    s = [x for x in arbre(mem).suggestions() if x["enfant"] == "pm"]
    assert len(s) == 1 and "Armand ORME et Olga CYPRÈS" in s[0]["texte"]
    assert fiche(mem, "pl")["suggestions"] and fiche(mem, "pm")["suggestions"] and fiche(mem, "pa")["suggestions"]
    avant = mem.instantane()
    r = atelier.rattacher("pm", s[0]["depuis"], s[0]["vers"])
    assert noms(fiche(mem, "pm")["parents"]) == ["Armand ORME", "Olga CYPRÈS"]
    assert "flm" not in mem.objets["Family"]                         # fratrie vidée : supprimée
    assert [x["nom"] for x in fiche(mem, "pl")["freres"] if not x["demi_par"]] == ["Marc BOULEAU"]
    atelier.annuler(r["geste"])
    assert mem.instantane() == avant


# ------------------------------------------------------------------ 0.4.0 : À traiter
def test_040_a_traiter_noms_et_liens(api, mem):
    mem.modifier_a_cote("Person", "po", primary_name={"_class": "Name", "first_name": "Olga Marie Cyprès",
                                                       "nick": "", "surname_list": []})
    api.post("/api/personnes/pl/liens", json={"type": "parent", "cible": "pa"})
    r = api.get("/api/a-traiter").json()
    assert [(x["prenoms"], x["nom_famille"]) for x in r["noms"]] == [("Olga Marie", "Cyprès")]
    # Léa : « aussi l'enfant de Berthe ? » (Armand en couple) ; Marc : « aussi l'enfant d'Armand ? » (fratrie)
    assert sorted(x["enfant"] for x in r["liens"]) == ["pl", "pm"] and r["total"] == 3
    api.put("/api/personnes/po", json={"prenoms": "Olga Marie", "nom": "CYPRÈS"})
    for x in r["liens"]:
        api.post("/api/suggestions/ecarter", json={"cle": x["cle"]})
    assert api.get("/api/a-traiter").json()["total"] == 0


# ------------------------------------------------------------------ 0.5.0 : doublons et fusion
def _doublon_de_denis(atelier, mem):
    """Une 2e fiche « denis orme » (sans date), enfant de Gaëlle, mariée à Olga, avec un lien Immich et un treemich."""
    r = atelier.creer({"prenoms": "denis", "nom": "Orme", "surnom": "Dédé"})
    d2 = r["poignee"]
    mem.modifier_a_cote("Person", d2, attribute_list=[{"_class": "Attribute", "type": "treemich", "value": "t-d2"},
                                                      {"_class": "Attribute", "type": "Immich", "value": "im-d2"}])
    atelier.lier(d2, "parent", cible="pg", famille="nouvelle")
    atelier.lier(d2, "conjoint", cible="po")
    mem.modifier_a_cote("Person", "pd", attribute_list=[{"_class": "Attribute", "type": "treemich", "value": "t-d1"}])
    return d2


def test_050_doublons_detectes(atelier, mem):
    d2 = _doublon_de_denis(atelier, mem)
    d = arbre(mem).doublons()
    assert len(d) == 1 and d[0]["pourquoi"] == "même nom"
    assert d[0]["garder"] in ("pd", d2) and {d[0]["garder"], d[0]["retirer"]} == {"pd", d2}
    atelier.modifier(d2, {"naissance": {"date": "1970"}})             # années différentes : plus un doublon
    assert arbre(mem).doublons() == []
    mem.modifier_a_cote("Person", "pc", attribute_list=[{"_class": "Attribute", "type": "Immich", "value": "im-d2"}])
    assert [x["pourquoi"] for x in arbre(mem).doublons()] == ["même visage Immich"]


def test_050_fusion_reprend_tout_et_s_annule(atelier, mem):
    d2 = _doublon_de_denis(atelier, mem)
    avant = mem.instantane()
    r = atelier.fusionner("pd", d2)
    assert d2 not in mem.objets["Person"]
    f = fiche(mem, "pd")
    assert noms(f["parents"]) == ["Armand ORME", "Berthe ORME", "Gaëlle FRÊNE"]
    assert noms(f["conjoints"]) == ["Olga CYPRÈS"] and f["surnom"] == "Dédé"
    assert f["naissance_detail"]["date"] == "1968"                    # la sienne gardée
    attributs = {(a["type"], a["value"]) for a in mem.objets["Person"]["pd"]["attribute_list"]}
    assert ("Immich", "im-d2") in attributs and ("id fusionné", "t-d2") in attributs and ("treemich", "t-d1") in attributs
    assert arbre(mem).doublons() == []
    atelier.annuler(r["geste"])
    assert mem.instantane() == avant


def test_050_fusion_reunit_les_familles_en_double(atelier, mem):
    r = atelier.creer({"prenoms": "Camille", "nom": "ORME"})
    c2 = r["poignee"]
    atelier.lier(c2, "parent", cible="pa", famille="nouvelle")       # Camille bis, enfant d'Armand seul
    atelier.lier(c2, "parent", cible="pb")                            # puis de Berthe : famille (Armand, Berthe) en double
    assert len([f for f in mem.objets["Family"].values()
                if {f["father_handle"], f["mother_handle"]} == {"pa", "pb"}]) == 2
    atelier.fusionner("pc", c2)
    doubles = [f for f in mem.objets["Family"].values() if {f["father_handle"], f["mother_handle"]} == {"pa", "pb"}]
    assert len(doubles) == 1 and doubles[0]["type"] == "Married"
    assert sorted(r["ref"] for r in doubles[0]["child_ref_list"]) == ["pc", "pd"]


def test_050_fusion_refusee_si_deux_fiches_carnet(atelier, mem):
    for h, v in (("pc", "c-1"), ("pd", "c-2")):
        mem.modifier_a_cote("Person", h, attribute_list=[{"_class": "Attribute", "type": "carnet", "value": v}])
    with pytest.raises(Refus, match="carnet"):
        atelier.fusionner("pc", "pd")


def test_050_api_a_traiter_doublons_et_personnes_differentes(api, mem):
    r = api.post("/api/personnes", json={"prenoms": "Hugo", "nom": "frene"}).json()
    d = api.get("/api/a-traiter").json()["doublons"]
    assert len(d) == 1 and {d[0]["garder"], d[0]["retirer"]} == {"ph", r["poignee"]}
    assert api.get("/api/personnes/ph").json()["doublons"]
    api.post("/api/suggestions/ecarter", json={"cle": d[0]["cle"]})          # « Personnes différentes »
    assert api.get("/api/a-traiter").json()["doublons"] == []


# ------------------------------------------------------------------ 0.5.1 : deux visages Immich différents
class FauxImmich:
    """GET /api/people/<id> : 404 pour une personne fusionnée ou supprimée dans Immich (forme du client de carnet)."""
    def __init__(self, connues):
        self.connues = connues

    def __call__(self, requete):
        import re as _re
        m = _re.fullmatch(r"/api/people/([^/]+)(/thumbnail)?", requete.url.path)
        if requete.headers.get("x-api-key") != "cle":
            return httpx.Response(401)
        if m and m[1] in self.connues:
            if m[2]:
                return httpx.Response(200, content=b"\xff\xd8jpeg", headers={"content-type": "image/jpeg"})
            return httpx.Response(200, json={"id": m[1], "name": self.connues[m[1]]})
        return httpx.Response(404, json={"message": "Not found"})


def _deux_visages(atelier, mem):
    d2 = _doublon_de_denis(atelier, mem)
    mem.modifier_a_cote("Person", "pd", attribute_list=[{"_class": "Attribute", "type": "treemich", "value": "t-d1"},
                                                        {"_class": "Attribute", "type": "Immich",
                                                         "value": "aaaaaaaa-0000-0000-0000-000000000001"}])
    mem.modifier_a_cote("Person", d2, attribute_list=[{"_class": "Attribute", "type": "Immich",
                                                       "value": "bbbbbbbb-0000-0000-0000-000000000002"}])
    return d2


def test_051_visage_disparu_dans_immich_l_autre_est_garde(atelier, mem):
    from app.immich import Immich
    d2 = _deux_visages(atelier, mem)
    atelier.immich = Immich("http://immich", "cle", transport=httpx.MockTransport(
        FauxImmich({"bbbbbbbb-0000-0000-0000-000000000002": "Denis ORME"})))
    atelier.fusionner("pd", d2)
    immich = [a["value"] for a in mem.objets["Person"]["pd"]["attribute_list"] if a["type"] == "Immich"]
    assert immich == ["bbbbbbbb-0000-0000-0000-000000000002"]


def test_051_deux_visages_vivants_question_puis_choix(atelier, mem):
    from app.immich import Immich
    d2 = _deux_visages(atelier, mem)
    atelier.immich = Immich("http://immich", "cle", transport=httpx.MockTransport(FauxImmich({
        "aaaaaaaa-0000-0000-0000-000000000001": "Denis ORME", "bbbbbbbb-0000-0000-0000-000000000002": "Denis O."})))
    avant = mem.instantane()
    with pytest.raises(Choix) as c:
        atelier.fusionner("pd", d2)
    assert [o["libelle"] for o in c.value.options] == ["Denis ORME (fiche gardée)", "Denis O. (fiche fusionnée)"]
    assert mem.instantane() == avant
    atelier.fusionner("pd", d2, immich="aaaaaaaa-0000-0000-0000-000000000001")
    immich = [a["value"] for a in mem.objets["Person"]["pd"]["attribute_list"] if a["type"] == "Immich"]
    assert immich == ["aaaaaaaa-0000-0000-0000-000000000001"]


def test_051_sans_immich_question_sans_les_noms(atelier, mem):
    d2 = _deux_visages(atelier, mem)
    with pytest.raises(Choix) as c:
        atelier.fusionner("pd", d2)
    assert "Immich non lu" in c.value.options[0]["libelle"]


# ------------------------------------------------------------------ 0.5.2 : demi-frère par un parent
def test_052_demi_frere_par_le_parent_commun(atelier, mem):
    """Camille (parents Armand + Berthe) et Hugo (mère Gaëlle) écrits frère et sœur sans parent commun ;
    le propriétaire dit : par Gaëlle."""
    atelier.lier("pc", "frere", cible="ph", famille="nouvelle")
    f = fiche(mem, "pc")
    hugo = next(x for x in f["freres"] if x["nom"] == "Hugo FRÊNE")
    assert not hugo["par_les_parents"] and [x["nom"] for x in hugo["parents_possibles"]] == ["Gaëlle FRÊNE"]
    avant = mem.instantane()
    r = atelier.demi("pc", "ph", "pg")
    f = fiche(mem, "pc")
    assert noms(f["parents"]) == ["Armand ORME", "Berthe ORME", "Gaëlle FRÊNE"]
    hugo = next(x for x in f["freres"] if x["nom"] == "Hugo FRÊNE")
    assert hugo["demi_par"] == "Gaëlle FRÊNE"
    assert not [x for x in f["freres"] if not x["par_les_parents"]]          # lien en double retiré
    assert noms(fiche(mem, "pd")["parents"]) == ["Armand ORME", "Berthe ORME"]   # Denis n'est pas touché
    atelier.annuler(r["geste"])
    assert mem.instantane() == avant
    with pytest.raises(Refus, match="n'est pas parent"):
        atelier.demi("pc", "ph", "pa")


# ------------------------------------------------------------------ 0.5.3 : revue d'Ultron
def test_053_pere_et_fils_de_meme_nom_ni_doublon_ni_fusion(atelier, mem):
    r = atelier.creer({"prenoms": "Armand", "nom": "ORME"})                  # le fils, même nom, sans date
    atelier.lier("pa", "enfant", cible=r["poignee"], famille="fab")
    assert arbre(mem).doublons() == []
    with pytest.raises(Refus, match="parent et enfant"):
        atelier.fusionner("pa", r["poignee"])


def test_053_erreur_imprevue_defait_le_geste(atelier, mem, monkeypatch):
    avant = mem.instantane()
    vrai = atelier._nettoyer

    def boum(ex, familles):
        raise KeyError("imprévu")
    monkeypatch.setattr(atelier, "_nettoyer", boum)
    with pytest.raises(KeyError):
        atelier.delier("ph", "parent", "pg")
    assert mem.instantane() == avant and atelier.registre.liste() == []
    monkeypatch.setattr(atelier, "_nettoyer", vrai)


def test_053_annuler_refuse_si_un_objet_cree_sert_ailleurs(atelier, mem):
    g1 = atelier.creer({"prenoms": "Zoé", "nom": "PIN", "naissance": {"date": "1950", "lieu": "Montval"}})
    atelier.creer({"prenoms": "Yann", "nom": "PIN", "naissance": {"date": "1952", "lieu": "Montval"}})   # même lieu
    with pytest.raises(Refus, match="sert depuis ailleurs"):
        atelier.annuler(g1["geste"])


def test_053_fusion_garde_l_ancienne_poignee_pour_carnet(atelier, mem):
    r = atelier.creer({"prenoms": "Denis", "nom": "ORME"})
    mem.modifier_a_cote("Person", "pd", attribute_list=[])
    mem.modifier_a_cote("Person", r["poignee"], attribute_list=[{"_class": "Attribute", "type": "treemich",
                                                                 "value": "t-x"}])
    atelier.fusionner("pd", r["poignee"])
    attributs = {(a["type"], a["value"]) for a in mem.objets["Person"]["pd"]["attribute_list"]}
    assert ("treemich", "t-x") in attributs and ("id fusionné", "pd") in attributs


def test_053_pas_de_suggestion_si_le_frere_a_deja_ses_parents(atelier, mem):
    atelier.lier("pc", "frere", cible="ph", famille="nouvelle")      # Hugo a sa mère Gaëlle
    assert not [s for s in arbre(mem).suggestions() if s["enfant"] == "ph"]


def test_053_familles_d_un_seul_parent_restent_a_part(atelier, mem):
    r = atelier.creer({"prenoms": "Ugo", "nom": "FRÊNE"})
    atelier.lier(r["poignee"], "parent", cible="pg", famille="nouvelle")
    atelier.lier("pg", "enfant", nouvelle={"prenoms": "Ida", "nom": "FRÊNE"}, famille="nouvelle")
    seules = [f for f in mem.objets["Family"].values() if f["mother_handle"] == "pg" and not f["father_handle"]]
    d = atelier.creer({"prenoms": "Gaëlle", "nom": "frêne"})
    atelier.fusionner("pg", d["poignee"])
    assert len([f for f in mem.objets["Family"].values()
                if f["mother_handle"] == "pg" and not f["father_handle"]]) == len(seules)


def test_053_dates_et_demi_sur_soi_meme(atelier):
    assert dates.afficher(dates.comprendre("entre mars 1920 et 1920")) == "entre mars 1920 et 1920"
    with pytest.raises(dates.DateIncomprise):
        dates.comprendre("000")
    with pytest.raises(Refus):
        atelier.demi("pc", "pd", "pc")


def test_053_restauration_perime_le_journal(atelier, tmp_path):
    g = atelier.creer({"prenoms": "Zoé"})
    atelier.registre.perimer()
    with pytest.raises(Refus, match="restauration"):
        atelier.annuler(g["geste"])


# ------------------------------------------------------------------ 0.6.0 : arbre 2D (tranche 3)
def test_060_arbre_autour_rangs_et_familles(atelier, mem):
    atelier.lier("pa", "parent", nouvelle={"prenoms": "Aïeul", "nom": "ORME", "genre": 1})
    atelier.lier("pc", "enfant", nouvelle={"prenoms": "Petit", "nom": "ORME", "naissance": {"date": "vers 1990"}})
    atelier.lier("pc", "conjoint", cible="pm")
    atelier.lier("pc", "frere", cible="ph", famille="nouvelle")       # frère sans parent commun
    v = arbre(mem).autour("pc")
    noms_rang = {r: [c["nom"] for c in cs] for r, cs in v["rangs"].items()}
    assert noms_rang["-2"] == ["Aïeul ORME"]
    assert noms_rang["-1"] == ["Armand ORME", "Berthe ORME"]
    assert noms_rang["0"][-2:] == ["Camille ORME", "Marc BOULEAU"] and set(noms_rang["0"][:2]) == {"Denis ORME", "Hugo FRÊNE"}
    assert noms_rang["1"] == ["Petit ORME"] and noms_rang["2"] == []
    centre = next(c for c in v["rangs"]["0"] if c["role"] == "centre")
    assert centre["vie"] == "1966"
    assert next(c for c in v["rangs"]["1"])["vie"] == "v. 1990"
    fab = next(f for f in v["familles"] if f["famille"] == "fab")
    assert fab["couple"] and sorted(fab["enfants"]) == ["pc", "pd"]


def test_060_api_arbre_depart_et_reglage(api, mem):
    assert api.get("/api/arbre").json() == {"centre": None}
    api.put("/api/reglages", json={"personne_depart": "pa"})
    v = api.get("/api/arbre").json()
    assert v["centre"] == "pa" and v["nom"] == "Armand ORME" and v["sillage"] == ""
    assert api.get("/api/arbre/inconnu").status_code == 404
