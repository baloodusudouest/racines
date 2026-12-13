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
                    freres.append({**self.resume(e), "famille": f["handle"],
                                   "par_les_parents": bool(self.parents_de_famille(f))})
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

    def trouver_lieu(self, nom: str) -> str | None:
        cible = sans_accents(nom)
        for h in sorted(self.lieux):
            if sans_accents(self.nom_lieu(h)) == cible:
                return h
        return None
