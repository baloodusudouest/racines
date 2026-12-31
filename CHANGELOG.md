# Journal des versions — Racines

## 0.13.0 — 31 décembre 2026 (un nom ou un mariage écrits à la demande de carnet)
- Demande du propriétaire : corriger l'arbre depuis « À traiter » de carnet (3.28.0). carnet n'écrit pas dans Gramps : il le demande à Racines, qui reste seul à écrire l'arbre.
- `POST /externe/carnet/nom` `{personne, attendu, prenoms, nom}` : écrit le nom d'une personne. Refusé (409, rien d'écrit) si le nom de l'arbre n'est plus celui que carnet a montré (`attendu`, comparé dans le geste), si le prénom ou le nom est vide, ou si la personne a plusieurs noms de famille dans l'arbre.
- `POST /externe/carnet/mariage` `{a, b, date}` : pose la date de mariage d'un couple qui n'en a pas. Une autre date déjà dans l'arbre n'est jamais remplacée (409).
- Les deux : jeton dédié `RACINES_CARNET_JETON` (le même que dans l'autre sens ; le jeton commun est refusé ; vide : 404), réponse `{ok, ecrit}`, même demande rejouée sans effet, lecture seule respectée. Aucune variable nouvelle.
- **Journal** : « Nom de … corrigé (depuis carnet) », « Mariage de … (depuis carnet) », origine « externe », avec **Annuler** comme tout geste.
- Tests : `tests/test_013.py`.
- **Jamais essayé sur la vraie installation.**

## 0.12.0 — 22 décembre 2026 (genre manquant, rattrapage du socle 0.18.1, copie de nuit)
- **À traiter › Genre manquant** (demande du propriétaire) : une tuile avec le nombre de personnes dont Gramps ne connaît pas le genre. Ouverte, elle liste nom et dates connues ; « Femme » ou « Homme » écrit tout de suite (même geste que la fiche : ligne au Journal, Annuler), et la personne sort de la liste. « Je ne sais pas » la retire de la liste et du nombre sans rien écrire dans Gramps (choix gardé par Racines, annulable au Journal) ; un lien en bas de la liste retrouve les personnes laissées en inconnu pour leur poser un genre plus tard. Le nom ouvre la fiche. Rien n'est deviné d'après le prénom ; « Autre » compte comme un genre posé. Une personne sans prénom ni nom peut aussi recevoir son genre. En lecture seule, le bouton dit pourquoi. Le nombre entre dans le total d'À traiter, le même à l'écran et pour l'Anneau (tuile `genres` de `/api/maison/a-traiter`).
- **Boutons à bascule** (socle 0.17.9) : choisi = plein, à la couleur de l'appli ; pas choisi = contour. La liste des résultats d'« Ajouter un lien » garde son style.
- **Journal** : « Annuler » d'un geste qui a **créé** quelque chose dans l'arbre ou **posé un genre** qui manquait (l'annuler l'efface) demande un appui maintenu, y compris sur les lignes écrites avant cette version. Le bandeau « Annuler » juste après le geste ne change pas.
- **Copie de nuit** à 00:50 (nouvelle) : `journal.db` et le registre des transactions `journal.sqlite`, dans `copies/` du dossier de données (`journal-derniere.db` et `journal-sqlite-derniere.db`).
- Socle 0.18.1 : `maison.py`, `journal.py`, `services/`, `button.svelte`, `BoutonMaintenu.svelte`, `Journal.svelte`.
- **Jamais essayé sur la vraie installation** : la tuile sur le vrai arbre, la copie de nuit sur le NAS, l'affichage sur PC et iPhone réels.

## 0.11.0 — 21 décembre 2026 (charte commune 0.17.0 : À traiter en tuiles, Journal commun, Bascule retirée)
Racines passe à la charte commune 0.17.0 (revue des écrans du 20/12/2026, décisions de Julien). Rien ne change dans ce que Racines écrit dans Gramps Web, ni dans ce que lisent carnet, Sillage et l'Anneau : les routes `/health`, `/externe/sauvegarde`, `/api/maison/services` et `/api/maison/a-traiter` gardent leur forme (seule s'ajoute la tuile `donnees`, voir plus bas), et les corps envoyés à carnet (`/racines/contacts`, `groupes`, `liaison`, `deliaison`, `date`) sont les mêmes.

### Interface
- **Rail** : icône et nom de l'appli, **À traiter** en premier (avec son nombre, le même que celui de l'Anneau), puis Arbre et Personnes, puis Connexion et Réglages en dernier ; la version est en bas du rail et ouvre le journal des versions (iPhone : en bas de Réglages). L'appli s'ouvre sur l'**Arbre**. Plus aucun surtitre (« Racines », « Arbre » au-dessus des titres).
- **Écran Bascule retiré**, avec la fiche **Treemich** de Connexion (Treemich sort de la stack) : Connexion garde L'Anneau, Gramps Web, carnet et Immich, une fiche par service. La commande `python -m app.bascule` en console et les instantanés du dossier `bascule/` restent.
- **À traiter** en tuiles du socle : une tuile par type de chose à faire (noms, liens, doublons, incohérences, dates différentes de carnet, visages, contacts), une tuile à 0 n'est pas affichée, tout à 0 : « Rien à traiter. » ; toucher une tuile ouvre sa liste dessous (une seule à la fois) ; `#/a-traiter?tuile=<id>` (Anneau) ouvre la bonne liste. Nouvelle tuile « Dossier de données » quand le dossier refuse l'écriture (jamais acceptable).
- **Réglages** : plus de bloc propre à l'appli (ses deux réglages vivent là où ils servent : la personne au centre de l'arbre se pose depuis l'Arbre, les groupes de carnet sont sur la fiche carnet de Connexion) ; puis Restaurer les réglages, **Journal**, lignes d'état (Données, Écriture, **Sauvegarde de Gramps**), version et déconnexion. Le bloc « Dossier de données » et son bouton « fichier témoin » disparaissent (une ligne d'état et l'alerte d'À traiter les remplacent) ; plus de bandeau « lecture seule » avec un nom de variable (la ligne d'état le dit, et la fiche le dit sous son titre).
- **Connexion** : le réglage des groupes de carnet est sur la fiche de carnet (« Réglage : carnet », avec son Enregistrer).
- **Journal commun** (remplace « Journal des gestes ») : une ligne par chose faite, en phrase, avec **Annuler** (voir Serveur). Le bandeau « Annuler » après un geste passe par la même route.
- **Plus de fenêtre du navigateur** : « Abandonner les changements de la fiche ? » et « Abandonner » sont des questions dans la page ; **Supprimer la personne** se confirme par un appui maintenu (`BoutonMaintenu`) au lieu de retaper le nom (le serveur reçoit toujours le nom et le compare).
- Boutons du socle partout (plus de `<button>` écrit à la main, sauf les cases SVG de l'arbre : exception déclarée dans `tools/boutons_nus_permis.txt`), échelle de texte commune, dates communes, tutoiement. Couleur châtaigne `#a77a5f` inchangée ; `--app-texte` (4,52:1 sur la carte) et `--app-contraste` (4,85:1 sur la couleur) ajoutés.

### Serveur
- Socle `maison.py` 0.17.8 et `journal.py` (Journal commun) copiés par `tools/diffuser_maison.py --journal` ; `Reglages(secrets=…)` (aucun réglage secret, liste explicite et test qui cherche les valeurs des variables secrètes dans toutes les réponses GET).
- **Journal commun** (`journal.db`) : une ligne par geste écrit dans Gramps (`arbre/gestes_au_journal.py`). L'ancien registre de transactions (`journal.sqlite`, classe `Transactions`, ex-`Journal`) reste le moteur d'**Annuler** : l'annuleur relit le registre, vérifie le numéro et l'empreinte du geste, puis demande à Gramps de défaire les transactions du geste en un seul envoi, **refusé en entier si un objet a changé depuis**. Ligne et clé de reprise (`racines-geste-<n°>-<empreinte>`) sont écrites dans la même transaction ; l'ancien historique est repris au démarrage (en fond), sans doublon ; un geste d'avant une restauration de l'arbre est repris non annulable. Lignes aussi pour : « Non » sur une suggestion (annulable), changement et restauration de réglages (annulables si la valeur n'a pas changé depuis), « Relier à une fiche… » dans carnet (annulable si carnet relit encore ce lien), date écrite dans carnet (non annulable : iCloud), sauvegarde de nuit (automatique). Annuler un « Ajouter à l'arbre » retire aussi la liaison posée dans carnet, comme avant.
- `GET /api/etat` (données, écriture, dernière sauvegarde de Gramps), `GET /api/changelog` (`COPY CHANGELOG.md` dans le Dockerfile), `GET /api/reglages` rend aussi `noms`, essai d'écriture du dossier de données au démarrage et toutes les heures (tâche « ecriture-du-dossier » dans `/health`), tuile `donnees` dans `/api/a-traiter` et `/api/maison/a-traiter`.
- Toute écriture sous `/api/` (et `POST /api/maison/services/<id>/verifier`) exige la même origine.
- Retirés : `GET /api/bascule`, `POST /api/essai-ecriture`, l'ancien `GET /api/journal` (`{"gestes": …}`), le réglage `message_accueil` (il n'affichait que l'écran Bascule ; une ancienne sauvegarde qui le porte est lue sans lui), l'essai de la fiche Treemich. `app/bascule/treemich.py` reste pour `python -m app.bascule instantane`.
- **Après la revue d'Ultron** : la route `POST /api/journal/<n>/annuler` voulait dire « geste n » en 0.10 et « ligne n » depuis cette version ; un écran resté ouvert tomberait sur une autre ligne. Elle exige maintenant `{le, phrase}` (renvoyés par chaque geste) et répond 409 « Recharge la page » sinon ; l'interface se recharge d'elle-même (une fois) quand le serveur annonce une autre version. « Relier à une fiche » lit carnet avant (déjà relié : rien d'écrit ; lien précédent gardé et remis par Annuler) ; carnet qui répond « rien retiré » est dit ; dossier de données refusé : aucun geste ne part, et un geste que le registre ne peut pas noter est défait dans Gramps ; « Défait dans Gramps, mais pas noté » dit juste ; le rattrapage lit les lignes avant le registre ; `vider` et `restaurer` en console rendent leurs lignes non annulables aussitôt.
- Tests : `tests/test_charte.py` (Journal, état, changelog, même origine, secrets, fiches), tests d'écran réécrits (PC, iPhone et 360 px), `tests/test_controle_boutons.py`.
- Contrôles : `python3 tools/controle_boutons.py` et `python -m pyflakes app/*.py` en CI.
- **Jamais essayé sur la vraie installation** : le passage de l'ancien historique au Journal commun sur les vrais gestes ; Annuler d'un geste sur le vrai Gramps Web via le Journal ; l'alerte « Dossier de données » sur un vrai dossier refusé ; l'affichage sur PC et iPhone réels. Hors de ce lot (à faire) : la nouvelle vue de l'arbre (lignée ascendante, descendants directs, frères et sœurs, conjoints, sans cousins).

## 0.10.0 — 19 décembre 2026 (listes repliables)
Choix de Julien (19/12/2026) : toute liste vit dans un bloc qu'on peut replier pour moins faire défiler ; ouverte au départ jusqu'à 5 éléments, repliée au-delà ; aucune mémoire de l'état (un rechargement repart de l'état de départ). Composant `Repliable` du socle 0.15.0 (`frontend/src/lib/components/Repliable.svelte`, copié tel quel).
- **Listes passées dans `Repliable`** : À traiter › Fiches aux noms collés, › Doublons à regarder, › Liens à confirmer, › Fiches incohérentes, › Dates à départager, › Visages Immich hors de l'arbre, › Contacts carnet hors de l'arbre ; Réglages › Gestes, › Différences avec les réglages actuels ; Bascule › Écarts (forcée ouverte), À vérifier, Non repris, Hors comparaison, › Champs pas encore traduits, › Écarts avec la sauvegarde. Les listes d'À traiter se replient sous leur titre : les tuiles du haut y mènent toujours.
- **Laissées telles quelles** : navigation et onglets, liste « Tout l'arbre » et « Modifiées récemment » de Personnes (liste principale de l'écran), résultats de recherche d'une personne à relier, listes de personnes de la fiche (parents, conjoints, enfants, frères et sœurs : elles se modifient sur place), suggestions de la fiche, arbre dessiné, cases à cocher et choix de formulaires, tuiles de À traiter, listes du guide d'un service.
- Test : `test_liste_de_plus_de_5_lignes_repliee_au_depart` (écran PC et iPhone : sept lignes à vérifier, liste repliée au départ, s'ouvre au clic, se referme, rechargement : repliée de nouveau).
- **Jamais essayé sur la vraie installation** : l'affichage sur PC et iPhone réels.

## 0.9.0 — 18 décembre 2026 (la fiche en brouillon, enregistrée d'un coup)
- **Modifier la fiche** (demande de Julien) : toute la fiche passe en modification — identité, mariages, liens à
  retirer, et des **personnes à ajouter** comme parent, conjoint, enfant, frère ou sœur (nouvelles : prénoms, nom,
  genre, date de naissance ; ou déjà dans l'arbre). Rien n'est écrit avant **Enregistrer** : tout part d'un coup, en
  **un seul geste** au journal, **un seul Annuler** ; une écriture qui échoue défait tout.
- **Avec qui ?** sur chaque parent, enfant, frère ou sœur : familles de l'arbre et personnes du brouillon ; Racines
  propose (enfant → le conjoint ajouté ici, deuxième parent → le premier, frère → par le parent ajouté ici), Julien
  confirme. Nom de la fiche pré-rempli pour un enfant, un frère ou une sœur.
- Barre fixe en bas : nombre de changements, Abandonner, Enregistrer. Un refus garde le brouillon et pointe le champ
  en cause. Quitter la fiche (ou l'onglet) avec des changements demande confirmation.
- Les « + parent / + enfant… » ouvrent la fiche en modification ; suggestions, « Demi-frère par … » et suppression
  restent immédiates (hors modification). À traiter garde l'ajout immédiat.
- Serveur : `Atelier.enregistrer_fiche`, route `POST /api/personnes/{h}/fiche`, `choix_ajout` dans la fiche ; étapes
  sorties des gestes (`_ecrire_identite`, `_ecrire_couple`, `_ecrire_retrait`). Règles et verdicts d'Ultron :
  `docs/fiche-en-brouillon.md`.

## 0.8.1 — 13 décembre 2026 (échanges avec carnet 3.23 : « arbre » au lieu de « treemich »)
- carnet 3.23 ne parle plus de Treemich : le champ d'échange s'appelle `arbre` dans `GET /racines/contacts` (identifiant de la fiche de l'arbre reliée) et dans le corps de `POST /racines/liaison` et `POST /racines/deliaison` (`{uid, arbre}`). Racines suit (`app/carnet.py`, `app/arbre/controles.py`). **À installer avec carnet 3.23.0** : avec un carnet plus ancien, les contacts paraissent tous hors de l'arbre et les liaisons sont refusées.
- L'attribut de Gramps « treemich » (ancien identifiant posé par la bascule) garde son nom : c'est une donnée de l'arbre, lue aussi par carnet.

## 0.8.0 — 13/12/2026 — groupes de carnet ; « À traiter » lu par l'Anneau (contrat 4)

- **Groupes de carnet** (demande de Julien) : Réglages › « Groupes de carnet dans « À traiter » » : les contacts hors de
  l'arbre ne sont proposés que s'ils sont dans un groupe coché (un seul suffit) ; « Sans groupe » coché au départ,
  aucun autre ; les proches toujours ; le visage Immich d'un contact caché est caché aussi. Un contact caché se crée
  toujours à la main dans Personnes. Groupes lus chez carnet 3.21 (`GET /racines/groupes`, champ `groupes`) ; avec un
  carnet plus ancien, tout contact compte « sans groupe ».
- **Contrat 4** (socle 0.14.0, maison.py 0.12.0) : `GET /api/maison/a-traiter` (session ou `ANNEAU_CLE`) rend les sept
  tuiles de l'écran (noms, liens, doublons, incoherences, desaccords, visages, contacts), le même calcul ; relu après
  chaque geste réussi. L'Anneau ouvre `#/a-traiter?tuile=<id>` : l'écran défile jusqu'à la tuile
  (`AllerALaTuile.svelte`) ; le routeur ignore ce qui suit « ? ».

## 0.7.0 — 13/12/2026 — tranche 4 : la suite d'« À traiter »

- **Incohérences** de dates : décès avant la naissance, date dans le futur, enfant né avant son parent, parent de moins
  de 14 ans à la naissance (choix de Julien), naissance après le décès de la mère (ou plus d'un an après celui du père).
  Seuls les liens de naissance sont contrôlés (pas l'adoption ni les beaux-parents) ; une date à qualificatif,
  estimée, calculée ou d'un autre calendrier n'est jamais comparée. Pas de contrôle d'âge maximal (choix de Julien).
  « Voir la fiche » ou « Normal ainsi ».
- **Dates différentes de carnet** (naissance, décès) : « Garder carnet » (écrit dans l'arbre, annulable),
  « Garder l'arbre » (écrit dans iCloud par carnet, pas annulable ; grisé si la date de l'arbre est incomplète ou si
  iCloud perdrait l'année : 1900, 1604 et avant), « Laisser ». La ligne est recalculée par le serveur au clic, et carnet
  refuse si sa date a changé depuis l'affichage. Comparaison sur la précision commune.
- **Visages Immich hors de l'arbre** (masqués d'Immich exclus) et **contacts carnet hors de l'arbre** (proches ou
  reliés à Immich) : « Ajouter à l'arbre » puis relier tout de suite (+ parent, + enfant, + conjoint, + frère ou sœur),
  « Relier à une fiche… » (recherche), « Pas dans l'arbre ». Un même humain n'est montré qu'une fois. Un contact ajouté
  est relié à sa nouvelle fiche dans carnet ; **Annuler** retire aussi cette liaison. Si carnet n'a pas pu relier, la
  ligne propose « Relier à <la fiche créée> » au lieu d'un nouvel ajout.
- Relier un visage à une fiche dont l'ancien visage a disparu d'Immich le remplace.
- Le nombre d'« À traiter » ne compte pas visages et contacts (ce sont des pistes). Listes d'Immich et de carnet
  gardées 60 s. Connexion : tuile **carnet** (jeton dédié `RACINES_CARNET_JETON`, le même dans carnet 3.20).
- Il faut **carnet 3.20.0**.

## 0.6.1 — 13/12/2026 — prénom et nom sur deux lignes dans l'arbre

- Demande de Julien : les noms longs débordaient des cases. Prénom sur une ligne, nom (en gras) sur la suivante,
  années dessous ; coupés par « … » au besoin, nom complet au survol. Cases un peu plus grandes.

## 0.6.0 — 13/12/2026 — tranche 3 : l'arbre 2D

- Onglet **Arbre**, premier écran : l'arbre de travail centré sur une personne (choix de Julien) : 2 générations
  au-dessus (parents, grands-parents), 2 en dessous (enfants, petits-enfants) ; sur la ligne du centre, frères et
  sœurs (demi compris) à gauche, conjoints à droite ; vignette Immich ronde dans chaque case (initiales sinon).
- Un toucher recentre ; « Fiche », « Voir dans Sillage » (page chemin, adresse lue dans l'annuaire de l'Anneau),
  « Ouvrir l'arbre ici » (personne de départ, réglage `personne_depart`, choisie une fois) ; recherche « Aller à une
  personne ».
- **Relier dans l'arbre** : appui long sur une personne, puis toucher une autre ; Racines demande le type de lien
  (parent, enfant, conjoint, frère ou sœur) et, s'il le faut, « dans quelle famille ? » ; annulable.
- Rangs et ordre calculés par le serveur (`/api/arbre`, `/api/arbre/{h}`, `modele.autour`), dessin SVG maison.
- Fiche : « Voir dans l'arbre ».

## 0.5.3 — 13/12/2026 — revue d'Ultron (fin de tranche 2)

- Fusion refusée entre parent et enfant ou conjoints (un père et son fils de même nom ne sont plus proposés en doublon).
- Une erreur imprévue pendant un geste défait ce qui est écrit ; une écriture faite sur un objet changé entre-temps est
  suivie et défaite avec le geste.
- Annuler refusé quand un objet créé par le geste (lieu, personne, famille) sert depuis ailleurs : Gramps annule un ajout
  par une suppression brute, sans nettoyer ce qui y renvoie.
- Fusion : la fiche gardée qui prend le « treemich » de l'autre garde aussi sa propre poignée en « id fusionné »
  (carnet ne perd aucun lien) ; seules les familles aux deux mêmes parents sont réunies (les familles d'un seul parent
  restent « à part ») ; deux mariages aux dates différentes sont gardés tous les deux.
- Pas de suggestion « aussi l'enfant de… » pour quelqu'un qui a déjà ses parents.
- « Demi-frère par » refuse la personne elle-même ; « entre mars 1920 et 1920 » compris ; année 0 refusée ; vignette
  Immich gardée en cache ; après `vider` / `restaurer`, les gestes d'avant sont « périmés » (plus d'Annuler).
- Écarté : comparer aussi les champs en plus de l'horodatage `change` (risque de refaire le faux 412 ; risque restant :
  deux écritures dans la même seconde).

## 0.5.2 — 13/12/2026 — « Demi-frère par … »

- Vu par Julien : un frère « sans parents écrits » qui a pourtant ses parents. La mention parlait du lien (fratrie
  venue de Treemich, sans parent commun), pas de la personne : elle dit désormais « sans parent commun écrit ».
- Sous un tel lien, un bouton par parent de l'autre : « Demi-frère par <parent> ». Un clic note ce parent pour la
  personne de la fiche (famille à part, ses autres parents gardés), puis retire le lien de fratrie en double ; la
  fiche montre « demi-frère par … ». Annulable.

## 0.5.1 — 13/12/2026 — deux visages Immich différents dans une fusion

- Vu sur la vraie installation : « Fusion refusée : … deux visages Immich différents », alors qu'Immich n'a plus
  qu'une personne de ce nom (l'autre lien pointait vers un visage fusionné ou supprimé dans Immich).
- Racines lit Immich (`RACINES_IMMICH_CLE`, droit person.read seulement, rien d'écrit) : si un seul des deux visages
  existe encore, il est gardé sans question ; si les deux existent (ou si Immich ne répond pas), la fusion demande
  lequel garder, avec nom et vignette. Fiche Connexion « Immich ».

## 0.5.0 — 13/12/2026 — doublons et fusion

- Demande de Julien : proposer de fusionner deux fiches, ou dire qu'il s'agit de deux personnes différentes.
- **Doublons probables** (À traiter, et bandeau sur la fiche) : même nom, majuscules et accents ignorés (sauf deux
  années de naissance différentes), ou même lien Immich. Les deux fiches côte à côte ; la plus complète est proposée à
  garder (« Garder plutôt l'autre » possible) ; « Fusionner… » (confirmé) ou « Personnes différentes » (écarté).
- **Fusion par Racines lui-même**, geste par geste (la fusion de Gramps Web ne rend pas sa transaction : Annuler serait
  impossible) : la fiche gardée prend la place de l'autre dans toutes ses familles, reprend naissance, décès, surnom,
  genre, liens Immich / carnet / treemich, et garde l'identifiant que carnet connaissait pour l'autre (attribut
  « id fusionné », lu par carnet 3.18) ; la fiche retirée et ses événements orphelins sont supprimés ; les familles en
  double (mêmes parents) sont réunies. Refus si deux fiches carnet ou deux visages Immich différents. Annulable.

## 0.4.0 — 13/12/2026 — À traiter (nettoyage d'après bascule)

- Demande de Julien : un écran **À traiter** pour régler les « À vérifier » de la bascule. Relu en direct dans Gramps
  (une ligne disparaît dès qu'elle est réglée) :
  - **Noms à séparer** : personnes sans nom de famille dont le prénom a plusieurs mots (nom pas en MAJUSCULES dans
    Treemich) ; coupe proposée (dernier mot = nom), corrigeable sur place ; « Enregistrer » ou « Laisser ainsi » ;
  - **Liens suggérés** : « … est-il aussi l'enfant de … ? » (fratries sans parents, enfant du conjoint) ; « Oui,
    relier » ou « Non ».
- `GET /api/a-traiter` ; « Laisser ainsi » / « Non » écartent la ligne pour de bon (`journal.sqlite`).
- Écran Bascule : la liste « À vérifier » est dite figée au jour de la bascule, à régler dans À traiter.
- Reste pour la tranche 4 : doublons et fusion, incohérences, désaccords de dates, visages Immich, fiches carnet.

## 0.3.3 — 13/12/2026 — le faux 412, pour de bon ; suggestion pour les fratries sans parents

- Vu sur la vraie installation après 0.3.1 : toujours « Gramps Web a changé deux fois ». La transaction rendue par
  Gramps décrit l'objet sous sa forme **brute** (types en objets `{"_class", "string", "value"}`), un GET sous forme
  de texte : la comparaison champ à champ de 0.3.1 échouait toujours. Le contrôle compare maintenant l'horodatage
  `change` de l'objet remplacé à celui de l'objet lu (toute écriture le change).
- Faux Gramps : transactions en forme brute, comme le vrai (20 tests tombaient avec l'ancien contrôle).
- Suggestion nouvelle : un frère ou une sœur « sans parents écrits » (fratrie venue de Treemich) d'une personne qui a
  des parents écrits → « S est-il aussi l'enfant de P et C ? » ; accepter fait entrer S dans cette famille, la fratrie
  vidée disparaît.

## 0.3.2 — 13/12/2026 — demi-frères et sœurs, « aussi l'enfant de… ? »

- Demande de Julien : la fiche montre d'elle-même les **demi-frères et sœurs** (enfants d'une autre famille d'un de
  ses parents), avec « demi-frère par … » ; rien n'est écrit dans Gramps.
- **Suggestion « X est-il aussi l'enfant de C ? »** : un enfant dont P est le seul parent écrit, alors que P est en
  couple avec C. Visible sur la fiche de l'enfant, de P et de C ; « Oui, relier » fait passer l'enfant dans la famille
  du couple (geste annulable) ; « Non » l'écarte pour de bon (gardé dans `journal.sqlite`). `GET /api/suggestions`
  rend la liste de tout l'arbre pour la future tuile À traiter.

## 0.3.1 — 13/12/2026 — « Gramps Web a changé deux fois » sur chaque geste

- Vu sur la vraie installation (ajout d'un enfant) : chaque `PUT` répondait 412. Selon la version de gramps-web-api,
  l'ETag d'un GET est celui du **cache des requêtes** (empreinte de la clé de cache), pas celui de l'objet : le PUT le
  juge faux à chaque fois. Le geste était bien défait (rien d'écrit).
- Désormais, sur 412 : l'objet est relu ; s'il n'a pas changé, il est écrit sans If-Match. Après chaque PUT, l'état
  « old » de la transaction rendue doit être exactement l'objet lu (comme `diff_items`, « change » ignoré) ; sinon le
  PUT est défait aussitôt et le geste recalculé. Un ETag faible ou absent ne bloque plus.
- Faux Gramps : mode « ETag de cache » ; tests du geste réel et d'une écriture faite à côté pendant le geste.

## 0.3.0 — 13/12/2026 — tranche 2 : fiche, liens, ajout, Annuler

- **Personnes** (écran de travail en attendant l'arbre 2D) : les cinq dernières modifiées, tout l'arbre trié par nom,
  recherche sans accents (prénom, nom, surnom, année), « Ajouter une personne ».
- **Fiche** : identité (prénoms, nom, surnom, genre ; « autre » gardé), naissance et décès (date en texte + lieu),
  liens (parents, conjoints avec mariage et divorce, enfants, frères et sœurs) ; + parent / + enfant / + conjoint /
  + frère ou sœur (personne de l'arbre ou nouvelle) ; « Retirer » confirmé ; suppression confirmée en tapant le nom ;
  « Ouvrir dans Gramps » (`RACINES_GRAMPS_LIEN`).
- **Dates en texte** comprises : « 12/03/1921 », « mars 1921 », « vers 1920 », « avant / après 1950 »,
  « entre 1920 et 1925 », « de 1920 à 1925 », « depuis / jusqu'à » ; ce qui est compris s'affiche sous le champ ;
  un texte incompris n'écrit rien.
- **Règles des liens** (docs/tranche-2.md, après l'épreuve d'Ultron) : retirer un parent garde l'autre ; jamais de
  parent ajouté dans une famille sans parents ; question « dans quelle famille ? » posée avant toute écriture ;
  co-parents → couple ; familles à un seul membre supprimées.
- **Écritures sûres** : objet relu juste avant chaque écriture, `If-Match` (ETag fort exigé) ; 412 → ce qui est écrit
  est défait, le geste recalculé une fois ; un geste raté au milieu est défait en un seul envoi.
- **Annuler** : bandeau après chaque geste et journal dans Réglages (`journal.sqlite`) ; un geste = toutes ses
  transactions renvoyées en UN `POST /api/transactions/?undo=true` (jamais `force`) : Gramps annule tout ou refuse
  si un objet a changé depuis.
- Sauvegarde de nuit : comparée par poignée de Gramps (les personnes ajoutées depuis la bascule comptent aussi) ;
  dates « entre » / « de… à » (`<daterange>`, `<datespan>`) relues.
- Tests : faux Gramps qui suit gramps-web-api (familles, ETag, 412, transactions, annulation refusée) ; 47 tests de
  gestes ; écrans Personnes et Fiche sur PC, iPhone, 360 px, et un geste annulé depuis le bandeau.

## 0.2.2 — 13/12/2026 — état des tâches de Gramps illisible

- Vu à la répétition de restauration (13/12/2026, 00:39) : pendant `vider`, `GET /api/tasks/<id>` a rendu une réponse
  qui n'était pas du JSON → arrêt brutal (trace Python). Une réponse illisible n'arrête plus rien : on réessaie, et
  on juge sur le résultat lui-même (Gramps vide pour `vider` et `annuler-ecriture`, toutes les personnes du fichier
  présentes pour `restaurer`).
- Connexion refusée : le message nomme le compte et reprend le motif donné par Gramps (« Invalid username or
  password »…) au lieu de « vérifie le compte de Racines ».

## 0.2.1 — 13/12/2026 — types Gramps envoyés en texte ; écriture ratée retirée

- **Panne vue à la première vraie bascule** (13/12/2026, 00:2x) : Gramps a accepté l'arbre (281 personnes, 51
  familles, 103 événements, 1 lieu) mais la relecture n'a trouvé personne. Cause : les types étaient envoyés en objet
  `{"_class", "string"}` sans « value » ; Gramps (GrampsType.set_object_state) garde alors le type par défaut et
  jette le texte — attribut « treemich », types d'événements et de familles perdus.
- Les types (attributs, événements, rôles, familles) partent désormais en **texte** (« treemich », « Birth »,
  « Married ») : Gramps Web les traduit lui-même (types connus → leur numéro, sinon type libre).
- Le faux Gramps des tests imite cette perte : l'ancienne forme fait échouer 6 tests.
- `python -m app.bascule annuler-ecriture` : retire de Gramps une écriture de bascule ratée, seulement si tout ce que
  contient Gramps a une poignée « tm… » (posée par la bascule) ; compte Owner tapé, confirmation « ANNULER ».
- La relecture affiche le nombre de personnes « hors comparaison » (sans attribut « treemich »).

## 0.2.0 — 13/12/2026 — sauvegarde de Gramps et répétition de restauration

- `app/sauvegarde.py` : chaque nuit à 02:30 (tâche régulière « sauvegarde-gramps », 24 h) et par
  `python -m app.bascule sauvegarder`, export complet **Gramps XML** (`GET /api/exporters/gramps/file`, vivants et
  privés compris) dans <données>/sauvegardes/, gardé 30 jours (7 au moins). La copie hors NAS suit la sauvegarde du
  dossier Docker.
- Chaque sauvegarde est **relue** (XML décodé sans Gramps, d'après `exportxml.py` de Gramps 6.0) et comparée à Gramps
  en ligne (mêmes faits que la bascule) ; résultat dans `sauvegardes/derniere.json` et à l'écran Bascule ; une copie
  incomplète fait échouer la tâche (orange dans l'Anneau).
- Répétition de restauration : `vider` (compte propriétaire tapé dans la console, confirmation « VIDER » ; refusé si une
  personne a été ajoutée après la bascule ou sans sauvegarde relue de moins d'une heure) puis `restaurer` (import dans
  un Gramps vide par `POST /api/importers/gramps/file`, attente de la tâche, comparaison). `verifier-sauvegarde` relit
  une sauvegarde à la demande.
- Client Gramps : en-têtes supplémentaires acceptés (envoi d'un fichier).
- 42 tests (dont 10 de sauvegarde, 1 d'écran de plus).

## 0.1.2 — 13/12/2026 — après l'essai sur le vrai Treemich

- Essai réel du 12/12/2026 : **équivalent** (281 personnes, 29 couples, 107 liens parent → enfant, 40 fratries,
  247 liens Immich, 91 naissances, 3 décès).
- Champs relevés sur le vrai Treemich, tous vides ou par défaut : `dateQualifier` (EXACT), `endYear/Month/Day`, `notes`,
  `citations`, `customLabel`, `familyId`, `nicknames`, `birthDate`, `displayName`. Ils sont désormais connus ; une valeur
  qui apparaîtrait (date « vers », période, note, source) est listée « non repris », jamais perdue en silence.
  Surnoms → `nick` du nom Gramps ; `birthDate` sert de naissance de secours.
- Choix de Julien : liens d'amitié (FRIEND_OF) laissés dans Treemich (une ligne de compte, plus d'écart par lien) ;
  nom entier dans le prénom coupé quand la fin est en MAJUSCULES (exemple inventé : « Léon ORME »), sinon
  « à vérifier » ; doublons gardés tels quels (fusion plus tard dans Racines).
- Lignes « à vérifier » des fratries lisibles (prénom, nom, identifiant).

## 0.1.1 — 12/12/2026 — fiches Connexion : vrais essais avec les comptes

- Sur le NAS, Treemich et Gramps Web s'affichaient « Ne répond pas » (HTTP 401) : l'essai faisait un GET sans compte.
  Désormais (`app/bascule/essais.py`) : Treemich = connexion du compte de carnet (rien d'écrit) ; Gramps Web = jeton du
  compte « racines » puis `GET /api/metadata/` (versions de Gramps et de l'API, nombre de personnes).
- Un mot de passe faux s'affiche clairement (« Gramps Web refuse la connexion (401) : vérifie le compte de Racines »).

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
