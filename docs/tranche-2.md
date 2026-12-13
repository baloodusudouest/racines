# Racines — tranche 2 : fiche, liens, ajout (13/12/2026)

Mode Évolution de VisionQuest. Cadrage avec Julien le 13/12/2026 (choix cliquables). Suit `docs/dossier.md` (porte 2 du
12/12/2026) ; ce qui change par rapport au dossier est marqué **Changement**.

## 1. But

Faire disparaître deux des trois irritants de Treemich : **ajouter une personne** et **corriger les liens**. Voir
l'arbre (arbre 2D) reste la tranche 3. Gramps Web reste la base et l'appli de secours (« Ouvrir dans Gramps »).

## 2. Écrans

- **Personnes** (écran de travail en attendant l'arbre 2D) : « Modifiées récemment » (5), puis toute la liste triée
  par nom ; recherche instantanée sans accents ni majuscules (prénom, nom, surnom, année de naissance) ; bouton
  **+ Ajouter une personne** (formulaire libre).
- **Fiche d'une personne** :
  - identité modifiable : prénoms, nom, surnom, genre (femme, homme, inconnu) ;
  - naissance et décès : date en texte + lieu ;
  - liens : parents, conjoints (avec mariage et divorce : date + lieu, modifiables), enfants, frères et sœurs ; chaque
    lien a « Retirer » (confirmation) ; boutons **+ parent, + enfant, + conjoint, + frère ou sœur** : choisir une
    personne déjà dans l'arbre (recherche) ou en créer une (prénoms, nom, genre, naissance) ;
  - **Supprimer la personne** : confirmation en tapant son nom ; la liste de ce qui part est montrée avant (liens,
    lien Immich, lien treemich/carnet) ;
  - « Ouvrir dans Gramps ».
- **Bandeau Annuler** quelques secondes après chaque geste ; **Journal** des gestes dans Réglages, chacun avec Annuler.
- Hors tranche 2 (choix de Julien) : métier et notes ; ajout depuis un visage Immich ou une fiche carnet (tranche 4,
  avec À traiter) ; fusion (tranche 4, avec les doublons) ; types de parenté (adoption, beau-parent : Gramps Web).

## 3. Dates

Champ texte compris : « 12/03/1921 », « 12 mars 1921 », « mars 1921 », « 1921 », « vers 1920 », « avant 1950 »,
« après 1950 », « entre 1920 et 1925 », « de 1920 à 1925 », « depuis 1920 », « jusqu'à 1925 ». Racines montre ce qu'il a compris avant d'écrire ;
un texte incompris est refusé (rien n'est écrit). Date Gramps : `modifier` 0 (exacte), 1 (avant), 2 (après), 3 (vers),
4 (entre), 5 (de… à), 7 (depuis), 8 (jusqu'à) ; `dateval` de 4 ou 8 valeurs selon le cas (règle de gramps-web-api `DATEVAL_MIN_LENGTH`). carnet et Sillage
lisent `dateval` sans le modificateur : « vers 1920 », « avant 1950 » y deviennent 1920, 1950 (noté, pas corrigé ici).

## 4. Règles des liens (familles de Gramps)

Une famille Gramps = au plus deux parents + des enfants. Les règles de la bascule restent : couple = famille
« Married » ; deux parents sans couple = « Unknown » ; fratrie sans parents = famille sans parents.

| Geste | Écriture |
|---|---|
| + parent P de E | Familles candidates : celles de E qui ont **déjà un parent** et une case libre (jamais une famille sans parents). Aucune → nouvelle famille « Unknown » (P, E). Une seule et E y est le seul enfant → P y entre. Sinon Julien choisit (la famille, en voyant les autres enfants qui auront aussi P pour parent, ou « à part »). Case : la case libre, père d'abord. |
| + enfant E de P | P n'a pas de famille → nouvelle famille (P, E). Une seule → E y entre. Plusieurs → Julien choisit « avec qui » (ou « sans autre parent »). |
| + conjoint C de P | Déjà parents ensemble dans une famille « Unknown » → elle passe en « Married ». Déjà « Married » → refus. Sinon nouvelle famille « Married » (P, C). |
| + frère ou sœur S de P | P n'a pas de famille de parents → nouvelle famille sans parents (P, S). Une seule → S y entre. Plusieurs → Julien choisit. |
| Retirer parent | E sort de la famille de P ; s'il y avait un autre parent Q, E entre dans une famille où Q est seul parent (existante, sinon nouvelle « Unknown » (Q, E)) : E garde Q. |
| Retirer conjoint | Sans enfants : famille supprimée (avec ses événements de mariage et divorce). Avec enfants : la famille passe à « Unknown », mariage et divorce retirés ; les deux restent parents. |
| Retirer frère ou sœur | Seulement si la fratrie est une famille sans parents (S en sort) ; frères par leurs parents → refus, « retire un lien parent ». |
| Mariage / divorce | Événement de la famille (créé, modifié, ou retiré si le texte est vidé). |
| Supprimer la personne | Elle d'abord (Gramps la retire de ses familles), puis ses événements devenus orphelins (ceux encore cités ailleurs restent), puis les familles à un seul membre ; une famille « Married » restée avec un seul parent passe en « Unknown ». |

Après chaque geste : une famille qui n'a plus qu'un membre est supprimée ; une famille « Married » avec un seul parent
passe en « Unknown ». Un lieu tapé reprend le lieu existant du même nom (sans accents ni majuscules ; le premier s'il y
en a plusieurs), sinon un lieu est créé. Genre « autre » (3, venu de Treemich) gardé tel quel.

## 5. Écritures, Annuler, sécurité

- Chaque écriture relit l'objet juste avant (GET **sans paramètre**, seul cas où l'ETag est celui de l'objet) puis
  `PUT` avec `If-Match` ; pas d'ETag ou ETag faible `W/` → refus. Sur 412 : ce qui est déjà écrit est annulé, le geste
  est recalculé une fois, puis message. Une personne créée porte ses `birth_ref_index` / `death_ref_index`
  (`POST /objects/` ne les calcule pas).
- Un geste = une ou plusieurs écritures de Gramps (`POST /api/objects/`, `PUT`, `DELETE`), chacune rend sa
  transaction (ancien et nouvel état des objets). Le journal (SQLite dans le dossier de données) garde le geste et ses
  transactions. Annuler un geste = **toutes** ses transactions mises bout à bout, en **un seul** envoi : Gramps
  l'applique en une transaction, tout ou rien. Une écriture refusée au milieu d'un geste : ce qui était déjà écrit est
  annulé aussitôt, de la même façon.
- **Changement (arbitrage 7 du Conseil)** : Annuler passe par `POST /api/transactions/?undo=true` **sans `force`** —
  c'est l'Annuler de Gramps Web lui-même : il refuse si un objet a changé depuis (« Object has changed »), ce qui donne
  exactement le refus clair voulu. Le Conseil avait écarté ce point d'entrée ; il n'est utilisé que pour annuler, jamais
  pour écrire ni forcer.
- Un seul geste à la fois (verrou d'un seul processus : Racines garde un seul travailleur) ; lecture seule (`RACINES_LECTURE_SEULE`, `MAISON_LECTURE_SEULE`) : refus avant
  toute écriture, rien au journal.
- Compte « racines » Editor : ajouter, modifier, supprimer un objet et annuler sont permis à ce rôle (relevé dans
  gramps-web-api : `PERMISSIONS[ROLE_EDITOR]`).
- « Ouvrir dans Gramps » : `RACINES_GRAMPS_LIEN` (adresse Tailscale de Gramps Web, vide = bouton caché) +
  `/person/<gramps_id>`.

## 6. Critères de fin (tranche 2)

1. Tests d'API sans réseau, sur un faux Gramps qui suit gramps-web-api (familles mises à jour, ETag, 412, transactions,
   annulation refusée si un objet a changé) : chaque geste du tableau, ses refus, et son Annuler.
2. Dates : chaque forme du § 3 comprise, aller-retour texte → Gramps → texte ; texte incompris refusé.
3. Lecture seule prouvée : aucun appel d'écriture au faux Gramps.
4. Après une série de gestes puis leurs Annuler, le faux Gramps revient à son état de départ (champ « change »
   ignoré, comme `diff_items`).
5. carnet relit l'arbre modifié (même forme de familles que la bascule) : test sur `GrampsArbre` de carnet hors dépôt.
6. Écrans Personnes et Fiche sur PC et iPhone : aucune erreur, aucun débordement horizontal.

## 7. Épreuve d'Ultron (13/12/2026) — verdicts de Vision

Rapport orange, 2 bloquants. Tous retenus, intégrés ci-dessus :

| # | Point | Verdict |
|---|---|---|
| 1 | Retirer un parent retirait les deux | Retenu : E garde l'autre parent (famille à part). |
| 2 | Annuler transaction par transaction n'est pas atomique | Retenu : un seul `POST /transactions/?undo=true` par geste. |
| 3–4 | ETag : seulement sur un GET sans paramètre, change pendant le geste | Retenu : relire avant chaque écriture, refus sans ETag fort ; 412 → annuler puis recalculer une fois. |
| 5 | `POST /objects/` ne pose pas les index de naissance / décès | Retenu : posés par Racines. |
| 6 | + parent / + frère ou sœur dans la mauvaise famille | Retenu : jamais une famille sans parents pour + parent ; choix de Julien dès qu'il y a ambiguïté. |
| 7 | + conjoint entre co-parents | Retenu : la famille passe en « Married ». |
| 8 | Case père / mère | Retenu : case libre, père d'abord. |
| 9 | Ordre de suppression d'une personne | Retenu. La « personne par défaut » de Gramps n'est pas rétablie à l'annulation (noté). |
| 10 | Dates : « de… à » = SPAN, FROM / TO | Retenu : 5, 7, 8. |
| 11 | « change » diffère après annulation | Retenu : ignoré dans les tests. |
| 12 | Lieux homonymes | Retenu en partie : comparaison sans accents, le premier pris (choix d'un lieu en tranche 5). |
| 13 | Genre « autre » | Retenu : gardé. |
| 14 | Doublon de `gramps_id` à l'annulation | Noté, risque faible. |
| 15 | carnet garde l'arbre 120 s | Noté : un geste paraît dans carnet et Sillage jusqu'à 2 minutes après. |
| 16 | Verrou d'un seul processus | Retenu : un seul travailleur. |

## 8. Correctif 0.3.1 (13/12/2026, vraie installation)

Sur le Gramps Web de Julien, l'ETag d'un GET est l'empreinte de la clé de cache des requêtes, pas de l'objet : chaque
PUT avec If-Match répondait 412. If-Match reste le premier filet ; sur 412, l'objet est relu et, s'il n'a pas changé,
écrit sans If-Match. Le vrai contrôle devient la transaction rendue par le PUT : son état « old » doit être l'objet lu,
sinon ce PUT est défait aussitôt et le geste recalculé une fois.
