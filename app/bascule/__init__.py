"""Bascule de l'arbre : Treemich → Gramps Web (tranche 1 de Racines, 0.1.0).

Décisions du conseil du 12/12/2026 (coffre, dossier « Racines ») :
- migration par l'API, jamais par GEDCOM : l'export GEDCOM de Treemich ne contient aucun lien parent/enfant,
  ni frère/sœur, ni identifiant Immich, et réduit le genre « Autre » à « inconnu » (constaté sur le vrai export) ;
- chaque personne garde son identifiant Treemich dans un attribut « treemich » : c'est la table des identifiants ;
- l'arbre de Gramps doit être équivalent à celui de Treemich une fois les identifiants traduits, écarts listés.

Étapes (commande `python -m app.bascule`, lancée dans le conteneur Racines) :
  instantane  lit tout Treemich (lecture seule) et garde le JSON brut, daté, dans /data/bascule ;
  essai       traduit l'instantané en objets Gramps sans rien écrire, et rend le rapport d'équivalence ;
  ecrire      écrit l'arbre dans un Gramps vide, en une seule transaction, puis le relit et le compare ;
  comparer    relit Gramps et le compare à l'instantané.
"""
