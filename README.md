# Racines

Appli maison de l'arbre généalogique, sur **Gramps Web** (qui remplace Treemich). FastAPI + Svelte 5 + Tailwind 4,
partie du `socle` commun. Port 8126. Couleur : châtaigne (`#a77a5f`).

## 0.11.0 — charte commune 0.17.0

À traiter en tuiles et en tête du rail, Journal commun avec Annuler (Réglages), écran **Bascule** et fiche **Treemich** retirés
(la commande `python -m app.bascule` reste en console). Détail : `CHANGELOG.md`.

## 0.3.0 — tranche 2 : fiche, liens, ajout

Écrans **Personnes** (recherche, ajout) et **Fiche** (identité, naissance, décès, liens, mariage et divorce,
suppression), bandeau **Annuler** et **journal** des gestes dans Réglages. Règles des liens, écritures et Annuler :
`docs/tranche-2.md`. Variable nouvelle : `RACINES_GRAMPS_LIEN` (adresse où s'ouvre Gramps Web, pour « Ouvrir dans
Gramps » ; dans la stack, reprend `GRAMPSWEB_BASE_URL`). Un seul travailleur (le verrou des gestes tient dans un
seul processus).

## 0.1.0 — tranche 1 : la bascule

`python -m app.bascule` (dans le conteneur) :

| Étape | Ce qu'elle fait | Écrit |
|---|---|---|
| `instantane` | lit tout Treemich par son API (GET seulement) | `/data/bascule/treemich-AAAAMMJJ-HHMMSS.json`, brut |
| `essai` | traduit l'instantané en objets Gramps, sans rien écrire, et compare | `/data/bascule/essai.json` |
| `ecrire` | écrit l'arbre dans un Gramps **vide**, en une seule transaction, puis relit et compare | Gramps, `rapport.json` |
| `comparer` | relit Gramps et compare à l'instantané | `rapport.json` |

L'essai et le rapport contiennent les comptes Treemich / Gramps, les écarts, les choix « à vérifier » et ce qui n'est pas encore
repris (l'écran **Bascule** qui les montrait est retiré en 0.11.0 ; les fichiers restent dans `bascule/`). Rien n'est jamais écrit
dans Treemich.

Pourquoi pas le GEDCOM de Treemich : il ne contient aucun lien parent → enfant, aucune fratrie, aucun identifiant
Immich, et réduit le genre « Autre » à « inconnu ».

Tests : `python -m pytest -q` (faux Treemich et faux Gramps, arbre inventé ; tests d'écran avec Playwright après
`cd frontend && npx vite build`).
