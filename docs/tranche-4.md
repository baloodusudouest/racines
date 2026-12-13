# Racines — tranche 4 : la suite d'À traiter (13/12/2026)

Mode Évolution. Cadrage de Julien (choix cliquables, 13/12/2026) : les quatre tuiles ; « ajouter puis relier tout de
suite » ; parent trop jeune sous 14 ans d'écart. Déjà fait avant (0.4.0–0.5.3) : noms à séparer, liens suggérés,
doublons et fusion.

## 1. Tuiles

| Tuile | Ce qui est montré | Gestes |
|---|---|---|
| **Incohérences** (arbre seul) | enfant né avant son parent, ou moins de 14 ans d'écart ; né après le décès de sa mère, ou plus d'un an après celui de son père ; décès avant la naissance ; date dans le futur ; plus de 110 ans sans décès écrit | « Voir la fiche » ; « Normal ainsi » (écarté pour ces valeurs) |
| **Visages Immich hors de l'arbre** | personnes **nommées** d'Immich qu'aucune fiche ne relie (attribut « Immich ») | « Ajouter à l'arbre » (nom coupé comme à la bascule, date de naissance d'Immich), puis + parent / + enfant / + conjoint / + frère ou sœur sur place ; « Relier à une fiche » (recherche) ; « Pas dans l'arbre » |
| **Contacts carnet hors de l'arbre** | contacts de carnet (fiches de personnes, proches ou reliés à Immich) sans lien vers l'arbre | « Ajouter à l'arbre » (prénom, nom, naissance, décès, lien Immich du contact) puis relier sur place, et carnet relie le contact à la nouvelle fiche ; « Relier à une fiche » ; « Pas dans l'arbre » |
| **Dates différentes de carnet** | contact relié à une fiche ; naissance ou décès différents, comparés sur la précision commune (jour-mois d'iCloud sans année : jour et mois seulement) | « Garder celle de carnet » (écrite dans l'arbre) ; « Garder celle de l'arbre » (écrite dans carnet / iCloud) ; « Laisser » (écarté pour cette paire de valeurs) |

Règles : une date de l'arbre à qualificatif (vers, avant, entre…) n'est jamais comparée ni écrasée ; « écarté » est
gardé avec les valeurs comparées (une valeur qui change fait revenir la ligne).

## 2. carnet 3.20 : portes pour Racines (jeton commun `MAISON_JETON`, comme Registre)

- `GET /racines/contacts` : `uid`, `nom`, `prenom`, `nom_famille`, `naissance` (telle qu'iCloud la garde), `decede`,
  `deces`, `treemich` (identifiant de l'arbre lié, alias traduits), `immich_id`, `proche`.
- `POST /racines/liaison` `{uid, treemich}` : relie le contact à la fiche (refus si la fiche est déjà reliée à un
  autre contact) ; lecture seule de carnet respectée.
- `POST /racines/date` `{uid, champ: naissance|deces, date}` : écrit la date dans iCloud (comme « À traiter › date »).
- Identifiant d'une fiche pour carnet : attribut « treemich » s'il existe, sinon sa poignée Gramps (comme
  `GrampsArbre`).

## 3. Racines

- Immich lu (clé de lecture déjà en place) : `GET /api/people` (nommées, masquées comprises).
- carnet lu et écrit par `RACINES_CARNET_URL` (défaut `http://carnet:8096`) et le jeton commun ; carnet muet : les
  deux tuiles carnet disent « carnet ne répond pas », rien d'autre ne casse.
- Les gestes dans Gramps restent annulables ; la liaison carnet et une date écrite dans iCloud ne s'annulent pas
  depuis Racines (dit à l'écran).

## 4. Critères de fin

1. Tests : chaque incohérence détectée sur un arbre inventé piégé, et pas de faux positif sur les dates partielles.
2. Visages et contacts hors de l'arbre : ajout, relier à une fiche, écarter ; liaison envoyée à carnet (faux carnet).
3. Désaccords : précision commune, qualificatif jamais écrasé, écriture d'un côté ou de l'autre.
4. carnet 3.20 : les trois routes, jeton exigé, lecture seule respectée, tests.
5. Écrans PC et iPhone sans erreur ni débordement.


## Verdicts de Vision sur la revue d'Ultron (13/12/2026)

Décisions de Julien : jeton dédié `RACINES_CARNET_JETON` ; Racines seul juge les dates arbre ↔ carnet (carnet ne
signale plus ces désaccords quand l'arbre est Gramps) ; Annuler d'un ajout retire aussi la liaison dans carnet ; pas de
contrôle d'âge maximal. Vision : la date tranchée va dans iCloud seulement (pas Immich) ; carnet seul fait foi pour la
liaison (l'attribut « carnet » des fiches n'est pas tenu).

| # | Point | Verdict |
|---|---|---|
| 1 | Décès recopié de l'arbre renvoyé comme celui de carnet | Retenu : carnet ne rend que la carte et la case cochée |
| 2 | Refus « déjà reliée » contourné par les alias | Retenu : comparaison après traduction des alias |
| 3 | Jeton commun trop large | Retenu : jeton dédié |
| 4 | Écriture sans contrôle de la valeur vue | Retenu : `attendu`, carnet refuse si elle a changé |
| 5 | Années 1900 et ≤ 1604 perdues par iCloud | Retenu : bouton grisé, carnet refuse aussi |
| 6 | Ajouter puis relier pas atomique | Retenu : la ligne propose « Relier à <fiche créée> » (même visage) |
| 7 | Annuler laisse une liaison pendante | Retenu : `/racines/deliaison`, sans refus noté |
| 8 | Adoption et beaux-parents | Retenu : liens de naissance seulement |
| 9 | Qualité et calendrier ignorés | Retenu : traités comme des qualificatifs |
| 10 | Volume | Retenu : masqués exclus, un humain une fois, visages et contacts hors du nombre, pages de 20 ; « écarter par lot » reporté |
| 11 | Visage fusionné dans Immich impossible à relier | Retenu : remplacement si l'ancien n'existe plus |
| 12 | Doublon avec À traiter de carnet | Retenu : Racines seul juge (décision de Julien) |
| 13 | Performance | Retenu en partie : listes gardées 60 s ; une route par tuile reportée |
| 14 | Lecture seule de carnet | Retenu |
| 15 | Nouvelle fiche invisible pour carnet | Retenu : cache de l'arbre vidé après liaison |
| 16 | Date précise de carnet face à une année seule | Reporté (ligne « Compléter » plus tard) |
| 17 | Décès coché sans date dans carnet | Reporté, noté |
| 18 | Date reprise du client | Retenu : ligne recalculée par sa clé |
