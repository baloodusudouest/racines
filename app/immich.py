"""Immich, en lecture seule (0.5.1) : nom et vignette d'une personne, pour choisir le visage à garder dans une fusion.

Formes relevées dans le client de carnet (app/liens.py) et l'API d'Immich : en-tête `x-api-key` ; GET /api/people/<id>
(404 ou 400 : la personne n'existe plus — fusionnée ou supprimée dans Immich) ; GET /api/people/<id>/thumbnail.
Clé dédiée `RACINES_IMMICH_CLE`, droit person.read seulement. Aucune écriture.
"""
from __future__ import annotations

import re

import httpx

ID = re.compile(r"^[0-9a-fA-F-]{8,64}$")


class ErreurImmich(Exception):
    pass


class Immich:
    def __init__(self, url: str, cle: str, transport: httpx.BaseTransport | None = None):
        if not url or not cle:
            raise ErreurImmich("Immich n'est pas configuré : RACINES_IMMICH_CLE dans la stack.")
        self.api = url.rstrip("/") + "/api"
        self.client = httpx.Client(transport=transport, timeout=15, follow_redirects=False,
                                   headers={"x-api-key": cle, "Accept": "application/json"})

    def _get(self, chemin: str, **params) -> httpx.Response:
        try:
            r = self.client.get(self.api + chemin, params=params or None)
        except httpx.HTTPError as exc:
            raise ErreurImmich(f"Immich injoignable ({exc.__class__.__name__}).") from exc
        if r.status_code in (401, 403):
            raise ErreurImmich("Immich refuse la clé d'API de Racines (droit person.read nécessaire).")
        return r

    def personne(self, pid: str) -> dict:
        """{"id", "nom", "existe"} ; existe faux si Immich ne connaît plus cette personne."""
        if not ID.match(pid or ""):
            return {"id": pid, "nom": "", "existe": False}
        r = self._get(f"/people/{pid}")
        if r.status_code in (400, 404):
            return {"id": pid, "nom": "", "existe": False}
        if r.status_code >= 400:
            raise ErreurImmich(f"Immich a répondu {r.status_code}.")
        corps = r.json()
        return {"id": pid, "nom": (corps.get("name") or "").strip(), "existe": True}

    def vignette(self, pid: str) -> tuple[bytes, str] | None:
        if not ID.match(pid or ""):
            return None
        r = self._get(f"/people/{pid}/thumbnail")
        if r.status_code != 200 or not r.content:
            return None
        return r.content, (r.headers.get("content-type") or "image/jpeg").split(";")[0]

    def personnes(self) -> list[dict]:
        """0.7.0 : personnes NOMMÉES d'Immich (masquées comprises) : id, nom, date de naissance (AAAA-MM-JJ ou vide)."""
        res, page = [], 1
        while page < 200:
            r = self._get("/people", page=page, size=500, withHidden="true")
            if r.status_code >= 400:
                raise ErreurImmich(f"Immich a répondu {r.status_code} à la liste des personnes.")
            corps = r.json()
            for p in corps.get("people", []):
                nom = (p.get("name") or "").strip()
                if nom:
                    res.append({"id": p["id"], "nom": nom, "naissance": (p.get("birthDate") or "")[:10],
                                "masque": bool(p.get("isHidden"))})
            if not corps.get("hasNextPage"):
                break
            page += 1
        return res

    def essai(self) -> str:
        r = self._get("/people", page=1, size=1)
        if r.status_code >= 400:
            raise ErreurImmich(f"Immich a répondu {r.status_code} à la liste des personnes.")
        return f"Immich accepte la clé de Racines ({r.json().get('total', '?')} personnes)."
