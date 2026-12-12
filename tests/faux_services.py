"""Faux Treemich et faux Gramps Web, écrits d'après les vraies formes de leurs API (voir app/bascule/*.py).

Arbre INVENTÉ (dépôt public : aucune personne réelle). Il réunit les cas que la traduction doit tenir :
couple marié avec enfants, divorce puis remariage (demi-frères), parent seul, deux parents sans lien de couple,
fratrie sans parents, fratrie mixte (un des deux a des parents), trois parents pour un enfant, genre « autre »,
dates partielles, décès sans date, lieu de naissance, lien Immich, champ inconnu, lien vers une personne absente.
"""
from __future__ import annotations

import json

import httpx


def p(pid, prenom, nom, genre="UNKNOWN", immich=None, **extra):
    corps = {"id": pid, "name": f"{prenom} {nom}".strip(),
             "profile": {"givenName": prenom, "surname": nom, "gender": genre}}
    if immich:
        corps["externalIdentities"] = [{"provider": "IMMICH", "providerPersonId": immich}]
    corps.update(extra)
    return corps


PERSONNES = [
    p("pa", "Armand", "ORME", "MALE", immich="im-pa"),
    p("pb", "Berthe", "ORME", "FEMALE"),
    p("pc", "Camille", "ORME", "FEMALE"),            # enfant de pa + pb
    p("pd", "Denis", "ORME", "MALE"),                # enfant de pa + pb
    p("pe", "Edmée", "SAULE", "FEMALE"),             # 2e épouse de pa (pa a divorcé de pb ? non : pb décédée)
    p("pf", "Fabrice", "ORME", "MALE"),              # enfant de pa + pe : demi-frère de pc et pd
    p("pg", "Gaëlle", "FRÊNE", "FEMALE"),            # mère seule de ph
    p("ph", "Hugo", "FRÊNE", "MALE"),
    p("pi", "Inès", "TILLEUL", "FEMALE"),            # parents de pk, pas en couple
    p("pj", "Jules", "CHARME", "MALE"),
    p("pk", "Karim", "TILLEUL", "MALE"),
    p("pl", "Léa", "BOULEAU", "FEMALE"),             # fratrie sans parents : pl, pm
    p("pm", "Marc", "BOULEAU", "MALE"),
    p("pn", "Noé", "ORME", "OTHER", favoriteColor="vert"),   # frère de pc, sans parents écrits : fratrie mixte
    p("po", "Olga", "CYPRÈS", "FEMALE"),             # 3 parents pour pr
    p("pp", "Pascal", "CYPRÈS", "MALE"),
    p("pq", "Quentin", "IF", "MALE"),
    p("pr", "Rose", "CYPRÈS", "FEMALE"),
    {"id": "ps", "name": "Sacha", "profile": {}},    # sans nom de famille séparé
]

EVENEMENTS = {
    "pa": [{"eventType": "BIRTH", "year": 1940, "month": 5, "day": 2, "place": {"name": "Villeneuve",
                                                                                "latitude": 44.4, "longitude": 0.7}}],
    "pb": [{"eventType": "BIRTH", "year": 1942}, {"eventType": "DEATH"}],
    "pc": [{"eventType": "BIRTH", "year": 1966, "month": 9}],
    "pf": [{"eventType": "BIRTH", "year": 1980, "month": 1, "day": 3}, {"eventType": "BAPTISM", "year": 1980}],
    "pr": [{"eventType": "DEATH", "year": 2020, "month": 2, "day": 29}],
}


def r(de, vers, t, **extra):
    return {"fromPersonId": de, "toPersonId": vers, "type": t, **extra}


RELATIONS = [
    r("pa", "pb", "SPOUSE_OF", marriageAnniversaryDate="1964-06-20T00:00:00.000Z"),
    r("pb", "pa", "SPOUSE_OF", marriageAnniversaryDate="1964-06-20T00:00:00.000Z"),
    r("pa", "pe", "SPOUSE_OF", marriageAnniversaryDate="1978-04-01", divorceDate="1990-10-10"),
    r("pa", "pc", "PARENT_OF"), r("pb", "pc", "PARENT_OF"),
    r("pd", "pa", "CHILD_OF"), r("pd", "pb", "CHILD_OF"),
    r("pa", "pf", "PARENT_OF"), r("pe", "pf", "PARENT_OF"),
    r("pc", "pd", "SIBLING_OF"),
    r("pg", "ph", "PARENT_OF"),
    r("pi", "pk", "PARENT_OF"), r("pj", "pk", "PARENT_OF"),
    r("pl", "pm", "SIBLING_OF"),
    r("pn", "pc", "SIBLING_OF"),
    r("po", "pr", "PARENT_OF"), r("pp", "pr", "PARENT_OF"), r("pq", "pr", "PARENT_OF"),
    r("po", "pp", "SPOUSE_OF"),
    r("pa", "absent", "PARENT_OF"),
    r("pa", "pa", "SIBLING_OF"),
]


class FauxTreemich:
    """GET seulement après connexion ; relations servies en deux pages (curseur)."""

    def __init__(self, personnes=None, relations=None, evenements=None):
        self.personnes = PERSONNES if personnes is None else personnes
        self.relations = RELATIONS if relations is None else relations
        self.evenements = EVENEMENTS if evenements is None else evenements
        self.appels: list[tuple[str, str]] = []
        self.connexions = 0
        self.expirer_une_fois = False

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        chemin = requete.url.path
        self.appels.append((requete.method, chemin))
        if chemin == "/auth/login" and requete.method == "POST":
            self.connexions += 1
            return httpx.Response(200, json={"ok": True})
        if requete.method != "GET":
            return httpx.Response(405)
        if self.expirer_une_fois:
            self.expirer_une_fois = False
            return httpx.Response(401)
        if chemin == "/people":
            return httpx.Response(200, json={"people": self.personnes})
        if chemin == "/relationships":
            moitie = len(self.relations) // 2
            if requete.url.params.get("cursor") == "page2":
                return httpx.Response(200, json={"relationships": self.relations[moitie:], "nextCursor": None})
            return httpx.Response(200, json={"relationships": self.relations[:moitie], "nextCursor": "page2"})
        if chemin.startswith("/people/") and chemin.endswith("/life-events"):
            pid = chemin.split("/")[2]
            return httpx.Response(200, json={"lifeEvents": self.evenements.get(pid, [])})
        return httpx.Response(404)


class FauxGramps:
    """Garde les objets reçus par POST /api/objects/ et les rend par GET, types en texte comme le vrai."""

    def __init__(self):
        self.objets: dict[str, dict[str, dict]] = {"people": {}, "families": {}, "events": {}, "places": {}}
        self.ecritures = 0
        self.jetons = 0

    SORTES = {"Person": "people", "Family": "families", "Event": "events", "Place": "places"}

    @staticmethod
    def _aplatir(o):
        """Le vrai Gramps rend les types en texte (« Birth »), pas en objet."""
        if isinstance(o, dict):
            if set(o) == {"_class", "string"}:
                return o["string"]
            return {k: FauxGramps._aplatir(v) for k, v in o.items()}
        if isinstance(o, list):
            return [FauxGramps._aplatir(v) for v in o]
        return o

    def __call__(self, requete: httpx.Request) -> httpx.Response:
        chemin = requete.url.path
        if chemin == "/api/token/":
            self.jetons += 1
            return httpx.Response(200, json={"access_token": f"jeton-{self.jetons}", "refresh_token": "x"})
        if not requete.headers.get("authorization", "").startswith("Bearer jeton-"):
            return httpx.Response(401)
        if chemin == "/api/metadata/" and requete.method == "GET":
            return httpx.Response(200, json={"gramps": {"version": "6.0.6"}, "gramps_webapi": {"version": "3.27.0"},
                                             "object_counts": {"people": len(self.objets["people"])}})
        if chemin == "/api/objects/" and requete.method == "POST":
            recus = json.loads(requete.content)
            for o in recus:
                sorte = self.SORTES[o["_class"]]
                if o["handle"] in self.objets[sorte]:
                    return httpx.Response(400, json={"error": "Handle already exists."})
            for o in recus:
                self.objets[self.SORTES[o["_class"]]][o["handle"]] = self._aplatir(o)
            self.ecritures += 1
            return httpx.Response(201, json=[{"type": "add", "handle": o["handle"]} for o in recus])
        for sorte in self.objets:
            if chemin == f"/api/{sorte}/" and requete.method == "GET":
                liste = list(self.objets[sorte].values())
                if requete.url.params.get("page"):
                    taille = int(requete.url.params.get("pagesize", 20))
                    liste = liste[:taille]
                return httpx.Response(200, json=liste)
        return httpx.Response(404)
