"""Aide des tests : annuler une ligne du Journal comme le fait l'écran (avec la date et la phrase de la ligne : 0.11.0)."""


def annuler_ligne(api, ligne):
    page = api.get("/api/journal").json()
    r = next(x for x in page["lignes"] if x["id"] == ligne)
    return api.post(f"/api/journal/{ligne}/annuler", json={"le": r["le"], "phrase": r["phrase"]})
