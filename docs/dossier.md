# Racines — dossier (12/12/2026)

Version complète et arbitrages : coffre « Maison » (note Racines) et documents du projet `racines-dossier`,
`racines-conseil`. Ce résumé suit les arbitrages validés par Julien (porte 2, 12/12/2026).

## 1. But
Gramps Web remplace Treemich comme base de l'arbre ; Racines est l'appli maison pour le gérer sans peine (ajouter une
personne, corriger les liens, voir l'arbre). Gramps Web reste ouvrable par « Ouvrir dans Gramps » sur chaque fiche.
carnet lit l'arbre dans Gramps ; Sillage, qui le lit à travers carnet, ne change pas.

## 2. Utilisateurs et écrans
Julien seul écrit ; les invités proposent depuis Sillage (file d'attente, jamais perdue).

**Écran principal : l'Arbre** (`ECRAN_PRINCIPAL = 'arbre'` dans `frontend/src/lib/config.js` ; l'appli s'ouvre dessus quand
l'adresse est vide). Ordre du rail (charte commune 0.17.0, 0.11.0) : **À traiter** (avec son nombre, le même que celui de
l'Anneau), **Arbre** (2D de travail, appui long pour relier), **Personnes** (recherche, ajout) avec la **fiche** d'une
personne (liens modifiables, + parent / enfant / conjoint / frère ou sœur, brouillon enregistré d'un coup), **Connexion** (une
fiche par service : L'Anneau, Gramps Web, carnet avec le réglage de ses groupes, Immich), **Réglages** en dernier (Restaurer les
réglages, Journal commun avec Annuler, lignes d'état dont la sauvegarde de Gramps, version, déconnexion). La version en bas du
rail ouvre le journal des versions. À traiter : une tuile par chose à décider (noms à séparer, liens suggérés, doublons,
incohérences, dates différentes de carnet, visages Immich et contacts carnet hors de l'arbre, dossier de données refusé).
L'écran Bascule et la fiche Treemich de Connexion sont retirés en 0.11.0 (portrait, photos Immich, actes Paperless et sources :
prévus, pas faits).

## 3. Données et flux
Gramps fait foi. Attributs Gramps « treemich », « Immich », « carnet ». Dates partagées avec carnet : aucun maître,
désaccords tranchés dans Racines seule (carnet ne fait plus que lire l'arbre). Bascule faite par l'API (jamais par GEDCOM) ; la commande `python -m app.bascule` reste en console.

## 4. Architecture
FastAPI + Svelte 5 + Tailwind 4 (socle), port 8126, couleur châtaigne `#a77a5f`. Gramps Web en version fixe,
1 travailleur web, 1 travailleur Celery, 127.0.0.1:8127 + Tailscale 9127.

## 5. Sécurité
Comptes Gramps : Julien Owner, « racines » Editor, « carnet » en lecture. Jetons en mémoire. Toujours `If-Match` ;
sur 412, une relecture puis message. Annuler = transactions Gramps d'un geste, en ordre inverse, jamais forcé, depuis une ligne du Journal commun (0.11.0).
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
