"""Client minimal de Gramps Web API pour la bascule.

Formes relevées dans le code de gramps-web-api (tests/test_endpoints/test_post.py, resources/objects.py) :
- POST /api/token/ {username, password} → {access_token, refresh_token} ; le jeton d'accès dure 15 minutes ;
- GET /api/people/, /api/families/, /api/events/ : sans « page », toute la liste ;
- POST /api/objects/ [objets…] : tout est ajouté dans UNE transaction (tout ou rien), poignées choisies par
  l'appelant ; une famille met à jour d'elle-même les listes de familles de ses membres (add_family_update_refs).
Le compte de Racines est Editor (ajouter une famille demande ce rôle). Les jetons restent en mémoire.

Tranche 2 (relevé dans gramps_webapi/api/resources/base.py, util.py, delete.py, transactions.py) :
- GET /api/<sorte>/<poignée> SANS paramètre : seul cas où l'ETag est l'empreinte de l'objet (`is_plain`) ;
- PUT avec If-Match : 412 si l'objet a changé ; sans If-Match ou avec un ETag faible, aucun contrôle → refusé ici ;
- POST /api/objects/, PUT, DELETE : chacun rend sa transaction (liste {type, handle, _class, old, new}) ;
- POST /api/transactions/?undo=true (jamais `force`) : l'inverse d'une transaction, en une seule DbTxn, refusé en
  entier si un objet a changé depuis (« Object has changed »).
"""
from __future__ import annotations

import httpx


class ErreurGramps(Exception):
    pass


class LectureSeule(ErreurGramps):
    pass


class Perime(ErreurGramps):
    """412 : l'objet a changé depuis sa lecture (le propriétaire a écrit dans Gramps Web entre-temps)."""


class ObjetChange(ErreurGramps):
    """Annulation refusée par Gramps : un objet a changé depuis le geste (« Object has changed »)."""


class Gramps:
    def __init__(self, url: str, utilisateur: str, mot_de_passe: str, lecture_seule: bool = False,
                 transport: httpx.BaseTransport | None = None):
        if not url or not utilisateur or not mot_de_passe:
            raise ErreurGramps("Gramps Web n'est pas configuré : RACINES_GRAMPS_URL, RACINES_GRAMPS_UTILISATEUR et "
                               "RACINES_GRAMPS_PASSWORD dans la stack.")
        self.api = url.rstrip("/") + "/api"
        self._identifiants = {"username": utilisateur, "password": mot_de_passe}
        self.lecture_seule = lecture_seule
        self.client = httpx.Client(transport=transport, timeout=120, follow_redirects=False)
        self._jeton = ""
        self.etag_douteux = False      # 0.3.1 : vrai dès qu'un 412 s'est montré faux sur ce Gramps (voir Execution.maj)

    def _connecter(self) -> None:
        try:
            r = self.client.post(self.api + "/token/", json=self._identifiants)
        except httpx.HTTPError as exc:
            raise ErreurGramps(f"Gramps Web injoignable ({exc.__class__.__name__}).") from exc
        if r.status_code >= 400:
            try:
                motif = (r.json().get("error") or {}).get("message", "")
            except ValueError:
                motif = ""
            qui = self._identifiants["username"]
            raise ErreurGramps(f"Gramps Web refuse la connexion du compte « {qui} » ({r.status_code}"
                               + (f", {motif}" if motif else "") + ") : vérifie le nom d'utilisateur et le mot de passe.")
        self._jeton = r.json().get("access_token", "")

    def _appel(self, methode: str, chemin: str, **kw) -> httpx.Response:
        if methode != "GET" and self.lecture_seule:
            raise LectureSeule("Racines est en lecture seule (RACINES_LECTURE_SEULE ou MAISON_LECTURE_SEULE) : "
                               "rien n'a été écrit dans Gramps.")
        supplement = kw.pop("headers", None) or {}
        for essai in range(2):
            if not self._jeton:
                self._connecter()
            entetes = {**supplement, "Authorization": f"Bearer {self._jeton}"}
            try:
                r = self.client.request(methode, self.api + chemin, headers=entetes, **kw)
            except httpx.HTTPError as exc:
                raise ErreurGramps(f"Gramps Web injoignable ({exc.__class__.__name__}).") from exc
            if r.status_code == 401 and essai == 0:     # jeton expiré : un nouveau, une fois
                self._jeton = ""
                continue
            return r
        return r

    def liste(self, sorte: str) -> list[dict]:
        r = self._appel("GET", f"/{sorte}/")
        if r.status_code >= 400:
            raise ErreurGramps(f"Gramps Web a répondu {r.status_code} à /{sorte}/.")
        return r.json()

    def est_vide(self) -> bool:
        r = self._appel("GET", "/people/", params={"page": 1, "pagesize": 1, "keys": "handle"})
        if r.status_code >= 400:
            raise ErreurGramps(f"Gramps Web a répondu {r.status_code} à /people/.")
        return len(r.json()) == 0

    def ajouter(self, objets: list[dict]) -> list[dict]:
        r = self._appel("POST", "/objects/", json=objets)
        if r.status_code >= 400:
            detail = r.text[:300]
            raise ErreurGramps(f"Gramps Web a refusé l'arbre ({r.status_code}) : rien n'a été écrit. {detail}")
        return r.json()

    # ---------------------------------------------------------------- tranche 2 : objets un par un
    @staticmethod
    def _motif(r: httpx.Response) -> str:
        try:
            return str((r.json().get("error") or {}).get("message", ""))[:200]
        except (ValueError, AttributeError):
            return r.text[:200]

    def lire_objet(self, sorte: str, poignee: str) -> tuple[dict, str]:
        """L'objet et son ETag. 0.3.1 : l'ETag n'est qu'un premier filet (il peut ne pas être l'empreinte de l'objet,
        voir `modifier`) ; vide s'il est absent ou faible."""
        r = self._appel("GET", f"/{sorte}/{poignee}")
        if r.status_code == 404:
            raise ErreurGramps(f"Gramps Web ne connaît plus cet objet ({sorte} {poignee}) : il a été supprimé.")
        if r.status_code >= 400:
            raise ErreurGramps(f"Gramps Web a répondu {r.status_code} à /{sorte}/{poignee}.")
        etag = r.headers.get("etag", "")
        return r.json(), ("" if etag.startswith("W/") else etag)

    def creer(self, objets: list[dict]) -> list[dict]:
        r = self._appel("POST", "/objects/", json=objets)
        if r.status_code >= 400:
            raise ErreurGramps(f"Gramps Web a refusé l'ajout ({r.status_code}) : {self._motif(r)}")
        return r.json()

    def modifier(self, sorte: str, objet: dict, etag: str | None) -> list[dict]:
        """PUT ; `etag` vide ou None : sans If-Match (le contrôle se fait alors sur la transaction rendue,
        voir arbre.gestes.Execution.maj)."""
        entetes = {"If-Match": etag} if etag else {}
        r = self._appel("PUT", f"/{sorte}/{objet['handle']}", json=objet, headers=entetes)
        if r.status_code == 412:
            raise Perime("L'objet a changé dans Gramps Web pendant le geste.")
        if r.status_code >= 400:
            raise ErreurGramps(f"Gramps Web a refusé la modification ({r.status_code}) : {self._motif(r)}")
        return r.json()

    def supprimer(self, sorte: str, poignee: str) -> list[dict]:
        r = self._appel("DELETE", f"/{sorte}/{poignee}")
        if r.status_code >= 400:
            raise ErreurGramps(f"Gramps Web a refusé la suppression ({r.status_code}) : {self._motif(r)}")
        return r.json()

    def annuler(self, transaction: list[dict], message: str = "Racines : annuler") -> list[dict]:
        """Toute la transaction d'un geste en UN envoi : Gramps l'annule en entier ou pas du tout."""
        r = self._appel("POST", "/transactions/", params={"undo": "true", "message": message}, json=transaction)
        if r.status_code == 400 and "changed" in self._motif(r).lower():
            raise ObjetChange("Gramps refuse d'annuler : un objet de ce geste a été modifié depuis.")
        if r.status_code >= 400:
            raise ErreurGramps(f"Gramps Web a refusé l'annulation ({r.status_code}) : {self._motif(r)}")
        return r.json()
