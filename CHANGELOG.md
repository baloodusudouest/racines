# Journal des versions — Racines

## 0.1.0 — 12/12/2026 — tranche 1 : outils de bascule Treemich → Gramps Web

- Départ du socle 0.13.0 (pages de démonstration, Paperless et graphiques retirés).
- `app/bascule/` : lecteur Treemich en lecture seule (`treemich.py`), traduction liens deux à deux → familles Gramps
  (`traduction.py`, règles du conseil du 12/12/2026), rapport d'équivalence (`rapport.py`), client Gramps Web API
  (`gramps.py`), commande `python -m app.bascule instantane | essai | ecrire | comparer`.
- Poignées Gramps fixées d'après les identifiants Treemich ; attribut « treemich » sur chaque personne, « Immich »
  quand la personne y est liée, « genre treemich » pour un genre autre que femme / homme / inconnu.
- Écriture en une seule transaction (`POST /api/objects/`), seulement dans un Gramps vide ; lecture seule respectée.
- Écran « Bascule » ; fiches Connexion Treemich et Gramps Web.
- Tests : faux Treemich, faux Gramps, arbre inventé (remariage, parent seul, trois parents, fratries…) ; écrans PC,
  iPhone, 360 px.
