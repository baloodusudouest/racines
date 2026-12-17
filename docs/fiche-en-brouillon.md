# Racines 0.9.0 — la fiche en brouillon, enregistrée d'un coup (18/12/2026)

Mode Évolution de VisionQuest. Demande de Julien : « sur la fiche d'une personne, créer de nouvelles personnes
(conjoint, parents, enfants, frères et sœurs) et, quand j'ai fini d'éditer la fiche, tout enregistrer d'un coup ».

## 1. Choix de Julien (choix cliquables, 18/12/2026)

| Question | Choix |
|---|---|
| Ce que regroupe « Enregistrer » | **Tout** : identité, mariages, personnes ajoutées (nouvelles ou déjà dans l'arbre), liens retirés |
| Annuler | **Un seul Annuler** : tout l'enregistrement est un geste au journal ; un échec ne garde rien |
| Conjoint et enfants (ou deux parents) ajoutés ensemble | **Racines propose, Julien confirme** : « Avec qui ? » sur chaque ligne, la personne du brouillon proposée d'office |
| Champs d'une personne ajoutée | **Prénoms, nom, genre, naissance** |
| Naissance | **Date seule** (le lieu se met ensuite sur sa propre fiche) |
| Passage en édition | **Bouton « Modifier la fiche »** ; barre fixe en bas : nombre de changements, Abandonner, Enregistrer |
| Nom pré-rempli | **Enfants et frères ou sœurs** : nom de la fiche, modifiable ; vide pour parents et conjoints |
| Quitter la fiche avec un brouillon | **Demander confirmation** (« Abandonner les changements ? »), rien n'est écrit |

## 2. Écran

- Lecture : la fiche ne montre plus de bouton d'écriture sur les liens. « + parent », « + conjoint », « + enfant »,
  « + frère ou sœur » ouvrent la fiche en modification avec une ligne déjà prête.
- En modification : identité modifiable ; chaque lien a « Retirer » (barré, « Garder » pour revenir) et, pour un
  conjoint, « Mariage » (gardé dans le brouillon) ; chaque « + » ajoute une ligne (« Nouvelle personne » ou « Déjà dans
  l'arbre ») ; « Avec qui ? » pour un parent, un enfant, un frère ou une sœur.
- Restent immédiats (hors brouillon, cachés pendant la modification) : suggestions « Oui, relier », « Demi-frère
  par … », suppression de la personne.
- Refus du serveur : le message est dans la barre, l'erreur sous le champ en cause (`<ligne>.<champ>`), le brouillon
  est gardé.

## 3. Règles (serveur : `Atelier.enregistrer_fiche`, route `POST /api/personnes/{h}/fiche`)

1. Tout est vérifié **avant** la première écriture : noms, dates, « avec qui ? », personne de l'arbre déjà liée,
   même personne deux fois, personne à la fois ajoutée et retirée, au plus 30 ajouts.
2. Ordre d'écriture : identité → mariages → conjoints → parents → enfants → frères et sœurs → retraits ; l'arbre est
   relu entre deux étapes.
3. « Avec » une ligne du brouillon (`brouillon:<id>`) : un enfant avec un **conjoint** du brouillon ; un parent avec un
   autre **parent** du brouillon (paire simple : l'autre est « à part » ou désigne celui-ci ; jamais trois) ; un frère
   ou une sœur **par** un parent du brouillon (la famille où ce parent a été écrit).
4. Un seul `jouer` : une écriture qui échoue défait tout le geste ; un 412 relance tout une fois ; un seul geste au
   journal, libellé « Fiche de <nom> : … ».
5. La fiche rend `choix_ajout` : pour parent, enfant, frère, les familles possibles et celle prise d'office (mêmes
   règles que les gestes un par un : une seule famille → elle ; aucune → nouvelle ; plusieurs → à choisir).

## 4. Épreuve d'Ultron (revue du plan) et verdicts de Vision

| # | Point | Verdict |
|---|---|---|
| 1 | Échec au milieu d'un lot de 10 écritures | Retenu : un seul geste, défait en entier (`jouer`) ; test |
| 2 | Choix « avec qui ? » devenu faux (fiche changée ailleurs) | Retenu : refus avant écriture, brouillon gardé |
| 3 | Trois parents ensemble, ou un parent « avec » un parent déjà entré dans une famille de l'arbre | Retenu : refusé avant écriture |
| 4 | Même personne ajoutée deux fois, ou ajoutée et retirée | Retenu : refusé avant écriture |
| 5 | Un « déjà enfant de » visible seulement à l'écriture (enfant existant avec le conjoint du brouillon) | Retenu : refus sur la ligne, tout défait ; test |
| 6 | Lot énorme (temps, verrou) | Retenu : 30 ajouts au plus |
| 7 | Annuler du bandeau pendant un brouillon ouvert | Retenu : la fiche se relit, le brouillon reste |
| 8 | Fermer l'onglet avec un brouillon | Retenu : `beforeunload` |
| 9 | Écrire aussi l'ancien parcours « Relier » immédiat | Rejeté pour la fiche (remplacé) ; gardé dans À traiter (`AjoutLien`) |

## 5. Jamais essayé sur la vraie installation

Tout : lot écrit dans le vrai Gramps Web (plusieurs `POST /api/objects/` et `PUT` d'un même geste, puis Annuler en un
envoi), confirmation « Abandonner ? » sur iPhone (Safari), durée d'un lot de 5 à 10 personnes sur le NAS.
