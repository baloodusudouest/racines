# Reprise — Racines

Fichier à lire en premier dans une nouvelle session, et à mettre à jour à chaque fin de session, dans le même commit
que le code. Le coffre « Maison » (note Racines) fait foi ; le dossier est dans `docs/dossier.md`.

## État (31/12/2026) — 0.13.0 : écrire à la demande de carnet

- `/externe/carnet/nom` et `/externe/carnet/mariage` (`main._porte_carnet`, jeton dédié) ; gestes `Atelier.nom_depuis_carnet` et
  `mariage_depuis_carnet`. Le libellé finit par `transactions.DEPUIS_CARNET` : c'est lui qui donne l'origine « externe » à la ligne
  du Journal (reprise au démarrage comprise). Remplir ou remplacer ce que le propriétaire a vu, jamais autre chose (`attendu`).
- Jamais essayé sur la vraie installation.

## État (22/12/2026) — 0.12.0 : genre manquant, socle 0.18.1, copie de nuit

- **Fait** : tuile « Genre manquant » (`Arbre.sans_genre`, clé `genres` de `_calcul_a_traiter`, `pages/ATraiter.svelte`,
  écriture par `PUT /api/personnes/{h}` `{genre}`) ; boutons à bascule du socle (`data-selection="propre"` dans `AjoutLien`) ;
  appui maintenu au Journal quand le geste a créé un objet ou posé un genre manquant (colonne `ajoute` du registre, `transactions.efface` ; `marquer_a_maintenir`, une seule fois) ;
  « Je ne sais pas » (clé écartée `genre|<poignée>`, liste `genres_laisses`) ; copie de nuit (`main.bases_a_copier`). Tests : `tests/test_012.py`, `tests/test_ecran.py`.
- **Choix** : « Je ne sais pas » reste retenu même si un genre posé plus tard est annulé (la personne revient dans
  « laissées en inconnu »).
- **À faire côté coffre** (par Vision) : note Racines (version, tuile « Genre manquant », copie de nuit 00:50).
- **Jamais essayé sur la vraie installation** : tuile sur le vrai arbre, copie de nuit sur le NAS, PC et iPhone réels.

## État (21/12/2026) — 0.11.0 : charte commune 0.17.0 (socle 0.17.8)

- **Fait** : rail (À traiter en premier avec son nombre, Arbre, Personnes, Connexion, Réglages ; version en bas → changelog) ;
  ouverture sur l'Arbre (`lib/config.js`) ; À traiter en tuiles (`pages/ATraiter.svelte`, une liste ouverte à la fois) ;
  Réglages du socle sans bloc propre (Restaurer, Journal, état dont « Sauvegarde de Gramps ») ; Connexion
  (`pages/EcranConnexion.svelte` + `lib/connexion/ReglagesCarnet.svelte` : groupes de carnet sur la fiche carnet) ; écran Bascule,
  fiche Treemich, `message_accueil`, `/api/bascule`, `/api/essai-ecriture` retirés ; boutons et échelle de texte du socle
  (`tools/controle_boutons.py`, exception déclarée pour les cases SVG de l'Arbre) ; plus de `confirm()`.
- **Journal commun** (`app/journal.py`, signé, `journal.db`) : lignes de gestes dans `app/arbre/gestes_au_journal.py` ; le registre
  de transactions (`journal.sqlite`, `app/arbre/transactions.py`, classe `Transactions`, ex-`Journal`) reste le moteur d'Annuler ;
  ligne et clé de reprise (`racines-geste-<n°>-<empreinte>`) dans la même transaction ; reprise de l'ancien historique au démarrage
  (`gj.rattraper`, en fond ; `cfg.synchrone` pour les tests) ; annuleurs dans `app/main.py` (`_defaire_geste`, `_defaire_reglage`,
  `_defaire_liaison_carnet`, suggestions écartées).
- **Contrats inchangés** : `/health`, `/externe/sauvegarde`, `/api/maison/services` (sans la fiche Treemich, avec `reglages` sur
  carnet), `/api/maison/a-traiter` (+ tuile `donnees`), corps envoyés à carnet, écritures dans Gramps.
- **Hors lot, à faire** : la nouvelle vue de l'arbre (lignée ascendante, descendants directs, frères et sœurs, conjoints, sans cousins).
- **À faire côté coffre / stack** (par Vision) : note Racines, flux Treemich → Racines (retiré), tuile, variables `RACINES_TREEMICH_*`
  et `CARNET_TREEMICH_*` de la stack, `homelab.yml`. (Copie de nuit : faite en 0.12.0.)
- **Jamais essayé sur la vraie installation** : la reprise de l'ancien historique au Journal sur les vrais gestes, Annuler d'un geste
  sur le vrai Gramps Web depuis le Journal, l'alerte « Dossier de données », l'affichage sur PC et iPhone réels.

## État (19/12/2026) — 0.10.0 : listes repliables

- `Repliable` du socle 0.15.0 (ouvertes jusqu'à 5 éléments, repliées au-delà, aucune mémoire) : voir `CHANGELOG.md` pour les listes. Laissées telles quelles : navigation et onglets, liste « Tout l'arbre » et « Modifiées récemment » de Personnes (liste principale de l'écran), résultats de recherche d'une personne à relier, listes de personnes de la fiche (parents, conjoints, enfants, frères et sœurs : elles se modifient sur place), suggestions de la fiche, arbre dessiné, cases à cocher et choix de formulaires, tuiles de À traiter, listes du guide d'un service.
- À décider avec Julien : replier aussi « Tout l'arbre » (Personnes) et les listes de personnes de la fiche ?
- Jamais essayé sur la vraie installation : l'affichage sur PC et iPhone réels.

## État (18/12/2026) — 0.9.0 : la fiche en brouillon, enregistrée d'un coup

- « Modifier la fiche » : identité, mariages, ajouts (nouvelles personnes ou personnes de l'arbre, avec « Avec qui ? »),
  retraits ; « Enregistrer » = un seul geste (`Atelier.enregistrer_fiche`, `POST /api/personnes/{h}/fiche`), un seul
  Annuler. Règles, choix de Julien et verdicts d'Ultron : `docs/fiche-en-brouillon.md`. Écran : `pages/Fiche.svelte`,
  `components/LigneAjout.svelte`, garde de sortie `lib/brouillon.svelte.js` (App.svelte, `naviguer`).
- Jamais essayé sur la vraie installation : tout (lot dans le vrai Gramps Web, Annuler du lot, « Abandonner ? » sur
  iPhone).

## État (13/12/2026) — 0.8.1 : champ d'échange avec carnet `arbre` (avant `treemich`) dans `app/carnet.py` (lier, retirer) et `app/arbre/controles.py` (contacts hors de l'arbre, désaccords). À déployer avec carnet 3.23.0. Jamais essayé sur la vraie installation.

## État (13/12/2026) — 0.8.0 : groupes de carnet (réglage `groupes_carnet`, `controles.groupe_montre`, `visages_caches`, `GET /api/carnet/groupes`, carnet 3.21 nécessaire pour les groupes) ; contrat 4 (`TUILES_A_TRAITER`, `_calcul_a_traiter`, `A_TRAITER`, middleware `_oublier_a_traiter`). Jamais essayé sur la vraie installation.

## État (13/12/2026) — 0.7.0 : tranche 4, la suite d'« À traiter »

- `app/arbre/controles.py` (incohérences, visages et contacts hors de l'arbre, désaccords de dates), `app/carnet.py`
  (client des routes `/racines/` de carnet 3.20, jeton dédié `RACINES_CARNET_JETON`), routes `/api/immich/ajouter`,
  `/api/immich/relier`, `/api/carnet/ajouter`, `/api/carnet/relier`, `/api/carnet/trancher` (par clé), Annuler qui
  retire la liaison carnet (`journal.suites`). Règles et verdicts d'Ultron : `docs/tranche-4.md`.
- Variables nouvelles : `RACINES_CARNET_URL` (défaut `http://carnet:8096`), `RACINES_CARNET_JETON` (aussi dans carnet).
- Jamais essayé sur la vraie installation : tout (iCloud, Immich, carnet réels).
- Reste : tranche 5 (métier, notes, sources, Paperless, photos) ; ligne « Compléter » quand carnet a la date précise
  et l'arbre l'année seule (Ultron 16) ; décès coché sans date dans carnet (Ultron 17).

## État (13/12/2026) — 0.6.1 : prénom et nom sur deux lignes dans les cases de l'arbre (`case()` rend `prenoms` et `nom_famille`).

## État (13/12/2026) — 0.6.0 : tranche 3, l'arbre 2D

- `modele.autour` (rangs −2…+2, familles à tracer), `dates.annee_texte`, routes `/api/arbre`, `/api/arbre/{h}`,
  réglage `personne_depart`, `pages/Arbre.svelte` (grille, traits, appui long 550 ms, `api.post …/liens`). Lien Sillage
  `/#/chemin/<id Immich>` par `maison.Annuaire`. Jamais essayé sur la vraie installation (vignettes Immich dans le SVG,
  appui long sur iPhone, arbre de 281 personnes).

## État (13/12/2026) — 0.5.3 : revue d'Ultron (fin de tranche 2)

- `modele.proches`, `gestes._cites_ailleurs`, `Journal.perimer` (appelé par `vider` / `restaurer`), état PERIME.
  carnet 3.19 signale deux contacts reliés à la même personne de l'arbre. Leçons : `socle/docs/lecons.md` § 30.
  Jamais essayé sur la vraie installation.

## État (13/12/2026) — 0.5.2 : « Demi-frère par … »

- `fiche.freres[].parents_possibles`, `gestes.demi`, route `/api/personnes/{h}/demi`, boutons dans `pages/Fiche.svelte`.
  Jamais essayé sur la vraie installation.

## État (13/12/2026) — 0.5.1 : visage Immich choisi dans une fusion

- `app/immich.py` (lecture), `Atelier.immich`, `gestes._visage`, route `/api/immich/vignette/{id}`, fiche Connexion
  « Immich », choix du visage dans `pages/ATraiter.svelte`. Variable nouvelle `RACINES_IMMICH_CLE`. Jamais essayé sur la
  vraie installation.

## État (13/12/2026) — 0.5.0 : doublons et fusion

- `modele.doublons`, `modele.richesse`, `gestes.fusionner`, `gestes._dedoubler`, route `/api/doublons/fusionner`,
  section Doublons de `pages/ATraiter.svelte`, bandeau de la fiche. Attribut `id fusionné` (carnet 3.18 :
  `GrampsArbre.alias`, `Carnet.liaison(s)` traduisent l'ancien identifiant). Reste : si les deux fiches étaient reliées
  à deux contacts carnet différents (sans attribut « carnet » dans Gramps), Racines ne le voit pas encore. Jamais
  essayé sur la vraie installation.

## État (13/12/2026) — 0.4.0 : À traiter (noms à séparer, liens suggérés)

- `modele.noms_a_separer`, `modele.suggestions`, route `/api/a-traiter`, écran `pages/ATraiter.svelte`. Clés écartées
  partagées (`nom|<poignée>`, `<enfant>|<depuis>|<vers>`). Jamais essayé sur la vraie installation.

## État (13/12/2026) — 0.3.3 : contrôle par l'horodatage « change » ; suggestion des fratries sans parents

- **Essayée sur la vraie installation le 13/12/2026** : ajout d'un enfant, Annuler, suggestions — ça marche. Pas encore confirmés : suppression d'une personne, « Ouvrir dans Gramps ».

- Les transactions de Gramps sont en forme brute (types en objets) : ne jamais comparer un objet de transaction à un
  objet lu par GET champ à champ ; comparer `change`.

## État (13/12/2026) — 0.3.2 : demi-frères, « aussi l'enfant de… ? »

- Demi-frères et sœurs calculés dans `modele.fiche` (champ `demi_par`) ; suggestions dans `modele.suggestions`, geste
  `gestes.rattacher`, suggestions écartées dans `journal.sqlite`. carnet 3.17 transmet aussi les demi-frères à Sillage.

## État (13/12/2026) — 0.3.1 : ETag de cache contourné

- 0.3.1 : premier geste réel (ajout d'un enfant) → 412 à chaque PUT, ETag du GET = celui du cache des requêtes de
  gramps-web-api. Contrôle désormais par la transaction rendue (état « old » = objet lu) ; If-Match gardé comme
  premier filet, abandonné pour la session dès qu'un 412 se montre faux (`Gramps.etag_douteux`).

## État (13/12/2026) — 0.3.0 : tranche 2, fiche, liens, ajout, Annuler

- Bascule faite le 13/12/2026 (00:20–01:00) : arbre dans Gramps Web, restauration jouée équivalente, carnet 3.16 lit
  Gramps (`CARNET_ARBRE=gramps`). Treemich gelé ; porte de 7 jours jusqu'au 20/12/2026, puis retrait de Treemich.
- 0.3.0 : écrans Personnes et Fiche, gestes (ajouter, modifier, relier, retirer, mariage / divorce, supprimer),
  Annuler (bandeau + journal). Règles dans `docs/tranche-2.md` (cadrage de Julien + verdicts sur le rapport d'Ultron).
  Code : `app/arbre/` (dates, modele, gestes, journal) ; client Gramps étendu dans `app/bascule/gramps.py` ; faux
  Gramps de la tranche 2 : `tests/faux_gramps.py`.
- **Jamais essayé sur la vraie installation (0.3.0)** : ETag / If-Match de bout en bout (**essayé : faux 412**, voir 0.3.1), `POST /transactions/?undo=true`
  avec le compte Editor et son refus, DELETE d'une personne, `POST /objects/` avec une famille vers des personnes
  existantes, gestes pendant que Julien édite dans Gramps Web, relecture par carnet après un geste (cache de 120 s),
  lien « Ouvrir dans Gramps » (`/person/<gramps_id>`), dates à modificateur vues dans carnet / Sillage (« vers 1920 »
  y devient 1920).

## État précédent — 0.2.2 : tranche 1, bascule et sauvegarde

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

1. Julien : déployer 0.3.0 ; essayer un geste sur une personne sans importance, puis l'Annuler ; vérifier le bouton
   « Ouvrir dans Gramps ».
2. 20/12/2026 : fin de la porte, retrait de Treemich de la stack (coffre : homelab yml, Ports, tuile, flux).
3. ~~Tranche 3 : arbre 2D~~ (0.6.0).
4. Tranche 4 : À traiter, suite (0.4.0 a les noms à séparer et les liens suggérés) — visages Immich et fiches carnet hors arbre → ajout, doublons → fusion, incohérences,
   désaccords de dates). Tranche 5 : métier, notes, Paperless, sources, photos.
