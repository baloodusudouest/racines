# Reprise — Racines

Fichier à lire en premier dans une nouvelle session, et à mettre à jour à chaque fin de session, dans le même commit
que le code. Le coffre « Maison » (note Racines) fait foi ; le dossier est dans `docs/dossier.md`.

## État (13/12/2026) — 0.2.2 : tranche 1, bascule et sauvegarde

- 0.2.2 : état de tâche Gramps illisible pendant `vider` (réponse non JSON) → on juge sur le résultat ; message de connexion refusée plus juste.

- 0.2.1 : première écriture réelle illisible (types envoyés en objet sans « value ») → types en texte ; `annuler-ecriture` pour retirer l'écriture ratée (objets « tm… » seulement), puis refaire `ecrire`.

- 0.2.0 : sauvegarde Gramps XML de nuit (02:30), relue et comparée ; `vider` + `restaurer` pour la répétition de restauration (compte Owner tapé, jamais gardé). **Jamais essayé sur la vraie installation** : export réel de Gramps Web, format XML réel (le lecteur suit `exportxml.py` de Gramps 6.0), import par l'API, suppression par l'API (jeton « frais » exigé).

- 0.1.2 : essai sur le vrai Treemich **équivalent** (12/12/2026) ; champs vides du vrai Treemich connus et surveillés ; amitiés laissées, noms en MAJUSCULES coupés (choix de Julien). Reste avant `ecrire` : carnet 3.16, sauvegarde Gramps XML et restauration jouée, gel de Treemich.

- 0.1.1 : déployé une première fois sur le NAS (0.1.0) ; fiches Connexion en 401 car l'essai était sans compte → vrais essais avec les comptes (`app/bascule/essais.py`).

- Fait : commande `python -m app.bascule` (instantane, essai, ecrire, comparer), écran Bascule, tests sans réseau.
- Règles de traduction (conseil, point 3) dans `app/bascule/traduction.py` : un parent seul → famille d'un parent ;
  deux parents sans couple → famille « Unknown » ; couple → « Married » avec mariage / divorce en événements de la
  famille ; remariage → une famille par couple ; fratrie sans parents → famille sans parents (« à vérifier » si l'un a
  déjà des parents) ; plus de deux parents → une famille par couple, les autres seuls (« à vérifier »).
- Formes de l'API Treemich : celles du client de carnet (`liens.py`). Champs inconnus listés dans le rapport, jamais
  retirés de l'instantané.
- Formes de Gramps Web API : relevées dans gramps-web-api 3.27 (tests `test_post.py`, `resources/util.py`
  `add_object` : une famille met à jour les listes de ses membres). Types relus en texte (« Birth »).
- **Jamais essayé sur la vraie installation** : lecture du vrai Treemich (champs des événements de vie, lieux, genre
  « autre »), écriture dans un vrai Gramps Web (attributs à type libre, dates partielles, `POST /api/objects/` de
  plusieurs centaines d'objets), poids de Gramps Web sur le NAS.
- Vu sur le vrai export GEDCOM de Treemich (12/12/2026) : 281 personnes, 29 couples, **aucun** lien parent → enfant,
  aucune fratrie, aucun identifiant Immich, 132 genres « U » : le GEDCOM ne peut pas servir à la bascule.

## Prochaine étape

1. Julien : Gramps Web + Racines dans la stack, compte « racines » (Editor) dans Gramps Web, puis
   `instantane` et `essai` sur le vrai Treemich → relire l'écran Bascule (champs non repris, à vérifier).
2. Tranche 1, suite : carnet 3.15 — carnet ne fait plus que lire l'arbre (écriture nocturne coupée avant la bascule),
   client Gramps à la place de Treemich, migration des identifiants Treemich de sa base, propositions des invités de
   Sillage gardées en file.
3. Sauvegarde Gramps XML + restauration jouée sur une instance vide, avant `ecrire`.
4. Gel de Treemich en lecture seule, `ecrire`, porte de Julien (7 jours de retour possible).
