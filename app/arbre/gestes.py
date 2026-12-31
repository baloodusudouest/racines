"""Gestes de la tranche 2 : ajouter, modifier, relier, délier, supprimer — et Annuler.

Règles (docs/tranche-2.md, verdicts de Vision après l'épreuve d'Ultron du 13/12/2026) :
- chaque écriture relit son objet juste avant (ETag frais) ; un 412 au milieu d'un geste : ce qui est écrit est annulé,
  le geste est recalculé une fois ;
- un geste qui échoue au milieu est défait aussitôt, en UN envoi à Gramps (tout ou rien) ;
- un geste réussi va au registre des transactions (0.11.0 : et au Journal commun) avec toutes ses transactions ; Annuler les renvoie en un seul envoi, jamais forcé ;
- une question (« dans quelle famille ? ») est posée AVANT toute écriture ;
- après un geste, une famille à un seul membre est supprimée, une famille « Married » à un seul parent passe en
  « Unknown ».
"""
from __future__ import annotations

import copy
import threading
import uuid
from typing import Callable, ClassVar

from ..bascule.gramps import ErreurGramps, ObjetChange, Perime
from . import dates
from .transactions import ANNULE, DEPUIS_CARNET, PARTIEL, PERIME, Transactions
from .modele import Arbre, sans_accents, texte_type

FEMME, HOMME, INCONNU, AUTRE = 0, 1, 2, 3
NOUVELLE = "nouvelle"
ATTRIBUT_FUSION = "id fusionné"     # 0.5.0 : identifiant que carnet connaissait pour une fiche fusionnée (carnet 3.18)


class Refus(Exception):
    """Geste refusé avant toute écriture (ou défait en entier) : message pour le propriétaire."""

    def __init__(self, message: str, champ: str | None = None):
        super().__init__(message)
        self.champ = champ


class Choix(Exception):
    """Il faut que le propriétaire choisisse (une famille) : rien n'a été écrit."""

    def __init__(self, question: str, options: list[dict]):
        super().__init__(question)
        self.question, self.options = question, options


class LectureSeule(Exception):
    pass


_CALCULES = {"change", "_class", "backlinks", "extended", "profile", "formatted"}


def meme_objet(a, b) -> bool:
    """Deux états d'un objet Gramps sont-ils les mêmes ? Comme gramps.gen.merge.diff.diff_items : « change » ignoré ;
    les clés que l'API ajoute ou retire à la lecture (« _class », « extended »…) aussi, ainsi qu'une clé absente d'un
    côté et vide de l'autre."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in (set(a) | set(b)) - _CALCULES:
            if not meme_objet(a.get(k), b.get(k)):
                return False
        return True
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(meme_objet(x, y) for x, y in zip(a, b))
    vide = lambda x: x is None or (isinstance(x, (str, list, dict)) and not x)
    if vide(a) and vide(b):
        return True
    return a == b and type(a) is type(b)


def poignee() -> str:
    return uuid.uuid4().hex[:24]


def _date(texte: str | None, champ: str) -> dict | None:
    try:
        return dates.comprendre(texte)
    except dates.DateIncomprise as exc:
        raise Refus(str(exc), champ) from exc


DATE_VIDE = {"_class": "Date", "calendar": 0, "modifier": 0, "quality": 0, "dateval": [0, 0, 0, False],
             "text": "", "sortval": 0, "newyear": 0}


class Execution:
    """Les écritures d'un geste, avec leurs transactions mises bout à bout."""

    def __init__(self, gramps):
        self.g = gramps
        self.transactions: list[dict] = []

    def creer(self, objets: list[dict]) -> None:
        if objets:
            self.transactions += self.g.creer(objets)

    def maj(self, sorte: str, h: str, changer: Callable[[dict], None]) -> dict:
        """Relit l'objet, le change, l'écrit. 0.3.1 (vu le 13/12/2026 sur la vraie installation : 412 à chaque PUT) :
        selon la version de gramps-web-api, l'ETag d'un GET peut être celui du cache des requêtes (empreinte de la clé
        de cache) et non celui de l'objet ; le PUT répond alors 412 à tort. Sur 412, l'objet est relu : s'il n'a pas
        changé, il est écrit sans If-Match, et la transaction rendue doit montrer, comme état « old », exactement
        l'objet lu ; sinon ce PUT est défait aussitôt et le geste repart (Perime)."""
        objet, etag = self.g.lire_objet(sorte, h)
        lu = copy.deepcopy(objet)
        changer(objet)
        if self.g.etag_douteux:
            etag = ""
        try:
            transaction = self.g.modifier(sorte, objet, etag)
        except Perime:
            frais, _ = self.g.lire_objet(sorte, h)
            if not meme_objet(frais, lu) or frais.get("change") != lu.get("change"):
                raise                                  # vraie modification à côté : le geste repart
            self.g.etag_douteux = True                 # ETag inutilisable sur ce Gramps : contrôle par transaction
            transaction = self.g.modifier(sorte, objet, "")
        # 0.3.3 : la transaction rend l'objet sous sa forme BRUTE (types en objets {"_class", "string", "value"}),
        # pas sous la forme d'un GET (types en texte) : on compare l'horodatage « change » de l'objet remplacé à celui
        # de l'objet lu (toute écriture dans Gramps le change ; vu le 13/12/2026, la comparaison champ à champ de
        # 0.3.1 échouait toujours sur la vraie installation).
        ancien = next((x.get("old") for x in transaction
                       if x.get("handle") == h and x.get("type") == "update"), None)
        if ancien is None or ancien.get("change") != lu.get("change"):
            self.transactions += transaction            # 0.5.3 (Ultron) : suivie, donc défaite avec tout le geste
            raise Perime("L'objet a changé dans Gramps Web pendant l'écriture.")
        self.transactions += transaction
        return objet

    def suppr(self, sorte: str, h: str) -> None:
        self.transactions += self.g.supprimer(sorte, h)


class Atelier:
    def __init__(self, gramps, registre: Transactions, lecture_seule: bool = False, immich=None):
        self.g = gramps
        self.immich = immich            # 0.5.1 : lecture d'Immich (choix du visage dans une fusion), facultative
        self.registre = registre        # 0.11.0 : les transactions de chaque geste (le Journal commun est tenu par main.py)
        self.noter = None
        self.decrire = None        # 0.11.0 : ligne → {le, phrase} (posé par main)               # 0.11.0 : noter(ident, libelle) -> n° de ligne du Journal commun, posé par main.py
        self.lecture_seule = lecture_seule
        self.verrou = threading.Lock()

    # ================================================================ mécanique
    def _defaire(self, ex: Execution, libelle: str, personne: str) -> None:
        if not ex.transactions:
            return
        try:
            self.g.annuler(ex.transactions, f"Racines : défaire « {libelle} » (échec)")
            ex.transactions = []
        except ErreurGramps as exc:
            ident = self.registre.ajouter(libelle + " — écrit à moitié", personne, ex.transactions, PARTIEL)
            self._noter(ident)
            raise Refus(f"Le geste a échoué et n'a pas pu être défait ({exc}). Il est dans le Journal (Réglages) : "
                        "Annuler depuis là, ou corriger dans Gramps Web.") from exc

    def jouer(self, libelle: str, personne: str, calcul: Callable[[Arbre, Execution], str | None]) -> dict:
        if self.lecture_seule:
            raise LectureSeule("Mode lecture seule : rien n'a été écrit dans Gramps.")
        with self.verrou:
            for essai in (0, 1):
                arbre = Arbre.lire(self.g)
                ex = Execution(self.g)
                try:
                    montrer = calcul(arbre, ex)
                except Perime:
                    self._defaire(ex, libelle, personne)
                    if essai == 0:
                        continue
                    raise Refus("Gramps Web a changé deux fois pendant le geste : rien n'a été gardé. Réessaie.")
                except (Refus, Choix):
                    self._defaire(ex, libelle, personne)
                    raise
                except ErreurGramps as exc:
                    self._defaire(ex, libelle, personne)
                    raise Refus(f"{exc} Rien n'a été gardé.") from exc
                except Exception:                       # 0.5.3 (Ultron) : imprévu → ce qui est écrit est défait
                    self._defaire(ex, libelle, personne)
                    raise
                try:
                    ident = self.registre.ajouter(libelle, personne, ex.transactions) if ex.transactions else None
                except Exception as exc:                # noqa: BLE001 — 0.11.0 : un geste que le registre ne peut pas noter ne reste pas dans Gramps
                    self._defaire(ex, libelle, personne)
                    raise Refus("Racines n'a pas pu noter le geste dans son registre (le dossier de données refuse peut-être "
                                f"l'écriture : {exc}). Rien n'a été gardé dans Gramps.") from exc
                ligne = self._noter(ident)
                return {"geste": ident, "ligne": ligne, "libelle": libelle, "poignee": montrer, **self._decrire(ligne)}
        raise AssertionError("inatteignable")

    def _decrire(self, ligne: int | None) -> dict:
        """0.11.0 : `le` et `phrase` de la ligne du Journal, que l'écran renvoie à l'annulation (le Journal refuse une ligne qui a changé)."""
        if ligne is None or self.decrire is None:
            return {}
        try:
            return dict(self.decrire(ligne) or {})
        except Exception:               # noqa: BLE001
            return {}

    def _noter(self, ident: int | None) -> int | None:
        """0.11.0 : la ligne du Journal commun de ce geste (une panne du Journal n'empêche jamais le geste, déjà écrit : il
        sera repris au démarrage suivant)."""
        if ident is None or self.noter is None:
            return None
        try:
            return self.noter(ident)
        except Exception:               # noqa: BLE001
            return None

    def annuler(self, ident: int) -> dict:
        if self.lecture_seule:
            raise LectureSeule("Mode lecture seule : rien n'a été annulé dans Gramps.")
        with self.verrou:
            geste = self.registre.lire(ident)
            if not geste:
                raise Refus("Ce geste n'est plus connu de Racines : rien à annuler.")
            if geste["etat"] == ANNULE:
                raise Refus("Ce geste est déjà annulé.")
            if geste["etat"] == PERIME:
                raise Refus("Ce geste date d'avant une restauration de l'arbre : il ne peut plus être annulé.")
            self._cites_ailleurs(geste)
            try:
                self.g.annuler(geste["transactions"], f"Racines : annuler « {geste['libelle']} »")
            except ObjetChange as exc:
                raise Refus("Impossible d'annuler « " + geste["libelle"] + " » : une personne ou une famille de ce "
                            "geste a été modifiée depuis (dans Racines ou dans Gramps Web). Rien n'a été changé ; "
                            "annule d'abord les gestes plus récents, ou corrige à la main.") from exc
            except ErreurGramps as exc:
                raise Refus(f"{exc} Rien n'a été changé.") from exc
            try:
                self.registre.marquer(ident, ANNULE)
            except Exception as exc:        # noqa: BLE001 — 0.11.0 : Gramps a défait, le registre n'a pas pu le noter
                raise Refus("Défait dans Gramps, mais pas noté dans le registre de Racines "
                            f"({exc.__class__.__name__}) : ne recommence pas, il n'y a plus rien à défaire.") from exc
            return {"geste": ident, "libelle": geste["libelle"], "poignee": geste["personne"] or None}

    def _cites_ailleurs(self, geste: dict) -> None:
        """0.5.3 (Ultron) : Gramps annule un ajout par une suppression brute, sans nettoyer ce qui y renvoie. Un objet
        créé par ce geste (un lieu, une personne) et cité depuis par un objet que le geste n'a pas touché → refus."""
        ajoutes = {t["handle"] for t in geste["transactions"] if t.get("type") == "add"}
        touches = {t["handle"] for t in geste["transactions"]}
        if not ajoutes:
            return
        a = Arbre.lire(self.g)
        cites: dict[str, str] = {}
        for h, p in a.personnes.items():
            if h in touches:
                continue
            for r in (p.get("event_ref_list") or []):
                cites.setdefault(r.get("ref"), a.nom(h))
            for f in list(p.get("family_list") or []) + list(p.get("parent_family_list") or []):
                cites.setdefault(f, a.nom(h))
        for h, f in a.familles.items():
            if h in touches:
                continue
            for x in a.parents_de_famille(f) + a.enfants_de_famille(f) + \
                    [r.get("ref") for r in f.get("event_ref_list") or []]:
                cites.setdefault(x, a.libelle_famille(f))
        for h, e in a.evenements.items():
            if h not in touches and e.get("place"):
                cites.setdefault(e["place"], "un événement")
        repris = sorted({cites[x] for x in ajoutes if x in cites})
        if repris:
            raise Refus("Impossible d'annuler « " + geste["libelle"] + " » : ce qu'il a créé sert depuis ailleurs ("
                        + ", ".join(repris[:3]) + "). Annule d'abord les gestes plus récents.")

    # ================================================================ objets nouveaux
    @staticmethod
    def _genre(valeur, defaut: int = INCONNU) -> int:
        try:
            g = int(valeur)
        except (TypeError, ValueError):
            return defaut
        return g if g in (FEMME, HOMME, INCONNU, AUTRE) else defaut

    def _lieu(self, arbre: Arbre, nom: str, nouveaux: list[dict]) -> str:
        nom = (nom or "").strip()
        if not nom:
            return ""
        trouve = arbre.trouver_lieu(nom)
        if trouve:
            return trouve
        h = poignee()
        lieu = {"_class": "Place", "handle": h, "title": nom, "name": {"_class": "PlaceName", "value": nom}}
        arbre.lieux[h] = lieu            # un même nom tapé deux fois dans le geste : un seul lieu
        nouveaux.append(lieu)
        return h

    def _evenement(self, arbre: Arbre, type_: str, date: dict | None, lieu: str, nouveaux: list[dict]) -> dict:
        return {"_class": "Event", "handle": poignee(), "type": type_, "date": date or dict(DATE_VIDE),
                "place": self._lieu(arbre, lieu, nouveaux), "description": ""}

    def _nouvelle_personne(self, arbre: Arbre, d: dict) -> tuple[list[dict], str]:
        prenoms, nom = (d.get("prenoms") or "").strip(), (d.get("nom") or "").strip()
        if not prenoms and not nom:
            raise Refus("Il faut au moins un prénom ou un nom.", "prenoms")
        naissance = d.get("naissance") or {}
        deces = d.get("deces") or {}
        dn = _date(naissance.get("date"), "naissance")
        dd = _date(deces.get("date"), "deces")
        objets: list[dict] = []
        refs: list[dict] = []
        h = poignee()
        personne = {"_class": "Person", "handle": h, "gender": self._genre(d.get("genre")),
                    "primary_name": {"_class": "Name", "first_name": prenoms, "nick": (d.get("surnom") or "").strip(),
                                     "surname_list": [{"_class": "Surname", "surname": nom, "primary": True}]},
                    "attribute_list": [], "birth_ref_index": -1, "death_ref_index": -1}
        # 0.7.0 : lien Immich posé dès la création (ajout depuis un visage Immich ou un contact de carnet)
        immich = (d.get("immich") or "").strip()
        if immich:
            deja = [x for x in arbre.personnes if arbre.attributs(x).get("Immich") == immich]
            if deja:
                raise Refus(f"Ce visage Immich est déjà relié à {arbre.nom(deja[0])}.")
            personne["attribute_list"].append({"_class": "Attribute", "type": "Immich", "value": immich})
        if dn or (naissance.get("lieu") or "").strip():
            ev = self._evenement(arbre, "Birth", dn, naissance.get("lieu", ""), objets)
            objets.append(ev)
            personne["birth_ref_index"] = len(refs)        # POST /objects/ ne le calcule pas (Ultron 5)
            refs.append({"_class": "EventRef", "ref": ev["handle"], "role": "Primary"})
        if dd or (deces.get("lieu") or "").strip() or deces.get("decede"):
            ev = self._evenement(arbre, "Death", dd, deces.get("lieu", ""), objets)
            objets.append(ev)
            personne["death_ref_index"] = len(refs)
            refs.append({"_class": "EventRef", "ref": ev["handle"], "role": "Primary"})
        personne["event_ref_list"] = refs
        objets.append(personne)
        arbre.personnes[h] = personne
        return objets, h

    @staticmethod
    def _nouvelle_famille(pere: str | None, mere: str | None, enfants: list[str], type_: str = "Unknown") -> dict:
        return {"_class": "Family", "handle": poignee(), "father_handle": pere, "mother_handle": mere, "type": type_,
                "child_ref_list": [{"_class": "ChildRef", "ref": e} for e in enfants], "event_ref_list": []}

    @staticmethod
    def _cases(arbre: Arbre, a: str, b: str | None = None) -> tuple[str | None, str | None]:
        """Cases père / mère d'une nouvelle famille : une femme en mère si l'autre n'en est pas une ; sinon dans
        l'ordre (père d'abord). Gramps n'impose rien (Ultron 8)."""
        ga = arbre.personnes.get(a, {}).get("gender", INCONNU)
        if b is None:
            return (None, a) if ga == FEMME else (a, None)
        gb = arbre.personnes.get(b, {}).get("gender", INCONNU)
        if ga == FEMME and gb != FEMME:
            return b, a
        return a, b

    def _personne_cible(self, arbre: Arbre, ex: Execution, cible: str | None, nouvelle: dict | None,
                        h: str) -> str:
        if nouvelle:
            objets, c = self._nouvelle_personne(arbre, nouvelle)
            ex.creer(objets)
            return c
        if not cible or cible not in arbre.personnes:
            raise Refus("Choisis une personne de l'arbre, ou crée-la.")
        if cible == h:
            raise Refus("Une personne ne peut pas être reliée à elle-même.")
        return cible

    def _nettoyer(self, ex: Execution, familles: list[str]) -> None:
        """Après un geste : famille à un seul membre supprimée (avec ses événements), « Married » à un seul parent
        → « Unknown »."""
        for fh in dict.fromkeys(familles):
            arbre = Arbre.lire(self.g)
            f = arbre.familles.get(fh)
            if not f:
                continue
            if arbre.membres(f) <= 1:
                for r in f.get("event_ref_list") or []:
                    if r.get("ref") in arbre.evenements:
                        ex.suppr("events", r["ref"])
                ex.suppr("families", fh)
            elif texte_type(f.get("type")) == "Married" and len(arbre.parents_de_famille(f)) < 2:
                ex.maj("families", fh, lambda o: o.update(type="Unknown"))

    # ================================================================ gestes
    def creer(self, d: dict) -> dict:
        nom = f"{(d.get('prenoms') or '').strip()} {(d.get('nom') or '').strip()}".strip()

        def calcul(arbre: Arbre, ex: Execution) -> str:
            objets, h = self._nouvelle_personne(arbre, d)
            ex.creer(objets)
            return h
        r = self.jouer(f"Ajout de {nom or 'une personne'}", "", calcul)
        if r["geste"]:
            self._personne_du_geste(r)
        return r

    def _personne_du_geste(self, r: dict) -> None:
        """Le journal garde la poignée de la personne à rouvrir (création : connue après l'écriture)."""
        self.registre.poser_personne(r["geste"], r["poignee"] or "")

    def modifier(self, h: str, d: dict) -> dict:
        return self.jouer(f"Modification de {self._nom(h)}", h,
                          lambda arbre, ex: self._ecrire_identite(arbre, ex, h, d))

    def _ecrire_identite(self, arbre: Arbre, ex: Execution, h: str, d: dict) -> str:
        """Identité, naissance, décès d'une personne (rien n'est écrit si rien ne change)."""
        if h not in arbre.personnes:
            raise Refus("Cette personne n'est plus dans l'arbre.")
        p = arbre.personnes[h]
        nouveaux: list[dict] = []
        ajouts_refs: list[dict] = []
        for cle, type_, index in (("naissance", "Birth", "birth_ref_index"), ("deces", "Death", "death_ref_index")):
            if cle not in d:
                continue
            voulu = d.get(cle) or {}
            date = _date(voulu.get("date"), cle)
            lieu_txt = (voulu.get("lieu") or "").strip()
            garder = bool(date or lieu_txt or (cle == "deces" and voulu.get("decede")))
            ev = arbre.evenement(p, index)
            if ev and not garder:
                ex.suppr("events", ev["handle"])
            elif ev:
                lieu = self._lieu(arbre, lieu_txt, nouveaux)
                ex.creer(nouveaux)
                nouveaux = []
                avant = (dates.afficher(ev.get("date")), ev.get("place") or "")
                if avant != (dates.afficher(date), lieu):
                    def changer(o, date=date, lieu=lieu):
                        o["date"] = date or dict(DATE_VIDE)
                        o["place"] = lieu
                    ex.maj("events", ev["handle"], changer)
            elif garder:
                nouvel = self._evenement(arbre, type_, date, lieu_txt, nouveaux)
                ex.creer(nouveaux + [nouvel])
                nouveaux = []
                ajouts_refs.append({"_class": "EventRef", "ref": nouvel["handle"], "role": "Primary"})
        identite = {k: d[k] for k in ("prenoms", "nom", "surnom", "genre") if k in d}
        n0 = p.get("primary_name") or {}
        prenoms_final = (identite.get("prenoms", n0.get("first_name", "")) or "").strip()
        nom_final = (identite["nom"] or "").strip() if "nom" in identite else " ".join(
            s.get("surname", "") for s in n0.get("surname_list") or []).strip()
        # 0.12.0 : contrôlé seulement si le geste touche au nom ; poser le genre d'une personne sans nom est permis
        if ("prenoms" in identite or "nom" in identite) and not prenoms_final and not nom_final:
            raise Refus("Il faut au moins un prénom ou un nom.", "prenoms")

        def changer_personne(o: dict) -> None:
            n = o.setdefault("primary_name", {"_class": "Name"})
            if "prenoms" in identite:
                n["first_name"] = (identite["prenoms"] or "").strip()
            if "surnom" in identite:
                n["nick"] = (identite["surnom"] or "").strip()
            if "nom" in identite:
                liste = n.setdefault("surname_list", [])
                if liste:
                    liste[0]["surname"] = (identite["nom"] or "").strip()
                else:
                    liste.append({"_class": "Surname", "surname": (identite["nom"] or "").strip(),
                                  "primary": True})
            if "genre" in identite:
                o["gender"] = self._genre(identite["genre"], o.get("gender", INCONNU))
            o.setdefault("event_ref_list", []).extend(ajouts_refs)

        n = p.get("primary_name") or {}
        change = bool(ajouts_refs) or any([
            "prenoms" in identite and (identite["prenoms"] or "").strip() != n.get("first_name", ""),
            "surnom" in identite and (identite["surnom"] or "").strip() != (n.get("nick") or ""),
            "nom" in identite and (identite["nom"] or "").strip() != " ".join(
                s.get("surname", "") for s in n.get("surname_list") or []).strip(),
            "genre" in identite and self._genre(identite["genre"], p.get("gender")) != p.get("gender")])
        if change:
            ex.maj("people", h, changer_personne)
        return h

    def _nom(self, h: str) -> str:
        try:
            return Arbre.lire(self.g).nom(h)
        except ErreurGramps:
            return "une personne"

    # ---------------------------------------------------------------- relier
    def lier(self, h: str, type_: str, cible: str | None = None, nouvelle: dict | None = None,
             famille: str | None = None) -> dict:
        if type_ not in ("parent", "enfant", "conjoint", "frere"):
            raise Refus("Type de lien inconnu.")
        mots = {"parent": "d'un parent", "enfant": "d'un enfant", "conjoint": "d'un conjoint",
                "frere": "d'un frère ou d'une sœur"}

        def calcul(arbre: Arbre, ex: Execution) -> str:
            if h not in arbre.personnes:
                raise Refus("Cette personne n'est plus dans l'arbre.")
            # 1. Questions et refus, AVANT toute écriture
            plan = getattr(self, "_plan_" + type_)(arbre, h, cible, famille, nouvelle is not None)
            # 2. Écritures
            c = self._personne_cible(arbre, ex, cible, nouvelle, h)
            plan(ex, arbre, c)
            return h
        return self.jouer(f"{self._nom(h)} : ajout {mots[type_]}", h, calcul)

    def _verifier_cible(self, arbre: Arbre, h: str, cible: str | None, nouvelle: bool) -> None:
        if nouvelle:
            return
        if not cible or cible not in arbre.personnes:
            raise Refus("Choisis une personne de l'arbre, ou crée-la.")
        if cible == h:
            raise Refus("Une personne ne peut pas être reliée à elle-même.")

    def _options(self, arbre: Arbre, familles: list[dict], pour: str, libelle_nouvelle: str) -> list[dict]:
        return [{"valeur": f["handle"], "libelle": arbre.libelle_famille(f, pour)} for f in familles] + \
               [{"valeur": NOUVELLE, "libelle": libelle_nouvelle}]

    def _plan_parent(self, arbre: Arbre, e: str, cible, famille, nouvelle: bool):
        self._verifier_cible(arbre, e, cible, nouvelle)
        if cible and any(cible in arbre.parents_de_famille(f) for f in arbre.familles_de_parents(e)):
            raise Refus(f"{arbre.nom(cible)} est déjà parent de {arbre.nom(e)}.")
        candidates = [f for f in arbre.familles_de_parents(e) if len(arbre.parents_de_famille(f)) == 1]
        choisie = self._choisir(arbre, candidates, famille, e, "Avec quel autre parent ?",
                                "À part : seul parent nommé, sans l'autre",
                                direct=lambda: len(candidates) == 1 and arbre.enfants_de_famille(candidates[0]) == [e])

        def ecrire(ex: Execution, arbre: Arbre, p: str) -> None:
            if choisie:
                def entrer(o: dict) -> None:
                    if not o.get("father_handle"):
                        o["father_handle"] = p
                    elif not o.get("mother_handle"):
                        o["mother_handle"] = p
                    else:
                        raise Refus("Cette famille a déjà deux parents.")
                ex.maj("families", choisie, entrer)
                return choisie
            pere, mere = self._cases(arbre, p)
            nouvelle_f = self._nouvelle_famille(pere, mere, [e])
            ex.creer([nouvelle_f])
            return nouvelle_f["handle"]
        return ecrire

    def _plan_enfant(self, arbre: Arbre, p: str, cible, famille, nouvelle: bool):
        self._verifier_cible(arbre, p, cible, nouvelle)
        if cible and any(cible in arbre.enfants_de_famille(f) for f in arbre.familles_comme_parent(p)):
            raise Refus(f"{arbre.nom(cible)} est déjà enfant de {arbre.nom(p)}.")
        familles = arbre.familles_comme_parent(p)
        choisie = self._choisir(arbre, familles, famille, p, "Avec qui ?", "Sans autre parent",
                                direct=lambda: len(familles) == 1)

        def ecrire(ex: Execution, arbre: Arbre, e: str) -> str:
            if choisie:
                ex.maj("families", choisie,
                       lambda o: o.setdefault("child_ref_list", []).append({"_class": "ChildRef", "ref": e}))
                return choisie
            pere, mere = self._cases(arbre, p)
            nouvelle_f = self._nouvelle_famille(pere, mere, [e])
            ex.creer([nouvelle_f])
            return nouvelle_f["handle"]
        return ecrire

    def _plan_conjoint(self, arbre: Arbre, p: str, cible, famille, nouvelle: bool):
        self._verifier_cible(arbre, p, cible, nouvelle)
        communes = [f for f in arbre.familles_comme_parent(p) if cible and cible in arbre.parents_de_famille(f)]
        if any(texte_type(f.get("type")) == "Married" for f in communes):
            raise Refus(f"{arbre.nom(p)} et {arbre.nom(cible)} sont déjà en couple.")

        def ecrire(ex: Execution, arbre: Arbre, c: str) -> str:
            if communes:            # parents ensemble sans être en couple : la famille passe en couple (Ultron 7)
                ex.maj("families", communes[0]["handle"], lambda o: o.update(type="Married"))
                return communes[0]["handle"]
            pere, mere = self._cases(arbre, p, c)
            nouvelle_f = self._nouvelle_famille(pere, mere, [], "Married")
            ex.creer([nouvelle_f])
            return nouvelle_f["handle"]
        return ecrire

    def _plan_frere(self, arbre: Arbre, p: str, cible, famille, nouvelle: bool):
        self._verifier_cible(arbre, p, cible, nouvelle)
        familles = arbre.familles_de_parents(p)
        if cible and any(cible in arbre.enfants_de_famille(f) for f in familles):
            raise Refus(f"{arbre.nom(cible)} est déjà frère ou sœur de {arbre.nom(p)}.")
        choisie = self._choisir(arbre, familles, famille, p, "Frère ou sœur par quels parents ?",
                                "Sans parents écrits (famille de frères et sœurs à part)",
                                direct=lambda: len(familles) == 1)

        def ecrire(ex: Execution, arbre: Arbre, s: str) -> str:
            if choisie:
                ex.maj("families", choisie,
                       lambda o: o.setdefault("child_ref_list", []).append({"_class": "ChildRef", "ref": s}))
                return choisie
            nouvelle_f = self._nouvelle_famille(None, None, [p, s])
            ex.creer([nouvelle_f])
            return nouvelle_f["handle"]
        return ecrire

    def _choisir(self, arbre: Arbre, familles: list[dict], famille: str | None, pour: str, question: str,
                 libelle_nouvelle: str, direct: Callable[[], bool]) -> str | None:
        """La famille où écrire (None = nouvelle famille). Pose la question si c'est ambigu (Ultron 6)."""
        poignees = [f["handle"] for f in familles]
        if famille:
            if famille == NOUVELLE:
                return None
            if famille not in poignees:
                raise Refus("Cette famille ne convient plus (l'arbre a changé) : recommence.")
            return famille
        if not familles:
            return None
        if direct():
            return familles[0]["handle"]
        raise Choix(question, self._options(arbre, familles, pour, libelle_nouvelle))

    # ---------------------------------------------------------------- fiche enregistrée d'un coup (0.9.0)
    # Choix du propriétaire (18/12/2026) : « Modifier la fiche » met toute la fiche en brouillon (identité, mariages,
    # personnes ajoutées ou reliées, liens retirés) ; « Enregistrer » écrit tout en UN geste (un seul Annuler) ;
    # « avec qui ? » proposé par ligne, le propriétaire confirme. Règles et verdicts d'Ultron : docs/fiche-en-brouillon.md.
    LIBELLES_NOUVELLE: ClassVar[dict[str, str]] = {"parent": "À part : seul parent nommé, sans l'autre", "enfant": "Sans autre parent",
                         "frere": "Sans parents écrits (famille de frères et sœurs à part)"}
    MAX_AJOUTS = 30
    BROUILLON = "brouillon:"
    # type de la ligne → type de la ligne du brouillon qu'elle peut désigner comme « avec »
    AVEC_BROUILLON: ClassVar[dict[str, str]] = {"enfant": "conjoint", "parent": "parent", "frere": "parent"}
    ORDRE = ("conjoint", "parent", "enfant", "frere")

    def _familles_choix(self, arbre: Arbre, h: str, type_: str) -> tuple[list[dict], bool]:
        """Les familles où une ligne de ce type peut entrer, et si la seule est choisie d'office (comme _plan_*)."""
        if type_ == "parent":
            fs = [f for f in arbre.familles_de_parents(h) if len(arbre.parents_de_famille(f)) == 1]
            return fs, len(fs) == 1 and arbre.enfants_de_famille(fs[0]) == [h]
        if type_ == "enfant":
            fs = arbre.familles_comme_parent(h)
            return fs, len(fs) == 1
        if type_ == "frere":
            fs = arbre.familles_de_parents(h)
            return fs, len(fs) == 1
        return [], False

    def options_ajout(self, arbre: Arbre, h: str) -> dict:
        """Pour la fiche en brouillon : par type de lien, les choix « avec qui ? » et celui proposé d'office."""
        rendu = {}
        for type_ in ("parent", "enfant", "frere"):
            fs, direct = self._familles_choix(arbre, h, type_)
            options = self._options(arbre, fs, h, self.LIBELLES_NOUVELLE[type_])
            defaut = NOUVELLE if not fs else (fs[0]["handle"] if direct else None)
            rendu[type_] = {"options": options, "defaut": defaut}
        return rendu

    def _verifier_lot(self, arbre: Arbre, h: str, d: dict) -> tuple[list[dict], list[dict], list[dict]]:
        """Tout est vérifié AVANT la première écriture. Une erreur sur une ligne porte le champ « <id>.<champ> »."""
        if h not in arbre.personnes:
            raise Refus("Cette personne n'est plus dans l'arbre.")
        ajouts = [dict(a) for a in d.get("ajouts") or []]
        retraits = [dict(r) for r in d.get("retraits") or []]
        couples = [dict(c) for c in d.get("couples") or []]
        if len(ajouts) > self.MAX_AJOUTS:
            raise Refus(f"Au plus {self.MAX_AJOUTS} personnes d'un coup : enregistre, puis continue.")
        if d.get("identite"):
            ident = d["identite"]
            for cle in ("naissance", "deces"):
                _date((ident.get(cle) or {}).get("date"), cle)
            if "prenoms" in ident and "nom" in ident and \
                    not (ident.get("prenoms") or "").strip() and not (ident.get("nom") or "").strip():
                raise Refus("Il faut au moins un prénom ou un nom.", "prenoms")
        for c in couples:
            if c.get("famille") not in [f["handle"] for f in arbre.familles_comme_parent(h)]:
                raise Refus("Un des couples de la fiche n'est plus dans l'arbre : relis la fiche.")
            for cle in ("mariage", "divorce"):
                _date((c.get(cle) or {}).get("date"), cle)
        ids = [str(a.get("id") or "") for a in ajouts]
        if any(not i for i in ids) or len(set(ids)) != len(ids):
            raise Refus("Brouillon illisible (lignes sans identifiant) : recharge la page.")
        par_id = {a["id"]: a for a in ajouts}
        cibles: dict[str, str] = {}
        for a in ajouts:
            i, t = a["id"], a.get("type")
            if t not in self.ORDRE:
                raise Refus("Type de lien inconnu.")
            if a.get("nouvelle") and a.get("cible"):
                raise Refus("Une ligne ne peut pas être à la fois une nouvelle personne et une personne de l'arbre.")
            if a.get("nouvelle"):
                n = a["nouvelle"]
                if not (n.get("prenoms") or "").strip() and not (n.get("nom") or "").strip():
                    raise Refus("Il faut au moins un prénom ou un nom.", f"{i}.prenoms")
                try:
                    _date((n.get("naissance") or {}).get("date"), "naissance")
                except Refus as exc:
                    raise Refus(str(exc), f"{i}.naissance") from exc
            else:
                c = a.get("cible")
                if not c or c not in arbre.personnes:
                    raise Refus("Choisis une personne de l'arbre, ou crée-la.", f"{i}.cible")
                if c == h:
                    raise Refus("Une personne ne peut pas être reliée à elle-même.", f"{i}.cible")
                if c in cibles:
                    raise Refus(f"{arbre.nom(c)} est deux fois dans le brouillon.", f"{i}.cible")
                cibles[c] = i
            avec = a.get("avec")
            if t == "conjoint":
                a["avec"] = None
            elif not (isinstance(avec, str) and avec.startswith(self.BROUILLON)):
                fs, direct = self._familles_choix(arbre, h, t)
                poignees = [f["handle"] for f in fs]
                if avec in (None, ""):
                    if not fs:
                        a["avec"] = NOUVELLE
                    elif direct:
                        a["avec"] = poignees[0]
                    else:
                        raise Refus("Choisis « avec qui ? » pour cette ligne.", f"{i}.avec")
                elif avec != NOUVELLE and avec not in poignees:
                    raise Refus("Ce choix « avec qui ? » ne convient plus (l'arbre a changé) : relis la fiche.",
                                f"{i}.avec")
                if a.get("cible"):              # « déjà parent »… : refusé avant toute écriture
                    try:
                        getattr(self, "_plan_" + t)(arbre, h, a["cible"], a["avec"], False)
                    except Choix as exc:
                        raise Refus(str(exc), f"{i}.avec") from exc
                    except Refus as exc:
                        raise Refus(str(exc), f"{i}.cible") from exc
        # « avec » une autre ligne du brouillon, une fois les autres choix fixés
        for a in ajouts:
            i, t, avec = a["id"], a["type"], a.get("avec")
            if not (isinstance(avec, str) and avec.startswith(self.BROUILLON)):
                continue
            autre = par_id.get(avec[len(self.BROUILLON):])
            if not autre or autre is a or autre.get("type") != self.AVEC_BROUILLON[t]:
                raise Refus("Ce choix « avec qui ? » ne convient pas.", f"{i}.avec")
            if t == "parent":
                # paire simple : l'autre parent du brouillon est « à part », ou désigne celui-ci ; pas de trio
                if autre.get("avec") not in (NOUVELLE, self.BROUILLON + i) or \
                        any(x is not a and x.get("avec") == avec for x in ajouts if x["type"] == "parent"):
                    raise Refus("Deux parents au plus ensemble : mets l'autre « à part » ou choisis autrement.",
                                f"{i}.avec")
        for r in retraits:
            if r.get("type") not in self.ORDRE or r.get("autre") not in arbre.personnes:
                raise Refus("Un lien à retirer n'est plus dans l'arbre : relis la fiche.")
            if r.get("autre") in cibles:
                raise Refus(f"{arbre.nom(r['autre'])} est à la fois ajouté(e) et retiré(e) : garde un seul des deux.")
        return ajouts, retraits, couples

    def enregistrer_fiche(self, h: str, d: dict) -> dict:
        """Toute la fiche en un geste : identité, mariages, ajouts (dans l'ordre conjoints, parents, enfants, frères et
        sœurs), retraits. Arbre relu entre deux étapes ; une erreur défait tout (jouer)."""
        arbre0 = Arbre.lire(self.g)
        ajouts, retraits, couples = self._verifier_lot(arbre0, h, d)
        nom = arbre0.nom(h)

        def calcul(arbre: Arbre, ex: Execution) -> str:
            aj, re_, co = self._verifier_lot(arbre, h, d)   # l'arbre a pu changer depuis (second essai)
            if d.get("identite"):
                self._ecrire_identite(arbre, ex, h, d["identite"])
            for c in co:
                arbre = Arbre.lire(self.g)
                self._ecrire_couple(arbre, ex, c["famille"], c)
            famille_de: dict[str, str] = {}                 # ligne du brouillon → famille où elle a été écrite
            for type_ in self.ORDRE:
                lignes = [x for x in aj if x["type"] == type_]
                # une ligne « avec » une autre ligne passe après celles qui ne dépendent de rien
                lignes.sort(key=lambda x: isinstance(x.get("avec"), str) and x["avec"].startswith(self.BROUILLON))
                for a in lignes:
                    arbre = Arbre.lire(self.g)
                    avec = a.get("avec")
                    if isinstance(avec, str) and avec.startswith(self.BROUILLON):
                        autre = avec[len(self.BROUILLON):]
                        avec = famille_de.get(autre, NOUVELLE if type_ == "parent" else None)
                        if avec is None:
                            raise Refus("Ce choix « avec qui ? » ne convient pas.", f"{a['id']}.avec")
                    try:
                        plan = getattr(self, "_plan_" + type_)(arbre, h, a.get("cible"), avec,
                                                               bool(a.get("nouvelle")))
                        c = self._personne_cible(arbre, ex, a.get("cible"), a.get("nouvelle"), h)
                        famille_de[a["id"]] = plan(ex, arbre, c)
                    except Choix as exc:
                        raise Refus(str(exc), f"{a['id']}.avec") from exc
                    except Refus as exc:
                        if exc.champ:
                            raise Refus(str(exc), f"{a['id']}.{exc.champ}") from exc
                        raise Refus(str(exc), f"{a['id']}.cible") from exc
            for r in re_:
                arbre = Arbre.lire(self.g)
                self._ecrire_retrait(arbre, ex, h, r["type"], r["autre"], r.get("famille"))
            return h

        morceaux = []
        if d.get("identite") or couples:
            morceaux.append("identité")
        if ajouts:
            morceaux.append(f"{len(ajouts)} lien{'s' if len(ajouts) > 1 else ''} ajouté{'s' if len(ajouts) > 1 else ''}")
        if retraits:
            morceaux.append(f"{len(retraits)} retiré{'s' if len(retraits) > 1 else ''}")
        return self.jouer(f"Fiche de {nom} : " + (", ".join(morceaux) or "aucun changement"), h, calcul)

    # ---------------------------------------------------------------- délier
    def delier(self, h: str, type_: str, autre: str, famille: str | None = None) -> dict:
        if type_ not in ("parent", "enfant", "conjoint", "frere"):
            raise Refus("Type de lien inconnu.")

        def calcul(arbre: Arbre, ex: Execution) -> str:
            self._ecrire_retrait(arbre, ex, h, type_, autre, famille)
            return h
        noms = {"parent": "parent", "enfant": "enfant", "conjoint": "conjoint", "frere": "frère ou sœur"}
        arbre = Arbre.lire(self.g)
        libelle = (f"{arbre.nom(h) if h in arbre.personnes else 'Une personne'} : "
                   f"{arbre.nom(autre) if autre in arbre.personnes else 'une personne'} retiré(e) comme {noms[type_]}")
        return self.jouer(libelle, h, calcul)

    def _ecrire_retrait(self, arbre: Arbre, ex: Execution, h: str, type_: str, autre: str,
                        famille: str | None) -> None:
        if h not in arbre.personnes or autre not in arbre.personnes:
            raise Refus("Cette personne n'est plus dans l'arbre.")
        if type_ in ("parent", "enfant"):
            p, e = (autre, h) if type_ == "parent" else (h, autre)
            self._retirer_parent(arbre, ex, p, e, famille)
        elif type_ == "conjoint":
            self._retirer_conjoint(arbre, ex, h, autre, famille)
        elif type_ == "frere":
            self._retirer_frere(arbre, ex, h, autre)
        else:
            raise Refus("Type de lien inconnu.")

    def _retirer_parent(self, arbre: Arbre, ex: Execution, p: str, e: str, famille: str | None) -> None:
        familles = [f for f in arbre.familles_comme_parent(p) if e in arbre.enfants_de_famille(f)
                    and (not famille or f["handle"] == famille)]
        if not familles:
            raise Refus(f"{arbre.nom(p)} n'est pas parent de {arbre.nom(e)}.")
        f = familles[0]
        autres = [q for q in arbre.parents_de_famille(f) if q != p]
        ex.maj("families", f["handle"],
               lambda o: o.update(child_ref_list=[r for r in o.get("child_ref_list") or [] if r.get("ref") != e]))
        if autres:                    # E garde l'autre parent (Ultron 1)
            q = autres[0]
            seules = [g for g in arbre.familles_comme_parent(q)
                      if g["handle"] != f["handle"] and arbre.parents_de_famille(g) == [q]]
            if seules:
                ex.maj("families", seules[0]["handle"],
                       lambda o: o.setdefault("child_ref_list", []).append({"_class": "ChildRef", "ref": e}))
            else:
                pere, mere = self._cases(arbre, q)
                ex.creer([self._nouvelle_famille(pere, mere, [e])])
        self._nettoyer(ex, [f["handle"]])

    def _retirer_conjoint(self, arbre: Arbre, ex: Execution, p: str, c: str, famille: str | None) -> None:
        familles = [f for f in arbre.familles_comme_parent(p) if c in arbre.parents_de_famille(f)
                    and (not famille or f["handle"] == famille)]
        if not familles:
            raise Refus(f"{arbre.nom(p)} et {arbre.nom(c)} ne sont pas ensemble dans l'arbre.")
        for f in familles:
            for type_ in ("Marriage", "Divorce"):
                ev = arbre.evenement_famille(f, type_)
                if ev:
                    ex.suppr("events", ev["handle"])
            if arbre.enfants_de_famille(f):   # les deux restent parents, sans être en couple
                ex.maj("families", f["handle"], lambda o: o.update(type="Unknown"))
            else:
                ex.suppr("families", f["handle"])

    def _retirer_frere(self, arbre: Arbre, ex: Execution, p: str, s: str) -> None:
        communes = [f for f in arbre.familles_de_parents(p) if s in arbre.enfants_de_famille(f)]
        if not communes:
            raise Refus(f"{arbre.nom(p)} et {arbre.nom(s)} ne sont pas frère et sœur dans l'arbre.")
        if any(arbre.parents_de_famille(f) for f in communes):
            raise Refus("Ils sont frère et sœur par leurs parents : retire plutôt un lien parent.")
        for f in communes:
            ex.maj("families", f["handle"],
                   lambda o: o.update(child_ref_list=[r for r in o.get("child_ref_list") or [] if r.get("ref") != s]))
        self._nettoyer(ex, [f["handle"] for f in communes])

    # ---------------------------------------------------------------- suggestion acceptée (0.3.2)
    def rattacher(self, enfant: str, depuis: str, vers: str) -> dict:
        """« Aussi l'enfant de C ? » : l'enfant quitte la famille où P est seul parent et entre dans celle du couple."""
        def calcul(arbre: Arbre, ex: Execution) -> str:
            f, g = arbre.familles.get(depuis), arbre.familles.get(vers)
            if not f or not g or enfant not in arbre.enfants_de_famille(f) or enfant in arbre.enfants_de_famille(g):
                raise Refus("Cette suggestion ne convient plus (l'arbre a changé) : la fiche va se relire.")
            parents_f = arbre.parents_de_famille(f)
            seul_parent = len(parents_f) == 1 and parents_f[0] in arbre.parents_de_famille(g)
            # 0.3.3 : ou bien une fratrie sans parents dont un autre enfant est déjà dans la famille visée
            fratrie = not parents_f and arbre.parents_de_famille(g) and any(
                x != enfant and x in arbre.enfants_de_famille(g) for x in arbre.enfants_de_famille(f))
            if not (seul_parent or fratrie):
                raise Refus("Cette suggestion ne convient plus (l'arbre a changé) : la fiche va se relire.")
            ex.maj("families", vers,
                   lambda o: o.setdefault("child_ref_list", []).append({"_class": "ChildRef", "ref": enfant}))
            ex.maj("families", depuis, lambda o: o.update(
                child_ref_list=[r for r in o.get("child_ref_list") or [] if r.get("ref") != enfant]))
            self._nettoyer(ex, [depuis])
            return enfant
        arbre = Arbre.lire(self.g)
        g = arbre.familles.get(vers) or {}
        autres = [arbre.nom(x) for x in arbre.parents_de_famille(g)]
        nom = arbre.nom(enfant) if enfant in arbre.personnes else "Une personne"
        return self.jouer(f"{nom} : aussi l'enfant de {' et '.join(autres) or 'un couple'}", enfant, calcul)

    # ---------------------------------------------------------------- lien Immich posé sur une fiche (0.7.0)
    def poser_immich(self, h: str, immich: str) -> dict:
        def calcul(arbre: Arbre, ex: Execution) -> str:
            if h not in arbre.personnes:
                raise Refus("Cette personne n'est plus dans l'arbre.")
            autres = [x for x in arbre.personnes if x != h and arbre.attributs(x).get("Immich") == immich]
            if autres:
                raise Refus(f"Ce visage Immich est déjà relié à {arbre.nom(autres[0])}.")
            actuel = arbre.attributs(h).get("Immich")
            if actuel == immich:
                return h
            if actuel and self._visage_existe(actuel):
                raise Refus(f"{arbre.nom(h)} est déjà relié(e) à un autre visage Immich : s'il s'agit de la même "
                            "personne, fusionne d'abord les deux personnes dans Immich.")

            def poser(o: dict) -> None:
                # l'ancien visage (disparu d'Immich, fusionné là-bas) est remplacé
                o["attribute_list"] = [a for a in o.get("attribute_list") or [] if texte_type(a.get("type")) != "Immich"]
                o["attribute_list"].append({"_class": "Attribute", "type": "Immich", "value": immich})
            ex.maj("people", h, poser)
            return h
        return self.jouer(f"{self._nom(h)} : relié(e) à son visage Immich", h, calcul)

    def _visage_existe(self, pid: str) -> bool:
        """Le visage Immich existe-t-il encore ? Sans Immich lisible : on le croit (prudence)."""
        if self.immich is None:
            return True
        try:
            return bool(self.immich.personne(pid).get("existe", True))
        except Exception:                                    # noqa: BLE001
            return True

    # ---------------------------------------------------------------- demi-frère par un parent (0.5.2)
    def demi(self, h: str, frere: str, parent: str) -> dict:
        """Frère ou sœur écrit sans parent commun (fratrie venue de Treemich) : le propriétaire dit par quel parent de l'autre.
        Ce parent devient aussi parent de h (famille à part, h garde ses autres parents), puis le lien de fratrie en
        double est retiré : la fiche montre « demi-frère par … »."""
        def calcul(arbre: Arbre, ex: Execution) -> str:
            if h not in arbre.personnes or frere not in arbre.personnes or parent not in arbre.personnes:
                raise Refus("Cette personne n'est plus dans l'arbre.")
            if parent in (h, frere):
                raise Refus("Une personne ne peut pas être son propre parent.")
            if not any(parent in arbre.parents_de_famille(g) for g in arbre.familles_de_parents(frere)):
                raise Refus(f"{arbre.nom(parent)} n'est pas parent de {arbre.nom(frere)}.")
            fratries = [f for f in arbre.familles_de_parents(h)
                        if not arbre.parents_de_famille(f) and frere in arbre.enfants_de_famille(f)]
            if not fratries:
                raise Refus("Ce lien a déjà changé : la fiche va se relire.")
            if not any(parent in arbre.parents_de_famille(g) for g in arbre.familles_de_parents(h)):
                pere, mere = self._cases(arbre, parent)
                ex.creer([self._nouvelle_famille(pere, mere, [h])])
            for f in fratries:
                ex.maj("families", f["handle"], lambda o: o.update(
                    child_ref_list=[r for r in o.get("child_ref_list") or [] if r.get("ref") != frere]))
            self._nettoyer(ex, [f["handle"] for f in fratries])
            return h
        a = Arbre.lire(self.g)
        nom = lambda x: a.nom(x) if x in a.personnes else "une personne"
        return self.jouer(f"{nom(h)} : demi-frère ou demi-sœur de {nom(frere)} par {nom(parent)}", h, calcul)

    # ---------------------------------------------------------------- fusion (0.5.0)
    def _visage(self, ag: dict, ar: dict, choisi: str | None) -> str | None:
        """0.5.1 (vu le 13/12/2026 : fusion refusée, deux visages Immich différents, l'un n'existant plus dans Immich).
        Les deux fiches ont chacune un lien Immich différent : le visage gardé. Choisi par le propriétaire, ou seul encore connu
        d'Immich ; sinon question (rien n'est écrit)."""
        a, b = ag.get("Immich"), ar.get("Immich")
        if not (a and b and a != b):
            return None
        if choisi in (a, b):
            return choisi
        infos = {}
        if self.immich is not None:
            try:
                infos = {x: self.immich.personne(x) for x in (a, b)}
            except Exception:  # noqa: BLE001 — Immich injoignable : on demande sans les noms
                infos = {}
        vivants = [x for x in (a, b) if infos.get(x, {}).get("existe")]
        if infos and len(vivants) == 1:
            return vivants[0]
        def libelle(x, fiche):
            i = infos.get(x)
            if not i:
                return f"Visage Immich de la fiche {fiche} (Immich non lu)"
            if not i["existe"]:
                return f"Visage de la fiche {fiche} : introuvable dans Immich"
            return f"{i['nom'] or 'Visage sans nom'} (fiche {fiche})"
        raise Choix("Les deux fiches sont reliées à deux visages Immich différents : lequel garder ?",
                    [{"valeur": a, "libelle": libelle(a, "gardée"), "immich": a},
                     {"valeur": b, "libelle": libelle(b, "fusionnée"), "immich": b}])

    def fusionner(self, garder: str, retirer: str, immich: str | None = None) -> dict:
        """Deux fiches de la même personne → une seule (choix du propriétaire, 13/12/2026 : la plus complète, complétée par
        l'autre ; carnet suit la fusion). Racines fusionne lui-même, geste par geste, et non par la fusion de Gramps Web
        (`POST /people/<a>/merge/<b>` ne rend pas sa transaction : Annuler serait impossible) :
        1. familles où la fiche retirée est parent → la fiche gardée prend sa place ;
        2. familles où elle est enfant → la fiche gardée y entre (une seule fois) ;
        3. la fiche gardée reprend ce qui lui manque : naissance, décès, surnom, genre, liens Immich / carnet /
           treemich ; l'identifiant que carnet connaissait pour la fiche retirée est gardé en attribut « id fusionné »
           (carnet 3.18 le reconnaît) ;
        4. la fiche retirée est supprimée, ses événements orphelins aussi ;
        5. familles en double (mêmes parents) réunies ; familles à un seul membre supprimées."""
        def calcul(arbre: Arbre, ex: Execution) -> str:
            if garder == retirer or garder not in arbre.personnes or retirer not in arbre.personnes:
                raise Refus("Ces deux fiches ne sont plus dans l'arbre : la liste va se relire.")
            ag, ar = arbre.attributs(garder), arbre.attributs(retirer)
            if ag.get("carnet") and ar.get("carnet") and ag["carnet"] != ar["carnet"]:
                raise Refus("Fusion refusée : les deux fiches sont reliées à deux fiches carnet différentes.")
            if arbre.proches(garder, retirer):              # 0.5.3 (Ultron) : jamais parent de soi-même
                raise Refus("Fusion refusée : ces deux fiches sont parent et enfant, ou conjoints, l'une de l'autre. "
                            "Ce sont deux personnes ; si c'est une erreur de lien, retire d'abord le lien.")
            visage = self._visage(ag, ar, immich)          # question AVANT toute écriture
            pr = arbre.personnes[retirer]
            touchees = list(pr.get("family_list") or []) + list(pr.get("parent_family_list") or [])

            # 1. comme parent
            for fh in list(pr.get("family_list") or []):
                def remplacer(o: dict) -> None:
                    for cle in ("father_handle", "mother_handle"):
                        if o.get(cle) == retirer:
                            autre = o.get("mother_handle" if cle == "father_handle" else "father_handle")
                            o[cle] = None if autre == garder else garder
                ex.maj("families", fh, remplacer)
            # 2. comme enfant
            for fh in list(pr.get("parent_family_list") or []):
                def enfant(o: dict) -> None:
                    refs = o.get("child_ref_list") or []
                    deja = any(r.get("ref") == garder for r in refs)
                    o["child_ref_list"] = [r for r in refs if r.get("ref") != retirer] + \
                        ([] if deja else [{"_class": "ChildRef", "ref": garder}])
                ex.maj("families", fh, enfant)
            # 3. compléter la fiche gardée
            a = Arbre.lire(self.g)
            pg2, pr2 = a.personnes[garder], a.personnes[retirer]
            repris: set[str] = set()
            ajouts: list[dict] = []
            for index in ("birth_ref_index", "death_ref_index"):
                ev = a.evenement(pr2, index)
                if a.evenement(pg2, index) is None and ev:
                    ajouts.append({"_class": "EventRef", "ref": ev["handle"], "role": "Primary"})
                    repris.add(ev["handle"])
            nouveaux_attributs: list[dict] = []
            for cle in ("Immich", "carnet"):
                if ar.get(cle) and not ag.get(cle):
                    nouveaux_attributs.append({"_class": "Attribute", "type": cle, "value": ar[cle]})
            if ar.get("treemich") and not ag.get("treemich"):
                nouveaux_attributs.append({"_class": "Attribute", "type": "treemich", "value": ar["treemich"]})
                # 0.5.3 (Ultron) : carnet connaissait la fiche gardée par sa poignée ; elle devient « treemich »
                nouveaux_attributs.append({"_class": "Attribute", "type": ATTRIBUT_FUSION, "value": garder})
            else:
                nouveaux_attributs.append({"_class": "Attribute", "type": ATTRIBUT_FUSION,
                                           "value": ar.get("treemich") or retirer})
            for x in pr2.get("attribute_list") or []:          # fusions plus anciennes de la fiche retirée
                if texte_type(x.get("type")) == ATTRIBUT_FUSION:
                    nouveaux_attributs.append({"_class": "Attribute", "type": ATTRIBUT_FUSION, "value": x.get("value")})
            nick_r = ((pr2.get("primary_name") or {}).get("nick") or "").strip()
            genre_r = pr2.get("gender", INCONNU)

            def completer(o: dict) -> None:
                o.setdefault("event_ref_list", []).extend(ajouts)
                o.setdefault("attribute_list", []).extend(nouveaux_attributs)
                if visage:                                   # un seul lien Immich : celui choisi
                    o["attribute_list"] = [x for x in o["attribute_list"] if texte_type(x.get("type")) != "Immich"]
                    o["attribute_list"].append({"_class": "Attribute", "type": "Immich", "value": visage})
                n = o.setdefault("primary_name", {"_class": "Name"})
                if nick_r and not (n.get("nick") or "").strip():
                    n["nick"] = nick_r
                if o.get("gender", INCONNU) == INCONNU and genre_r != INCONNU:
                    o["gender"] = genre_r
            ex.maj("people", garder, completer)
            # 4. la fiche retirée, puis ses événements orphelins
            evenements = [r["ref"] for r in pr2.get("event_ref_list") or [] if r.get("ref") not in repris]
            ex.suppr("people", retirer)
            apres = Arbre.lire(self.g)
            cites = {r.get("ref") for o in list(apres.personnes.values()) + list(apres.familles.values())
                     for r in o.get("event_ref_list") or []}
            for ev in evenements:
                if ev in apres.evenements and ev not in cites:
                    ex.suppr("events", ev)
            # 5. familles en double, familles vides
            self._dedoubler(ex, garder)
            self._nettoyer(ex, touchees)
            return garder
        a = Arbre.lire(self.g)
        noms = " et ".join(a.nom(x) if x in a.personnes else "une fiche" for x in (garder, retirer))
        return self.jouer(f"Fusion de {noms}", garder, calcul)

    def _dedoubler(self, ex: Execution, h: str) -> None:
        """Réunit les familles qui ont exactement les mêmes parents, autour de h (comme parent ou comme enfant)."""
        for _ in range(10):
            a = Arbre.lire(self.g)
            if h not in a.personnes:
                return
            familles = a.familles_comme_parent(h) + a.familles_de_parents(h)
            groupes: dict[frozenset, list[dict]] = {}
            for f in familles:
                groupes.setdefault(frozenset(a.parents_de_famille(f)), [])
                if f not in groupes[frozenset(a.parents_de_famille(f))]:
                    groupes[frozenset(a.parents_de_famille(f))].append(f)
            # 0.5.3 (Ultron) : seulement deux parents identiques ; les familles d'un seul parent restent « à part »
            double = next(((cle, fs) for cle, fs in groupes.items() if len(fs) > 1 and len(cle) == 2), None)
            if not double:
                return
            fa, fb = double[1][0], double[1][1]
            enfants = [e for e in a.enfants_de_famille(fb) if e not in a.enfants_de_famille(fa)]
            # un événement de la seconde famille est supprimé seulement s'il double un événement de même type ET de même
            # date dans la première ; sinon il est gardé (deux mariages aux dates différentes : les deux restent)
            def signature(ref):
                e = a.evenements.get(ref.get("ref")) or {}
                return (texte_type(e.get("type")), dates.afficher(e.get("date")))
            deja = {signature(r) for r in fa.get("event_ref_list") or []}
            deplaces = [r for r in fb.get("event_ref_list") or [] if signature(r) not in deja]
            restants = [r.get("ref") for r in fb.get("event_ref_list") or [] if r not in deplaces]
            marie = "Married" in (texte_type(fa.get("type")), texte_type(fb.get("type")))
            ex.maj("families", fb["handle"], lambda o: o.update(
                child_ref_list=[], event_ref_list=[r for r in o.get("event_ref_list") or [] if r.get("ref") in restants]))

            def reunir(o: dict) -> None:
                o.setdefault("child_ref_list", []).extend({"_class": "ChildRef", "ref": e} for e in enfants)
                o.setdefault("event_ref_list", []).extend(deplaces)
                if marie:
                    o["type"] = "Married"
            ex.maj("families", fa["handle"], reunir)
            for ev in restants:
                if ev in a.evenements:
                    ex.suppr("events", ev)
            ex.suppr("families", fb["handle"])

    def ecarter_doublon(self, cle: str) -> None:
        self.registre.ecarter(cle)

    # ---------------------------------------------------------------- couple
    def couple(self, famille: str, d: dict) -> dict:
        def calcul(arbre: Arbre, ex: Execution) -> str | None:
            self._ecrire_couple(arbre, ex, famille, d)
            return d.get("personne")
        arbre = Arbre.lire(self.g)
        f = arbre.familles.get(famille) or {}
        noms = " et ".join(arbre.nom(x) for x in arbre.parents_de_famille(f)) if f else "un couple"
        return self.jouer(f"Mariage et divorce de {noms}", d.get("personne") or "", calcul)

    def _ecrire_couple(self, arbre: Arbre, ex: Execution, famille: str, d: dict) -> None:
        """Mariage et divorce d'une famille (date + lieu ; vider retire l'événement)."""
        f = arbre.familles.get(famille)
        if not f:
            raise Refus("Ce couple n'est plus dans l'arbre.")
        nouveaux: list[dict] = []
        ajouts: list[dict] = []
        for cle, type_ in (("mariage", "Marriage"), ("divorce", "Divorce")):
            if cle not in d:
                continue
            voulu = d.get(cle) or {}
            date = _date(voulu.get("date"), cle)
            lieu_txt = (voulu.get("lieu") or "").strip()
            ev = arbre.evenement_famille(f, type_)
            if ev and not (date or lieu_txt):
                ex.suppr("events", ev["handle"])
            elif ev:
                lieu = self._lieu(arbre, lieu_txt, nouveaux)
                ex.creer(nouveaux)
                nouveaux = []
                if (dates.afficher(ev.get("date")), ev.get("place") or "") != (dates.afficher(date), lieu):
                    def changer(o, date=date, lieu=lieu):
                        o["date"] = date or dict(DATE_VIDE)
                        o["place"] = lieu
                    ex.maj("events", ev["handle"], changer)
            elif date or lieu_txt:
                nouvel = self._evenement(arbre, type_, date, lieu_txt, nouveaux)
                ex.creer(nouveaux + [nouvel])
                nouveaux = []
                ajouts.append({"_class": "EventRef", "ref": nouvel["handle"], "role": "Family"})
        if ajouts or (texte_type(f.get("type")) != "Married" and d.get("mariage")):
            def changer_famille(o):
                o.setdefault("event_ref_list", []).extend(ajouts)
                if len(arbre.parents_de_famille(f)) == 2:
                    o["type"] = "Married"
            ex.maj("families", famille, changer_famille)

    # ---------------------------------------------------------------- demandé par carnet (0.13.0)
    def nom_depuis_carnet(self, h: str, attendu: str, prenoms: str, nom: str) -> dict:
        """Le nom choisi dans l'« À traiter » de carnet. `attendu` : le nom de l'arbre que le propriétaire avait sous les yeux,
        comparé dans le geste (sous le verrou) : s'il a changé, rien n'est écrit. Ni prénom ni nom vide : rien ne s'efface d'ici."""
        prenoms, nom = " ".join((prenoms or "").split()), " ".join((nom or "").split())
        if not prenoms or not nom:
            raise Refus("Il faut un prénom et un nom.")

        def calcul(arbre: Arbre, ex: Execution) -> str:
            p = arbre.personnes.get(h)
            if not p:
                raise Refus("Cette personne n'est plus dans l'arbre.")
            n = p.get("primary_name") or {}
            familles = [s.get("surname", "") for s in n.get("surname_list") or [] if s.get("surname")]
            if (n.get("first_name", ""), familles) == (prenoms, [nom]):
                return h                                    # déjà écrit : rien à faire
            if len(n.get("surname_list") or []) > 1:
                raise Refus("Cette personne a plusieurs noms de famille dans l'arbre : corrige-la dans Racines.")
            actuel = " ".join(x for x in [n.get("first_name", ""), *familles] if x).strip()
            if actuel != (attendu or "").strip():
                raise Refus("Le nom a changé dans l'arbre depuis l'affichage : rien n'a été écrit.")
            return self._ecrire_identite(arbre, ex, h, {"prenoms": prenoms, "nom": nom})
        return self.jouer(f"Nom de {prenoms} {nom} corrigé{DEPUIS_CARNET}", h, calcul)

    def mariage_depuis_carnet(self, a: str, b: str, date: str) -> dict:
        """La date de mariage d'un couple qui n'en a pas dans l'arbre. Remplir, jamais écraser : une autre date déjà là est gardée."""
        voulue = _date(date, "mariage")
        if not voulue:
            raise Refus("Il faut une date de mariage.", "mariage")

        def calcul(arbre: Arbre, ex: Execution) -> str:
            couples = [f for f in arbre.familles.values()
                       if a != b and set(arbre.parents_de_famille(f)) == {a, b} and texte_type(f.get("type")) == "Married"]
            if not couples:
                raise Refus("Ce couple n'est plus dans l'arbre.")
            if len(couples) > 1:
                raise Refus("Ce couple est deux fois dans l'arbre : corrige-le dans Racines.")
            ev = arbre.evenement_famille(couples[0], "Marriage")
            actuelle = dates.afficher(ev.get("date")) if ev else ""
            if actuelle == dates.afficher(voulue):
                return a                                    # déjà écrite : rien à faire
            if actuelle:
                raise Refus(f"L'arbre a déjà une date de mariage pour ce couple ({actuelle}) : rien n'a été écrit.")
            self._ecrire_couple(arbre, ex, couples[0]["handle"],
                                {"mariage": {"date": date, "lieu": arbre.nom_lieu(ev.get("place")) if ev else ""}})
            return a
        arbre = Arbre.lire(self.g)
        return self.jouer(f"Mariage de {arbre.nom(a)} et {arbre.nom(b)}{DEPUIS_CARNET}", a, calcul)

    # ---------------------------------------------------------------- supprimer
    def supprimer(self, h: str, confirmation: str) -> dict:
        arbre = Arbre.lire(self.g)
        if h not in arbre.personnes:
            raise Refus("Cette personne n'est plus dans l'arbre.")
        nom = arbre.nom(h)
        if sans_accents(confirmation) != sans_accents(nom):
            raise Refus(f"Pour supprimer, tape exactement « {nom} ».", "confirmation")

        def calcul(arbre: Arbre, ex: Execution) -> None:
            p = arbre.personnes.get(h)
            if not p:
                raise Refus("Cette personne n'est plus dans l'arbre.")
            familles = list(p.get("family_list") or []) + list(p.get("parent_family_list") or [])
            evenements = [r["ref"] for r in p.get("event_ref_list") or [] if r.get("ref")]
            ex.suppr("people", h)                       # d'abord la personne (Ultron 9)
            apres = Arbre.lire(self.g)
            cites = {r.get("ref") for o in list(apres.personnes.values()) + list(apres.familles.values())
                     for r in o.get("event_ref_list") or []}
            for ev in evenements:                       # puis ses événements devenus orphelins
                if ev in apres.evenements and ev not in cites:
                    ex.suppr("events", ev)
            self._nettoyer(ex, familles)                # puis les familles à un seul membre
            return None
        return self.jouer(f"Suppression de {nom}", h, calcul)

    def bilan_suppression(self, h: str) -> dict:
        """Ce qui part avec la personne : montré avant la confirmation."""
        arbre = Arbre.lire(self.g)
        if h not in arbre.personnes:
            raise Refus("Cette personne n'est plus dans l'arbre.")
        fiche = arbre.fiche(h)
        liens = len(fiche["parents"]) + len(fiche["conjoints"]) + len(fiche["enfants"]) + \
            len([f for f in fiche["freres"] if not f["par_les_parents"]])
        return {"nom": fiche["nom"], "liens": liens, "liens_maison": fiche["liens_maison"]}
