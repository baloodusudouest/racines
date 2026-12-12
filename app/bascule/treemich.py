"""Lecteur de Treemich, en lecture seule : il ne sait faire que des GET (et la connexion).

Formes de l'API lues dans le client de carnet (app/liens.py, classe Treemich), vues sur la vraie installation :
- POST /auth/login {email, password} : session par cookie ;
- GET /people → {"people": [{id, name, profile: {givenName, surname, gender}, externalIdentities: [...]}]} ;
- GET /relationships?limit=&cursor= → {"relationships": [{fromPersonId, toPersonId, type,
  marriageAnniversaryDate, divorceDate}], "nextCursor"} ;
- GET /people/{id}/life-events → {"lifeEvents": [{eventType, year, month, day, ...}]}.
L'instantané garde les réponses brutes, sans rien retirer : ce qui n'est pas encore traduit n'est pas perdu.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

import httpx


class ErreurTreemich(Exception):
    pass


class Treemich:
    INTERVALLE = 0.3    # Treemich accepte ~300 requêtes par minute (relevé par carnet)
    ATTENTES_429 = 4

    def __init__(self, url: str, courriel: str, mot_de_passe: str,
                 transport: httpx.BaseTransport | None = None):
        if not url or not courriel or not mot_de_passe:
            raise ErreurTreemich("Treemich n'est pas configuré : RACINES_TREEMICH_URL, RACINES_TREEMICH_EMAIL "
                                 "et RACINES_TREEMICH_PASSWORD dans la stack.")
        self.api = url.rstrip("/")
        self._identifiants = {"email": courriel, "password": mot_de_passe}
        self.client = httpx.Client(transport=transport, timeout=30, follow_redirects=False)
        self.facteur_attente = 1.0 if transport is None else 0.0
        self.connecte = False
        self._dernier = 0.0

    # ------------------------------------------------------------ appels

    def _connecter(self) -> None:
        try:
            r = self.client.post(self.api + "/auth/login", json=self._identifiants)
        except httpx.HTTPError as exc:
            raise ErreurTreemich(f"Treemich injoignable ({exc.__class__.__name__}).") from exc
        if r.status_code >= 400:
            raise ErreurTreemich(f"Treemich refuse la connexion ({r.status_code}).")
        self.connecte = True

    def _get(self, chemin: str, **params) -> dict:
        reconnecte, attentes = False, 0
        while True:
            if not self.connecte:
                self._connecter()
            ecart = time.monotonic() - self._dernier
            if ecart < self.INTERVALLE * self.facteur_attente:
                time.sleep(self.INTERVALLE * self.facteur_attente - ecart)
            try:
                r = self.client.request("GET", self.api + chemin, params=params or None)
            except httpx.HTTPError as exc:
                raise ErreurTreemich(f"Treemich injoignable ({exc.__class__.__name__}).") from exc
            finally:
                self._dernier = time.monotonic()
            if r.status_code == 401 and not reconnecte:
                self.connecte, reconnecte = False, True
                continue
            if r.status_code == 429 and attentes < self.ATTENTES_429:
                attentes += 1
                time.sleep(30 * self.facteur_attente)
                continue
            if r.status_code >= 400:
                raise ErreurTreemich(f"Treemich a répondu {r.status_code} à {chemin}.")
            return r.json()

    # ------------------------------------------------------------ lecture complète

    def instantane(self) -> dict:
        personnes = self._get("/people").get("people", [])
        relations, curseur = [], None
        for _ in range(100):
            params = {"limit": 2000}
            if curseur:
                params["cursor"] = curseur
            corps = self._get("/relationships", **params)
            relations += corps.get("relationships", [])
            curseur = corps.get("nextCursor")
            if not curseur:
                break
        else:
            raise ErreurTreemich("Treemich renvoie plus de 100 pages de liens : lecture arrêtée.")
        evenements = {p["id"]: self._get(f"/people/{p['id']}/life-events").get("lifeEvents", [])
                      for p in personnes}
        return {
            "forme": 1,
            "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": "treemich-api",
            "personnes": personnes,
            "relations": relations,
            "evenements": evenements,
        }
