"""Faux Treemich et faux Gramps Web, écrits d'après les vraies formes de leurs API (voir app/bascule/*.py).

Arbre INVENTÉ (dépôt public : aucune personne réelle). Il réunit les cas que la traduction doit tenir :
couple marié avec enfants, divorce puis remariage (demi-frères), parent seul, deux parents sans lien de couple,
fratrie sans parents, fratrie mixte (un des deux a des parents), trois parents pour un enfant, genre « autre »,
dates partielles, décès sans date, lieu de naissance, lien Immich, champ inconnu, lien vers une personne absente.
"""
from __future__ import annotations

import gzip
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
        self.suppressions = 0
        self.imports = 0
        self.taches_illisibles = 0

    def _tache(self):
        return httpx.Response(202, json={"task": {"href": "/api/tasks/t1", "id": "t1"}})

    def xml(self) -> str:
        """Le fichier .gramps tel que l'écrit Gramps 6.0 (plugins/export/exportxml.py), sur les objets gardés."""
        from xml.sax.saxutils import quoteattr, escape

        def iso(d):
            j, m, a = (list((d or {}).get("dateval") or [0, 0, 0]) + [0, 0, 0])[:3]
            y = "????" if not a else f"{a:04d}"
            mm = "" if not m and not j else ("-??" if not m else f"-{m:02d}")
            dd = "" if not j else f"-{j:02d}"
            r = y + mm + dd
            return "" if not r.replace("-", "").replace("?", "") else r
        genres = {0: "F", 1: "M", 2: "U", 3: "X"}
        l = ['<?xml version="1.0" encoding="UTF-8"?>', '<database xmlns="http://gramps-project.org/xml/1.7.2/">',
             "  <events>"]
        for e in self.objets["events"].values():
            l.append(f'    <event handle="_{e["handle"]}" id="E1">')
            l.append(f"      <type>{escape(e['type'] if isinstance(e['type'], str) else e['type']['string'])}</type>")
            if iso(e.get("date")):
                l.append(f'      <dateval val="{iso(e.get("date"))}"/>')
            l.append("    </event>")
        l += ["  </events>", "  <people>"]
        for p in self.objets["people"].values():
            nom = p.get("primary_name") or {}
            l.append(f'    <person handle="_{p["handle"]}" id="I1">')
            l.append(f"      <gender>{genres[p.get('gender', 2)]}</gender>")
            l.append('      <name type="Birth Name">')
            if nom.get("first_name"):
                l.append(f"        <first>{escape(nom['first_name'])}</first>")
            for sn in nom.get("surname_list") or []:
                l.append(f"        <surname>{escape(sn.get('surname', ''))}</surname>")
            l.append("      </name>")
            for r in p.get("event_ref_list") or []:
                l.append(f'      <eventref hlink="_{r["ref"]}" role="Primary"/>')
            for a in p.get("attribute_list") or []:
                t = a["type"] if isinstance(a["type"], str) else a["type"]["string"]
                l.append(f"      <attribute type={quoteattr(t)} value={quoteattr(a['value'])}/>")
            l.append("    </person>")
        l += ["  </people>", "  <families>"]
        for f in self.objets["families"].values():
            t = f["type"] if isinstance(f["type"], str) else f["type"]["string"]
            l.append(f'    <family handle="_{f["handle"]}" id="F1">')
            l.append(f'      <rel type="{t}"/>')
            if f.get("father_handle"):
                l.append(f'      <father hlink="_{f["father_handle"]}"/>')
            if f.get("mother_handle"):
                l.append(f'      <mother hlink="_{f["mother_handle"]}"/>')
            for r in f.get("event_ref_list") or []:
                l.append(f'      <eventref hlink="_{r["ref"]}" role="Family"/>')
            for c in f.get("child_ref_list") or []:
                l.append(f'      <childref hlink="_{c["ref"]}"/>')
            l.append("    </family>")
        l += ["  </families>", "</database>"]
        return "\n".join(l)

    SORTES = {"Person": "people", "Family": "families", "Event": "events", "Place": "places"}

    @staticmethod
    def _aplatir(o):
        """Le vrai Gramps rend les types en texte (« Birth »), pas en objet. Comme le vrai (GrampsType.
        set_object_state), un type envoyé en objet sans « value » perd son texte : il revient vide."""
        if isinstance(o, dict):
            if "string" in o and o.get("_class", "").endswith("Type"):
                return o["string"] if "value" in o else ""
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
        if chemin == "/api/exporters/gramps/file" and requete.method == "GET":
            return httpx.Response(200, content=gzip.compress(self.xml().encode()))
        if chemin == "/api/objects/delete/" and requete.method == "POST":
            self.suppressions += 1
            for sorte in self.objets:
                self.objets[sorte].clear()
            return self._tache()
        if chemin == "/api/importers/gramps/file" and requete.method == "POST":
            from app.sauvegarde import lire_xml
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=".gramps") as f:
                f.write(requete.content)
                f.flush()
                personnes, familles, evenements = lire_xml(f.name)
            for sorte, liste in (("people", personnes), ("families", familles), ("events", evenements)):
                for o in liste:
                    self.objets[sorte][o["handle"]] = o
            self.imports += 1
            return self._tache()
        if chemin.startswith("/api/tasks/"):
            if self.taches_illisibles:
                self.taches_illisibles -= 1
                return httpx.Response(502, text="")
            return httpx.Response(200, json={"state": "SUCCESS", "result": "ok"})
        for sorte in self.objets:
            if chemin == f"/api/{sorte}/" and requete.method == "GET":
                liste = list(self.objets[sorte].values())
                if requete.url.params.get("page"):
                    taille = int(requete.url.params.get("pagesize", 20))
                    liste = liste[:taille]
                return httpx.Response(200, json=liste)
        return httpx.Response(404)
