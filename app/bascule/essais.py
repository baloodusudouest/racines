"""Essai de la fiche « Connexion » de Gramps Web (0.1.1) : un vrai essai, avec le compte « racines », rien d'écrit.

0.1.0 faisait un GET sans compte : Gramps Web répondait 401, la fiche disait « ne répond pas » alors que le service était
joignable. Ici : jeton du compte « racines » puis GET /api/metadata/ (versions).
0.11.0 : l'essai de Treemich est retiré avec sa fiche (Treemich sort de la stack) ; `python -m app.bascule instantane` garde son client.
"""
from __future__ import annotations

from .gramps import ErreurGramps, Gramps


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
