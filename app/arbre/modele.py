"""L'arbre lu dans Gramps Web, mis en forme pour les écrans Personnes et Fiche (tranche 2).

Gramps fait foi : Racines relit l'arbre à chaque demande (quatre listes : personnes, familles, événements, lieux ;
quelques centaines d'objets). Une famille Gramps = au plus deux parents (cases père / mère) + des enfants ; les liens
deux à deux de l'écran (parents, conjoints, enfants, frères et sœurs) en sont tirés ici.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from . import dates

GENRES = {0: "femme", 1: "homme", 2: "inconnu", 3: "autre"}
ATTRIBUTS_LIENS = ("Immich", "carnet", "treemich")


def sans_accents(texte: str) -> str:
    return unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode().lower().strip()


def texte_type(t) -> str:
    """Un type Gramps relu : texte (« Birth ») ou, par prudence, objet {string}."""
    if isinstance(t, dict):
        return str(t.get("string") or t.get("value") or "")
    return str(t or "")


@dataclass
class Arbre:
    personnes: dict[str, dict]
    familles: dict[str, dict]
    evenements: dict[str, dict]
    lieux: dict[str, dict]

    @classmethod
    def lire(cls, gramps) -> "Arbre":
        par = lambda sorte: {o["handle"]: o for o in gramps.liste(sorte)}
        return cls(par("people"), par("families"), par("events"), par("places"))

    # ------------------------------------------------------------ personnes
    def nom(self, h: str) -> str:
        p = self.personnes.get(h) or {}
        n = p.get("primary_name") or {}
        noms = " ".join(s.get("surname", "") for s in n.get("surname_list") or [] if s.get("surname"))
        return " ".join(x for x in (n.get("first_name", ""), noms) if x).strip() or "Sans nom"

    def evenement(self, p: dict, cle: str) -> dict | None:
        i = p.get(cle, -1)
        refs = p.get("event_ref_list") or []
        if isinstance(i, int) and 0 <= i < len(refs):
            return self.evenements.get(refs[i].get("ref"))
        return None

    def nom_lieu(self, poignee: str | None) -> str:
        l = self.lieux.get(poignee or "")
        if not l:
            return ""
        return ((l.get("name") or {}).get("value") or l.get("title") or "").strip()

    def evenement_vue(self, ev: dict | None) -> dict:
        if not ev:
            return {"date": "", "lieu": "", "evenement": None}
        return {"date": dates.afficher(ev.get("date")), "lieu": self.nom_lieu(ev.get("place")),
                "evenement": ev["handle"]}

    def resume(self, h: str) -> dict:
        p = self.personnes[h]
        naissance = self.evenement(p, "birth_ref_index")
        deces = self.evenement(p, "death_ref_index")
        return {"poignee": h, "gramps_id": p.get("gramps_id", ""), "nom": self.nom(h),
                "genre": GENRES.get(p.get("gender", 2), "inconnu"),
                "naissance": dates.afficher((naissance or {}).get("date")),
                "deces": dates.afficher((deces or {}).get("date")) if deces else "",
                "decede": deces is not None, "change": p.get("change", 0)}

    def liste(self) -> list[dict]:
        cle = lambda r: (sans_accents(self.cle_tri(r["poignee"])), r["poignee"])
        return sorted((self.resume(h) for h in self.personnes), key=cle)

    def cle_tri(self, h: str) -> str:
        n = (self.personnes[h].get("primary_name") or {})
        noms = " ".join(s.get("surname", "") for s in n.get("surname_list") or [])
        return f"{noms} {n.get('first_name', '')}"

    def texte_recherche(self, h: str) -> str:
        p = self.personnes[h]
        n = p.get("primary_name") or {}
        naissance = self.evenement(p, "birth_ref_index")
        return sans_accents(" ".join([self.nom(h), n.get("nick", "") or "",
                                      str(dates.annee((naissance or {}).get("date")) or "")]))

    # ------------------------------------------------------------ familles
    def parents_de_famille(self, f: dict) -> list[str]:
        return [h for h in (f.get("father_handle"), f.get("mother_handle")) if h]

    def enfants_de_famille(self, f: dict) -> list[str]:
        return [c["ref"] for c in f.get("child_ref_list") or [] if c.get("ref")]

    def membres(self, f: dict) -> int:
        return len(self.parents_de_famille(f)) + len(self.enfants_de_famille(f))

    def familles_de_parents(self, h: str) -> list[dict]:
        """Familles où h est enfant."""
        return [self.familles[f] for f in self.personnes[h].get("parent_family_list") or [] if f in self.familles]

    def familles_comme_parent(self, h: str) -> list[dict]:
        return [self.familles[f] for f in self.personnes[h].get("family_list") or [] if f in self.familles]

    def attributs(self, h: str) -> dict[str, str]:
        return {texte_type(a.get("type")): a.get("value", "")
                for a in self.personnes[h].get("attribute_list") or []}

    def evenement_famille(self, f: dict, type_: str) -> dict | None:
        for r in f.get("event_ref_list") or []:
            ev = self.evenements.get(r.get("ref"))
            if ev and texte_type(ev.get("type")) == type_:
                return ev
        return None

    def libelle_famille(self, f: dict, pour: str | None = None) -> str:
        parents = [self.nom(p) for p in self.parents_de_famille(f) if p != pour]
        enfants = [self.nom(e) for e in self.enfants_de_famille(f)]
        if not self.parents_de_famille(f):
            return "Frères et sœurs sans parents écrits : " + ", ".join(enfants)
        texte = ("avec " + " et ".join(parents)) if parents else "seul(e)"
        if enfants:
            texte += " — enfants : " + ", ".join(enfants)
        return texte

    # ------------------------------------------------------------ fiche
    def fiche(self, h: str) -> dict:
        f = self.fiche_sans_suggestions(h)
        f["suggestions"] = [s for s in self.suggestions()
                            if h in (s["enfant"], s["parent"], s["conjoint"], s.get("temoin"))]
        f["doublons"] = [d for d in self.doublons() if h in (d["garder"], d["retirer"])]
        return f

    def fiche_sans_suggestions(self, h: str) -> dict:
        p = self.personnes[h]
        n = p.get("primary_name") or {}
        parents, freres, conjoints, enfants = [], [], [], []
        vus_freres: set[str] = set()
        for f in self.familles_de_parents(h):
            for q in self.parents_de_famille(f):
                parents.append({**self.resume(q), "famille": f["handle"]})
            for e in self.enfants_de_famille(f):
                if e != h and e not in vus_freres and e in self.personnes:
                    vus_freres.add(e)
                    par_parents = bool(self.parents_de_famille(f))
                    # 0.5.2 : lien de fratrie sans parent commun écrit → les parents de l'autre, candidats au parent
                    # commun (« Demi-frère par … »)
                    candidats = [] if par_parents else [
                        {"poignee": q, "nom": self.nom(q)} for g in self.familles_de_parents(e)
                        for q in self.parents_de_famille(g) if q in self.personnes]
                    freres.append({**self.resume(e), "famille": f["handle"],
                                   "par_les_parents": par_parents, "demi_par": "", "parents_possibles": candidats})
        # 0.3.2 (choix du propriétaire) : demi-frères et sœurs montrés d'eux-mêmes — enfants d'une AUTRE famille d'un de
        # ses parents. Rien n'est écrit : le parent commun suffit.
        for f in self.familles_de_parents(h):
            for q in self.parents_de_famille(f):
                for g in self.familles_comme_parent(q):
                    if g["handle"] == f["handle"]:
                        continue
                    for e in self.enfants_de_famille(g):
                        if e != h and e not in vus_freres and e in self.personnes:
                            vus_freres.add(e)
                            freres.append({**self.resume(e), "famille": g["handle"], "par_les_parents": True,
                                           "demi_par": self.nom(q), "parents_possibles": []})
        for f in self.familles_comme_parent(h):
            autre = [q for q in self.parents_de_famille(f) if q != h]
            type_ = texte_type(f.get("type"))
            if autre:
                mariage, divorce = self.evenement_famille(f, "Marriage"), self.evenement_famille(f, "Divorce")
                conjoints.append({**self.resume(autre[0]), "famille": f["handle"],
                                  "en_couple": type_ == "Married",
                                  "mariage": self.evenement_vue(mariage), "divorce": self.evenement_vue(divorce)})
            for e in self.enfants_de_famille(f):
                if e in self.personnes:
                    enfants.append({**self.resume(e), "famille": f["handle"],
                                    "avec": self.nom(autre[0]) if autre else ""})
        attributs = self.attributs(h)
        return {
            **self.resume(h),
            "prenoms": n.get("first_name", ""),
            "nom_famille": " ".join(s.get("surname", "") for s in n.get("surname_list") or []).strip(),
            "surnom": n.get("nick", "") or "",
            "genre_code": p.get("gender", 2),
            "naissance_detail": self.evenement_vue(self.evenement(p, "birth_ref_index")),
            "deces_detail": self.evenement_vue(self.evenement(p, "death_ref_index")),
            "liens_maison": {k: attributs[k] for k in ATTRIBUTS_LIENS if attributs.get(k)},
            "parents": parents, "conjoints": conjoints, "enfants": enfants, "freres": freres,
            "familles_comme_parent": [{"famille": f["handle"], "libelle": self.libelle_famille(f, h)}
                                      for f in self.familles_comme_parent(h)],
        }

    # ------------------------------------------------------------ arbre 2D (0.6.0, tranche 3)
    def case(self, h: str, role: str) -> dict:
        r = self.resume(h)
        n, d = dates.annee_texte(r["naissance"]), dates.annee_texte(r["deces"])
        vie = f"{n} – {d}" if d else (n or ("†" if r["decede"] else ""))
        n_ = self.personnes[h].get("primary_name") or {}
        nom_famille = " ".join(s.get("surname", "") for s in n_.get("surname_list") or [] if s.get("surname"))
        return {"poignee": h, "nom": r["nom"], "prenoms": (n_.get("first_name") or "").strip(),
                "nom_famille": nom_famille.strip(), "genre": r["genre"], "vie": vie, "role": role,
                "immich": self.attributs(h).get("Immich") or ""}

    def autour(self, centre: str) -> dict:
        """Arbre de travail centré sur une personne (choix du propriétaire, 13/12/2026) : 2 générations au-dessus,
        2 en dessous ; sur la ligne du centre, ses frères et sœurs (demi compris) à gauche, ses conjoints à droite.
        Positions calculées ici : rangs (−2…+2) et ordre dans le rang ; l'écran place les cases sur une grille.
        Familles rendues pour tracer les traits (parents → enfants, couples)."""
        rangs: dict[int, list[dict]] = {r: [] for r in (-2, -1, 0, 1, 2)}
        vus: set[str] = set()

        def poser(rang: int, h: str, role: str) -> None:
            if h in self.personnes and h not in vus:
                vus.add(h)
                rangs[rang].append(self.case(h, role))

        # rang −1 : parents (par famille, père puis mère) ; rang −2 : leurs parents, dans le même ordre
        parents: list[str] = []
        for f in self.familles_de_parents(centre):
            for q in self.parents_de_famille(f):
                if q not in parents:
                    parents.append(q)
        for q in parents:
            for f in self.familles_de_parents(q):
                for gp in self.parents_de_famille(f):
                    poser(-2, gp, "grand-parent")
            poser(-1, q, "parent")
        # rang 0 : frères et sœurs (par les parents, puis demi), le centre, puis les conjoints
        fiche = self.fiche_sans_suggestions(centre)
        freres = sorted(fiche["freres"], key=lambda x: (dates.annee_texte(x["naissance"]) or "9999", x["nom"]))
        for x in freres:
            poser(0, x["poignee"], "demi" if x["demi_par"] else "frere")
        poser(0, centre, "centre")
        conjoints = [x["poignee"] for x in fiche["conjoints"]]
        for c in conjoints:
            poser(0, c, "conjoint")
        # rang +1 : enfants, par famille (dans l'ordre des conjoints, puis sans autre parent) ; rang +2 : leurs enfants
        enfants: list[str] = []
        familles = sorted(self.familles_comme_parent(centre), key=lambda f: next(
            (i for i, c in enumerate(conjoints) if c in self.parents_de_famille(f)), len(conjoints)))
        for f in familles:
            for e in self.enfants_de_famille(f):
                if e not in enfants:
                    enfants.append(e)
        for e in enfants:
            poser(1, e, "enfant")
        for e in enfants:
            for f in self.familles_comme_parent(e):
                for pe in self.enfants_de_famille(f):
                    poser(2, pe, "petit-enfant")
        rang_de = {c["poignee"]: r for r, cs in rangs.items() for c in cs}
        familles_vues = []
        for f in self.familles.values():
            ps = [q for q in self.parents_de_famille(f) if q in rang_de]
            es = [e for e in self.enfants_de_famille(f) if e in rang_de]
            if not ps:
                continue
            r = rang_de[ps[0]]
            es = [e for e in es if rang_de[e] == r + 1]
            couple = len(ps) == 2 and rang_de[ps[1]] == r and texte_type(f.get("type")) == "Married"
            if es or couple:
                familles_vues.append({"famille": f["handle"], "parents": [q for q in ps if rang_de[q] == r],
                                      "enfants": es, "couple": couple})
        return {"centre": centre, "rangs": {str(r): cs for r, cs in rangs.items()}, "familles": familles_vues}

    # ------------------------------------------------------------ À traiter (0.4.0)
    def noms_a_separer(self) -> list[dict]:
        """Personnes sans nom de famille dont le « prénom » contient plusieurs mots : la bascule n'a pas pu couper
        (nom pas en MAJUSCULES dans Treemich). Coupe proposée : le dernier mot devient le nom (à corriger sur place)."""
        sortie = []
        for h, p in self.personnes.items():
            n = p.get("primary_name") or {}
            if any((s.get("surname") or "").strip() for s in n.get("surname_list") or []):
                continue
            mots = (n.get("first_name") or "").split()
            if len(mots) < 2:
                continue
            sortie.append({"cle": f"nom|{h}", "poignee": h, "nom": self.nom(h),
                           "prenoms": " ".join(mots[:-1]), "nom_famille": mots[-1]})
        return sorted(sortie, key=lambda x: sans_accents(x["nom"]))

    def sans_genre(self) -> list[dict]:
        """0.12.0 (demande du propriétaire) : personnes dont Gramps ne connaît pas le genre (inconnu : 2). « Autre » (3) est un genre
        posé. Rien n'est déduit du prénom."""
        sortie = []
        for h, p in self.personnes.items():
            if p.get("gender", 2) in (0, 1, 3):
                continue
            r = self.resume(h)
            sortie.append({"cle": f"genre|{h}", "poignee": h, "nom": r["nom"], "naissance": r["naissance"], "deces": r["deces"]})
        return sorted(sortie, key=lambda x: (sans_accents(x["nom"]), x["poignee"]))

    def proches(self, a: str, b: str) -> bool:
        """Parent et enfant, ou conjoints, l'une de l'autre (dans une même famille)."""
        for f in self.familles.values():
            parents, enfants = self.parents_de_famille(f), self.enfants_de_famille(f)
            if (a in parents and b in enfants) or (b in parents and a in enfants) or (a in parents and b in parents):
                return True
        return False

    # ------------------------------------------------------------ doublons (0.5.0)
    def richesse(self, h: str) -> int:
        """Ce qu'une fiche sait : sert à proposer laquelle garder dans une fusion (la plus complète)."""
        p = self.personnes[h]
        n = p.get("primary_name") or {}
        f = self.fiche_sans_suggestions(h)
        points = sum(1 for x in (f["naissance_detail"]["date"], f["naissance_detail"]["lieu"], f["deces_detail"]["date"],
                                 f["deces_detail"]["lieu"], n.get("nick"), f["nom_famille"]) if x)
        points += 2 * len(f["liens_maison"]) + len(f["parents"]) + len(f["conjoints"]) + len(f["enfants"])
        points += 1 if p.get("gender", 2) != 2 else 0
        return points

    def doublons(self) -> list[dict]:
        """Paires probables (choix du propriétaire, 13/12/2026) : même nom, majuscules et accents ignorés — sauf si les deux
        ont une année de naissance et qu'elles diffèrent — ou même lien Immich. La fiche proposée à garder est la plus
        complète."""
        par_nom: dict[str, list[str]] = {}
        par_immich: dict[str, list[str]] = {}
        for h in self.personnes:
            par_nom.setdefault(" ".join(sans_accents(self.nom(h)).split()), []).append(h)
            im = self.attributs(h).get("Immich")
            if im:
                par_immich.setdefault(im, []).append(h)
        paires: dict[tuple, str] = {}
        for nom, hs in par_nom.items():
            if nom in ("", "sans nom") or len(hs) < 2:
                continue
            for i, a in enumerate(sorted(hs)):
                for b in sorted(hs)[i + 1:]:
                    na = dates.annee((self.evenement(self.personnes[a], "birth_ref_index") or {}).get("date"))
                    nb = dates.annee((self.evenement(self.personnes[b], "birth_ref_index") or {}).get("date"))
                    if na and nb and na != nb:
                        continue
                    paires[(a, b)] = "même nom"
        for hs in par_immich.values():
            for i, a in enumerate(sorted(hs)):
                for b in sorted(hs)[i + 1:]:
                    paires[(a, b)] = "même visage Immich" if (a, b) not in paires else "même nom et même visage Immich"
        sortie = []
        for (a, b), pourquoi in sorted(paires.items()):
            if self.proches(a, b):                  # 0.5.3 (Ultron) : un père et son fils de même nom
                continue
            garder, retirer = (a, b) if self.richesse(a) >= self.richesse(b) else (b, a)
            sortie.append({"cle": f"doublon|{a}|{b}", "pourquoi": pourquoi, "garder": garder, "retirer": retirer,
                           "fiches": [self._carte(garder), self._carte(retirer)]})
        return sortie

    def _carte(self, h: str) -> dict:
        f = self.fiche_sans_suggestions(h)
        liens = len(f["parents"]) + len(f["conjoints"]) + len(f["enfants"])
        return {**self.resume(h), "liens": liens, "liens_maison": sorted(f["liens_maison"]),
                "lieu_naissance": f["naissance_detail"]["lieu"], "surnom": f["surnom"]}

    # ------------------------------------------------------------ suggestions (0.3.2)
    def suggestions(self) -> list[dict]:
        """« Aussi l'enfant de C ? » : un enfant d'une famille où P est SEUL parent, alors que P est en couple
        (« Married ») avec C dans une autre famille. Accepter fait passer l'enfant dans la famille du couple.
        Liste de tout l'arbre (la tuile À traiter de la tranche 4 la reprendra)."""
        sortie = []
        for f in self.familles.values():
            parents = self.parents_de_famille(f)
            if len(parents) != 1:
                continue
            p = parents[0]
            for g in self.familles_comme_parent(p):
                autres = [c for c in self.parents_de_famille(g) if c != p]
                if g["handle"] == f["handle"] or texte_type(g.get("type")) != "Married" or not autres:
                    continue
                c = autres[0]
                for e in self.enfants_de_famille(f):
                    if e not in self.personnes or e in self.enfants_de_famille(g) or c not in self.personnes:
                        continue
                    sortie.append({"cle": f"{e}|{f['handle']}|{g['handle']}", "enfant": e, "parent": p,
                                   "conjoint": c, "depuis": f["handle"], "vers": g["handle"],
                                   "texte": f"{self.nom(e)} est-il aussi l'enfant de {self.nom(c)} ?",
                                   "detail": f"{self.nom(p)} et {self.nom(c)} sont en couple ; {self.nom(e)} n'a que "
                                             f"{self.nom(p)} comme parent écrit."})
        # 0.3.3 : frère ou sœur « sans parents écrits » (famille de fratrie venue de Treemich) d'une personne qui, elle,
        # a des parents écrits → « S est-il aussi l'enfant de P et C ? ». Accepter fait entrer S dans cette famille.
        vues: set[str] = set()
        for f0 in self.familles.values():
            if self.parents_de_famille(f0):
                continue
            enfants0 = [e for e in self.enfants_de_famille(f0) if e in self.personnes]
            for x in enfants0:
                for g in self.familles_de_parents(x):
                    parents = [q for q in self.parents_de_famille(g) if q in self.personnes]
                    if g["handle"] == f0["handle"] or not parents:
                        continue
                    for s in enfants0:
                        cle = f"{s}|{f0['handle']}|{g['handle']}"
                        if s == x or s in self.enfants_de_famille(g) or cle in vues:
                            continue
                        if any(self.parents_de_famille(h) for h in self.familles_de_parents(s)):
                            continue            # 0.5.3 (Ultron) : S a déjà ses parents (demi-frère : « Demi-frère par »)
                        vues.add(cle)
                        qui = " et ".join(self.nom(q) for q in parents)
                        sortie.append({"cle": cle, "enfant": s, "parent": parents[0],
                                       "conjoint": parents[1] if len(parents) > 1 else "", "temoin": x,
                                       "depuis": f0["handle"], "vers": g["handle"],
                                       "texte": f"{self.nom(s)} est-il aussi l'enfant de {qui} ?",
                                       "detail": f"{self.nom(s)} est écrit frère ou sœur de {self.nom(x)}, sans parents ; "
                                                 f"{self.nom(x)} a pour parents {qui}."})
        return sortie

    def trouver_lieu(self, nom: str) -> str | None:
        cible = sans_accents(nom)
        for h in sorted(self.lieux):
            if sans_accents(self.nom_lieu(h)) == cible:
                return h
        return None
