# Racines — dossier (12/12/2026)

Version complète et arbitrages : coffre « Maison » (note Racines) et documents du projet `racines-dossier`,
`racines-conseil`. Ce résumé suit les arbitrages validés par Julien (porte 2, 12/12/2026).

## 1. But
Gramps Web remplace Treemich comme base de l'arbre ; Racines est l'appli maison pour le gérer sans peine (ajouter une
personne, corriger les liens, voir l'arbre). Gramps Web reste ouvrable par « Ouvrir dans Gramps » sur chaque fiche.
carnet lit l'arbre dans Gramps ; Sillage, qui le lit à travers carnet, ne change pas.

## 2. Utilisateurs et écrans
Julien seul écrit ; les invités proposent depuis Sillage (file d'attente, jamais perdue). Écrans : Arbre (2D de
travail, appui long pour relier), fiche d'une personne (liens modifiables, + parent / enfant / conjoint / frère ou sœur,
portrait et photos Immich, actes Paperless, sources), À traiter (visages Immich et fiches carnet hors arbre, doublons,
incohérences, désaccords de dates, lien Immich disparu), Connexion, Réglages (journal des écritures, Annuler).

## 3. Données et flux
Gramps fait foi. Attributs Gramps « treemich », « Immich », « carnet ». Dates partagées avec carnet : aucun maître,
désaccords tranchés dans Racines seule (carnet ne fait plus que lire l'arbre). Bascule par l'API (jamais par GEDCOM).

## 4. Architecture
FastAPI + Svelte 5 + Tailwind 4 (socle), port 8126, couleur châtaigne `#a77a5f`. Gramps Web en version fixe,
1 travailleur web, 1 travailleur Celery, 127.0.0.1:8127 + Tailscale 9127.

## 5. Sécurité
Comptes Gramps : Julien Owner, « racines » Editor, « carnet » en lecture. Jetons en mémoire. Toujours `If-Match` ;
sur 412, une relecture puis message. Annuler = transactions Gramps d'un geste, en ordre inverse, jamais forcé.
Sauvegarde Gramps XML chaque nuit, restauration jouée avant la bascule, copie hors NAS chiffrée. Dépôt public : aucune
personne réelle.

## 6. Critères de fin
1. Arbre de Treemich équivalent dans Gramps une fois les identifiants traduits, écarts listés (rapport de bascule).
2. carnet lit Gramps ; `/sillage/arbre` équivalent avant / après.
3. Les 4 chemins d'ajout, chaque lien créé / modifié / retiré, fusion (refusée si deux fiches carnet différentes).
4. Incohérences et désaccords de dates détectés sur un arbre inventé piégé.
5. Portrait, photos Immich et actes Paperless sur la fiche.
6. Lecture seule prouvée ; Annuler rétablit un geste ou refuse clairement.
7. Écrans PC et iPhone sans erreur ni débordement.
8. Treemich gelé à la bascule, retiré 7 jours après ; coffre à jour ; tuile Racines.

## Livraison
Une seule livraison avec une porte : tranche 1 (bascule + carnet), pause pour que Julien vérifie son arbre dans Gramps,
puis tranches 2 (fiche, liens, ajout), 3 (arbre 2D), 4 (À traiter), 5 (Paperless, sources, photos).
