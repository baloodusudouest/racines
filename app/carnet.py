"""carnet, vu par Racines (0.7.0, tranche 4) : contacts, liaison d'un contact à l'arbre, date tranchée.

Routes de carnet 3.20 (`/racines/…`, jeton DÉDIÉ RACINES_CARNET_JETON, le même des deux côtés ; décision du
13/12/2026) : GET /racines/contacts, POST /racines/liaison {uid, arbre}, POST /racines/deliaison {uid, arbre}
(Annuler d'un ajout), POST /racines/date {uid, champ, date, attendu}. Identifiant d'une fiche pour carnet : attribut « treemich »
s'il existe, sinon la poignée Gramps (comme `GrampsArbre` de carnet). carnet 3.23 (13/12/2026) : le champ d'échange s'appelle
« arbre » (avant « treemich ») ; l'attribut de Gramps garde son nom.
"""
from __future__ import annotations

import httpx


class ErreurCarnet(Exception):
    pass


class Carnet:
    def __init__(self, url: str, jeton: str, transport: httpx.BaseTransport | None = None):
        if not jeton:
            raise ErreurCarnet("Le jeton RACINES_CARNET_JETON manque : carnet ne peut pas être lu.")
        self.url = url.rstrip("/")
        self.client = httpx.Client(transport=transport, timeout=20, follow_redirects=False,
                                   headers={"Authorization": f"Bearer {jeton}", "Accept": "application/json"})

    @classmethod
    def depuis_env(cls) -> "Carnet":
        import os
        return cls(os.environ.get("RACINES_CARNET_URL", "http://carnet:8096"), os.environ.get("RACINES_CARNET_JETON", ""))

    def _appel(self, methode: str, chemin: str, **kw) -> dict:
        try:
            r = self.client.request(methode, self.url + chemin, **kw)
        except httpx.HTTPError as exc:
            raise ErreurCarnet(f"carnet injoignable ({exc.__class__.__name__}).") from exc
        if r.status_code == 401:
            raise ErreurCarnet("carnet refuse le jeton : RACINES_CARNET_JETON doit être le même pour carnet et Racines "
                               "(carnet 3.20 ou plus).")
        if r.status_code == 404 and chemin.startswith("/racines/"):
            raise ErreurCarnet("carnet ne connaît pas encore les portes de Racines : il faut carnet 3.20 ou plus.")
        if r.status_code >= 400:
            try:
                motif = r.json().get("detail") or ""
            except ValueError:
                motif = ""
            raise ErreurCarnet(f"carnet a refusé ({r.status_code}){' : ' + str(motif) if motif else ''}.")
        return r.json()

    def contacts(self) -> list[dict]:
        return self._appel("GET", "/racines/contacts").get("contacts") or []

    def groupes(self) -> list[dict]:
        """0.8.0 (carnet 3.21) : [{nom, nombre}] des groupes iCloud."""
        return self._appel("GET", "/racines/groupes").get("groupes") or []

    def lier(self, uid: str, ident: str) -> None:
        self._appel("POST", "/racines/liaison", json={"uid": uid, "arbre": ident})

    def retirer(self, uid: str, ident: str) -> dict:
        return self._appel("POST", "/racines/deliaison", json={"uid": uid, "arbre": ident})

    def date(self, uid: str, champ: str, date: str, attendu: str | None = None) -> dict:
        return self._appel("POST", "/racines/date", json={"uid": uid, "champ": champ, "date": date, "attendu": attendu})

    def essai(self) -> tuple[bool, str]:
        return True, f"carnet répond ({len(self.contacts())} contacts lisibles par Racines)."
