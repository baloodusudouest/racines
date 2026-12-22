"""Faux Gramps Web pour la tranche 2 : un petit arbre en mémoire qui suit le code de gramps-web-api 3.x.

Relevé dans gramps-web-api (gramps_webapi/api/resources) et Gramps 6.0, et imité ici :
- GET /api/<sorte>/ : toute la liste ; GET /api/<sorte>/<poignée> : l'objet, avec un ETag (sha256 de l'objet)
  seulement quand la requête n'a aucun paramètre (base.py, `is_plain`) ;
- POST /api/<sorte>/ et POST /api/objects/ : ajout (refus si la poignée existe), gramps_id donné s'il manque
  (« I0001 »…), une famille ajoutée met à jour `family_list` / `parent_family_list` de ses membres
  (util.add_family_update_refs) ; réponse = la transaction (liste {type, handle, _class, old, new}) ;
- PUT /api/<sorte>/<poignée> : 412 si If-Match ne correspond pas ; une famille modifiée met à jour ses membres
  (update_family_update_refs) ; une personne voit ses `birth_ref_index` / `death_ref_index` recalculés
  (set_birth_death_index) ;
- DELETE /api/<sorte>/<poignée> : une personne sort de ses familles, une famille restée sans aucun membre est
  supprimée (Gramps, delete_person_from_database) ; un événement sort des personnes et familles qui le citent
  (delete.py, delete_event) ; une famille sort des listes de ses membres (delete_family) ;
- POST /api/transactions/?undo=true : la transaction inversée, appliquée telle quelle (sans mettre à jour les
  références), tout ou rien ; sans `force`, refus 400 « Object has changed » si l'état « old » d'un objet ne
  correspond plus (tasks.old_unchanged, diff_items ignore la clé « change »).
Arbre INVENTÉ (dépôt public).
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import time

import httpx

SORTES = {"people": "Person", "families": "Family", "events": "Event", "places": "Place"}
CLASSES = {v: k for k, v in SORTES.items()}
PREFIXES = {"Person": "I", "Family": "F", "Event": "E", "Place": "P"}

DEFAUTS = {
    "Person": {"gramps_id": "", "gender": 2, "primary_name": {}, "alternate_names": [], "event_ref_list": [],
               "family_list": [], "parent_family_list": [], "attribute_list": [], "birth_ref_index": -1,
               "death_ref_index": -1, "private": False, "change": 0},
    "Family": {"gramps_id": "", "father_handle": None, "mother_handle": None, "child_ref_list": [],
               "event_ref_list": [], "type": "Unknown", "attribute_list": [], "private": False, "change": 0},
    "Event": {"gramps_id": "", "type": "", "date": {"_class": "Date", "dateval": [0, 0, 0, False], "modifier": 0,
                                                    "quality": 0, "sortval": 0},
              "place": "", "description": "", "private": False, "change": 0},
    "Place": {"gramps_id": "", "title": "", "name": {"_class": "PlaceName", "value": ""}, "lat": "", "long": "",
              "private": False, "change": 0},
}


def _sans_change(o):
    if isinstance(o, dict):
        return {k: _sans_change(v) for k, v in o.items() if k != "change"}
    if isinstance(o, list):
        return [_sans_change(v) for v in o]
    return o


CLES_TYPE = {"type", "role", "gender_type"}


def _brut(o):
    """Forme brute de Gramps 6 (transactions) : chaque type en objet {"_class", "string", "value"}."""
    if isinstance(o, dict):
        return {k: ({"_class": "GrampsType", "string": v, "value": -1} if k in CLES_TYPE and isinstance(v, str)
                    else _brut(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [_brut(v) for v in o]
    return o


def _net(o):
    """Forme rendue par un GET : types en texte."""
    if isinstance(o, dict):
        if o.get("_class") == "GrampsType":
            return o.get("string", "")
        return {k: _net(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_net(v) for v in o]
    return o


def empreinte(o: dict) -> str:
    return hashlib.sha256(json.dumps(o, sort_keys=True).encode()).hexdigest()


class GrampsMemoire:
    def __init__(self):
        self.objets: dict[str, dict[str, dict]] = {c: {} for c in SORTES.values()}
        self.compteurs = {c: 0 for c in SORTES.values()}
        self.appels: list[tuple[str, str]] = []     # (méthode, chemin) : pour prouver la lecture seule
        self.refuser_prochain: str | None = None     # « PUT », « POST », « DELETE » : une erreur 500 au prochain appel
        self.etag_de_cache = False                    # imite le Gramps du 13/12/2026 : ETag du GET = clé de cache
        self._horloge = 1_700_000_000

    # -------------------------------------------------------------- outils des tests
    def instantane(self) -> dict:
        return _sans_change(copy.deepcopy(self.objets))

    def ecritures(self) -> list[tuple[str, str]]:
        return [a for a in self.appels if a[0] != "GET" and a[1] != "/api/token/"]

    def semer(self, objets: list[dict]) -> None:
        """Pose un arbre de départ comme le ferait POST /api/objects/."""
        txn: list[dict] = []
        for o in objets:
            self._ajouter(copy.deepcopy(o), txn)

    # -------------------------------------------------------------- mécanique de Gramps
    def _tic(self) -> int:
        self._horloge += 1
        return self._horloge

    def _ecrire(self, classe: str, poignee: str, nouveau: dict | None, txn: list, type_: str) -> None:
        ancien = copy.deepcopy(self.objets[classe].get(poignee))
        if nouveau is None:
            self.objets[classe].pop(poignee, None)
        else:
            nouveau["change"] = self._tic()
            self.objets[classe][poignee] = nouveau
        # 0.3.3 : comme le vrai (transaction_to_json → remove_object), la transaction rend les objets sous leur forme
        # BRUTE de Gramps 6 : un type y est un objet {"_class", "string", "value"}, pas le texte rendu par un GET.
        txn.append({"type": type_, "handle": poignee, "_class": classe, "old": _brut(ancien),
                    "new": _brut(copy.deepcopy(nouveau))})

    def _completer(self, o: dict) -> dict:
        classe = o["_class"]
        plein = copy.deepcopy(DEFAUTS[classe])
        plein.update(o)
        if not plein["gramps_id"]:
            self.compteurs[classe] += 1
            plein["gramps_id"] = f"{PREFIXES[classe]}{self.compteurs[classe]:04d}"
        return plein

    def _personne(self, poignee: str) -> dict:
        if poignee not in self.objets["Person"]:
            raise _Erreur(422, f"Family references a person that does not exist: {poignee}")
        return copy.deepcopy(self.objets["Person"][poignee])

    def _ajouter(self, o: dict, txn: list) -> None:
        classe = o["_class"]
        if o.get("handle") in self.objets[classe]:
            raise _Erreur(400, "Error while adding object")
        if not o.get("handle"):
            o["handle"] = hashlib.sha1(f"{classe}{time.time_ns()}{len(txn)}".encode()).hexdigest()[:20]
        plein = self._completer(o)
        if classe == "Family":
            for h in (plein.get("father_handle"), plein.get("mother_handle")):
                if h:
                    p = self._personne(h)
                    if plein["handle"] not in p["family_list"]:
                        p["family_list"].append(plein["handle"])
                    self._ecrire("Person", h, p, txn, "update")
            for ref in plein["child_ref_list"]:
                p = self._personne(ref["ref"])
                if plein["handle"] not in p["parent_family_list"]:
                    p["parent_family_list"].append(plein["handle"])
                self._ecrire("Person", ref["ref"], p, txn, "update")
        self._ecrire(classe, plein["handle"], plein, txn, "add")

    def _indices(self, p: dict) -> None:
        """set_birth_death_index : premier événement de naissance / décès en rôle « Primary »."""
        p["birth_ref_index"] = p["death_ref_index"] = -1
        for i, r in enumerate(p.get("event_ref_list") or []):
            ev = self.objets["Event"].get(r.get("ref"))
            if not ev or r.get("role", "Primary") != "Primary":
                continue
            if ev["type"] == "Birth" and p["birth_ref_index"] < 0:
                p["birth_ref_index"] = i
            if ev["type"] == "Death" and p["death_ref_index"] < 0:
                p["death_ref_index"] = i

    def _modifier(self, o: dict, txn: list) -> None:
        classe = o["_class"]
        ancien = self.objets[classe][o["handle"]]
        if classe == "Family":
            for cle in ("father_handle", "mother_handle"):
                avant, apres = ancien.get(cle), o.get(cle)
                if avant != apres:
                    if avant and avant in self.objets["Person"]:
                        p = self._personne(avant)
                        p["family_list"].remove(o["handle"])
                        self._ecrire("Person", avant, p, txn, "update")
                    if apres:
                        p = self._personne(apres)
                        p["family_list"].append(o["handle"])
                        self._ecrire("Person", apres, p, txn, "update")
            avant = {r["ref"] for r in ancien["child_ref_list"]}
            apres = {r["ref"] for r in o.get("child_ref_list") or []}
            for h in sorted(avant - apres):
                if h in self.objets["Person"]:
                    p = self._personne(h)
                    p["parent_family_list"].remove(o["handle"])
                    self._ecrire("Person", h, p, txn, "update")
            for h in sorted(apres - avant):
                p = self._personne(h)
                p["parent_family_list"].append(o["handle"])
                self._ecrire("Person", h, p, txn, "update")
        if classe == "Person":
            self._indices(o)
        self._ecrire(classe, o["handle"], o, txn, "update")

    def _vide(self, f: dict) -> bool:
        return not f.get("father_handle") and not f.get("mother_handle") and not f.get("child_ref_list")

    def _supprimer(self, classe: str, poignee: str, txn: list) -> None:
        if classe == "Person":
            p = self.objets["Person"][poignee]
            for fh in list(p["family_list"]):
                f = copy.deepcopy(self.objets["Family"][fh])
                if f.get("father_handle") == poignee:
                    f["father_handle"] = None
                else:
                    f["mother_handle"] = None
                self._fin_famille(f, txn)
            for fh in list(p["parent_family_list"]):
                f = copy.deepcopy(self.objets["Family"][fh])
                f["child_ref_list"] = [r for r in f["child_ref_list"] if r["ref"] != poignee]
                self._fin_famille(f, txn)
        elif classe == "Event":
            for c in ("Person", "Family"):
                for h, o in list(self.objets[c].items()):
                    refs = o.get("event_ref_list") or []
                    if any(r["ref"] == poignee for r in refs):
                        o2 = copy.deepcopy(o)
                        o2["event_ref_list"] = [r for r in refs if r["ref"] != poignee]
                        if c == "Person":
                            self._indices_sans(o2, poignee)
                        self._ecrire(c, h, o2, txn, "update")
        elif classe == "Family":
            for h, o in list(self.objets["Person"].items()):
                if poignee in o["family_list"] or poignee in o["parent_family_list"]:
                    o2 = copy.deepcopy(o)
                    o2["family_list"] = [x for x in o2["family_list"] if x != poignee]
                    o2["parent_family_list"] = [x for x in o2["parent_family_list"] if x != poignee]
                    self._ecrire("Person", h, o2, txn, "update")
        self._ecrire(classe, poignee, None, txn, "delete")

    def _indices_sans(self, p: dict, retire: str) -> None:
        self._indices({**p})
        sauf = dict(self.objets["Event"])
        sauf.pop(retire, None)
        p["birth_ref_index"] = p["death_ref_index"] = -1
        for i, r in enumerate(p["event_ref_list"]):
            ev = sauf.get(r["ref"])
            if ev and ev["type"] == "Birth" and p["birth_ref_index"] < 0:
                p["birth_ref_index"] = i
            if ev and ev["type"] == "Death" and p["death_ref_index"] < 0:
                p["death_ref_index"] = i

    def _fin_famille(self, f: dict, txn: list) -> None:
        if self._vide(f):
            # remove_family_relationships : la famille sort des listes de ses membres, puis disparaît
            self._supprimer("Family", f["handle"], txn)
        else:
            self._ecrire("Family", f["handle"], f, txn, "update")

    def _annuler(self, transaction: list[dict], force: bool) -> list[dict]:
        inverse = [{"type": {"add": "delete", "delete": "add", "update": "update"}[t["type"]],
                    "handle": t["handle"], "_class": t["_class"], "old": t["new"], "new": t["old"]}
                   for t in reversed(transaction)]
        sauvegarde = copy.deepcopy(self.objets)
        txn: list[dict] = []
        try:
            for t in inverse:
                actuel = self.objets[t["_class"]].get(t["handle"])
                if not force:
                    if (actuel is None) != (not t["old"]) or (
                            actuel is not None and _sans_change(actuel) != _sans_change(_net(t["old"]))):
                        raise _Erreur(400, "Object has changed")
                self._ecrire(t["_class"], t["handle"], _net(copy.deepcopy(t["new"])) if t["new"] else None, txn,
                             t["type"])
        except _Erreur:
            self.objets = sauvegarde
            raise
        return txn

    # -------------------------------------------------------------- HTTP
    def __call__(self, requete: httpx.Request) -> httpx.Response:
        chemin, methode = requete.url.path, requete.method
        self.appels.append((methode, chemin))
        if chemin == "/api/token/":
            return httpx.Response(200, json={"access_token": "jeton", "refresh_token": "r"})
        if requete.headers.get("authorization") != "Bearer jeton":
            return httpx.Response(401, json={"error": {"message": "jeton"}})
        if self.refuser_prochain and methode == self.refuser_prochain:
            self.refuser_prochain = None
            return httpx.Response(500, json={"error": {"message": "panne simulée"}})
        try:
            return self._router(requete, chemin, methode)
        except _Erreur as e:
            return httpx.Response(e.code, json={"error": {"code": e.code, "message": e.message}})

    def _router(self, requete: httpx.Request, chemin: str, methode: str) -> httpx.Response:
        if chemin == "/api/metadata/":
            return httpx.Response(200, json={"gramps": {"version": "6.0.6"}, "gramps_webapi": {"version": "3.27.0"},
                                             "object_counts": {"people": len(self.objets["Person"])}})
        if chemin == "/api/transactions/" and methode == "POST":
            if requete.url.params.get("undo") != "true":
                raise _Erreur(400, "Racines n'écrit jamais par /transactions/ sans undo (règle de la tranche 2).")
            force = requete.url.params.get("force") == "true"
            return httpx.Response(200, json=self._annuler(json.loads(requete.content), force))
        if chemin == "/api/objects/" and methode == "POST":
            txn: list[dict] = []
            sauvegarde = copy.deepcopy(self.objets)
            try:
                for o in json.loads(requete.content):
                    self._ajouter(o, txn)
            except _Erreur:
                self.objets = sauvegarde
                raise
            return httpx.Response(201, json=txn)
        m = re.fullmatch(r"/api/(people|families|events|places)/([^/]*)", chemin)
        if not m:
            raise _Erreur(404, "Not found")
        classe, poignee = SORTES[m[1]], m[2]
        if not poignee:
            if methode == "GET":
                return httpx.Response(200, json=[copy.deepcopy(o) for o in self.objets[classe].values()])
            if methode == "POST":
                txn = []
                o = json.loads(requete.content)
                o.setdefault("_class", classe)
                self._ajouter(o, txn)
                return httpx.Response(201, json=txn)
        if poignee not in self.objets[classe]:
            raise _Erreur(404, "Not found")
        actuel = self.objets[classe][poignee]
        if methode == "GET":
            entetes = {} if requete.url.params else {"ETag": f'"{empreinte(actuel)}"'}
            if self.etag_de_cache:                     # request_cache_decorator : sha256 de la clé de cache
                entetes = {"ETag": '"' + hashlib.sha256(f"arbre{self._horloge}{chemin}".encode()).hexdigest() + '"'}
            return httpx.Response(200, json=copy.deepcopy(actuel), headers=entetes)
        if methode == "PUT":
            for etiquette in re.findall(r'"([^"]*)"', requete.headers.get("if-match", "")):
                if etiquette != empreinte(actuel):
                    raise _Erreur(412, "Resource does not match provided ETag")
            o = json.loads(requete.content)
            o.setdefault("_class", classe)
            if o.get("handle") != poignee:
                raise _Erreur(400, "Error while updating object")
            txn = []
            self._modifier(self._completer(o), txn)
            return httpx.Response(200, json=txn)
        if methode == "DELETE":
            txn = []
            self._supprimer(classe, poignee, txn)
            return httpx.Response(200, json=txn)
        raise _Erreur(405, "Method not allowed")

    # -------------------------------------------------------------- « le propriétaire modifie dans Gramps Web »
    def modifier_a_cote(self, classe: str, poignee: str, **champs) -> None:
        o = copy.deepcopy(self.objets[classe][poignee])
        o.update(champs)
        self._modifier(o, [])


class _Erreur(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# ------------------------------------------------------------------ arbre inventé de départ
def personne(h, prenom, nom, genre, naissance=None):
    o = {"_class": "Person", "handle": h, "gender": genre,
         "primary_name": {"_class": "Name", "first_name": prenom, "nick": "",
                          "surname_list": [{"_class": "Surname", "surname": nom, "primary": True}]},
         "attribute_list": [], "event_ref_list": []}
    evs = []
    if naissance:
        e = {"_class": "Event", "handle": "n" + h, "type": "Birth",
             "date": {"_class": "Date", "dateval": [0, 0, naissance, False], "modifier": 0, "quality": 0,
                      "sortval": 0}}
        evs.append(e)
        o["event_ref_list"] = [{"_class": "EventRef", "ref": e["handle"], "role": "Primary"}]
        o["birth_ref_index"] = 0
    return evs + [o]


def famille(h, pere=None, mere=None, enfants=(), type_="Unknown"):
    return {"_class": "Family", "handle": h, "father_handle": pere, "mother_handle": mere, "type": type_,
            "child_ref_list": [{"_class": "ChildRef", "ref": e} for e in enfants], "event_ref_list": []}


def arbre_depart() -> list[dict]:
    """Armand ORME + Berthe ORME (mariés) → Camille, Denis ; Gaëlle FRÊNE seule → Hugo ; Léa et Marc BOULEAU,
    fratrie sans parents ; Olga CYPRÈS seule, sans lien."""
    objets: list[dict] = [{"_class": "Place", "handle": "lv", "title": "Villeneuve",
                           "name": {"_class": "PlaceName", "value": "Villeneuve"}}]
    for args in (("pa", "Armand", "ORME", 1, 1940), ("pb", "Berthe", "ORME", 0, 1942),
                 ("pc", "Camille", "ORME", 0, 1966), ("pd", "Denis", "ORME", 1, 1968),
                 ("pg", "Gaëlle", "FRÊNE", 0), ("ph", "Hugo", "FRÊNE", 1),
                 ("pl", "Léa", "BOULEAU", 0), ("pm", "Marc", "BOULEAU", 1), ("po", "Olga", "CYPRÈS", 0)):
        objets += personne(*args)
    objets[-1]["attribute_list"] = [{"_class": "Attribute", "type": "Immich", "value": "im-po"}]
    objets += [famille("fab", "pa", "pb", ["pc", "pd"], "Married"), famille("fg", None, "pg", ["ph"]),
               famille("flm", None, None, ["pl", "pm"])]
    return objets
