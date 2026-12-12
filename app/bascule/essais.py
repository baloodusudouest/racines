"""Essais des fiches « Connexion » (0.1.1) : de vrais essais, avec les comptes de la bascule, rien d'écrit.

0.1.0 faisait un GET sans compte : Treemich et Gramps Web répondaient 401, la fiche disait « ne répond pas » alors
que les deux services étaient joignables. Ici : Treemich = connexion du compte de carnet (POST /auth/login, qui
n'écrit rien) ; Gramps Web = jeton du compte « racines » puis GET /api/metadata/ (versions).
"""
from __future__ import annotations

from .gramps import ErreurGramps, Gramps
from .treemich import ErreurTreemich, Treemich


def essai_treemich(t: Treemich) -> tuple[bool, str]:
    try:
        t._connecter()
    except ErreurTreemich as exc:
        raise RuntimeError(str(exc)) from None
    return True, "Compte accepté (lecture seule)."


def essai_gramps(g: Gramps) -> tuple[bool, str]:
    try:
        r = g._appel("GET", "/metadata/")
    except ErreurGramps as exc:
        raise RuntimeError(str(exc)) from None
    if r.status_code >= 400:
        raise RuntimeError(f"Gramps Web a répondu {r.status_code} à /api/metadata/.")
    m = r.json() if r.content else {}
    api = (m.get("gramps_webapi") or {}).get("version", "")
    gramps = (m.get("gramps") or {}).get("version", "")
    personnes = ((m.get("object_counts") or {}).get("people"))
    morceaux = [f"Gramps {gramps}" if gramps else "", f"API {api}" if api else "",
                f"{personnes} personne(s)" if personnes is not None else ""]
    return True, (" · ".join(x for x in morceaux if x) + ".") if any(morceaux) else "Compte « racines » accepté."
