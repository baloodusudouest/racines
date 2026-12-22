// 0.9.0 : garde de la fiche en brouillon. Tant que `garde.actif` est vrai (changements non enregistrés), quitter la
// fiche (lien, onglet, retour) demande « Abandonner les changements ? » ; fermer ou recharger l'onglet est retenu par le
// navigateur (beforeunload, Fiche.svelte). Choix du propriétaire du 18/12/2026.
// 0.11.0 : la question se pose dans la page (panneau de App.svelte, boutons du socle), plus par `window.confirm`.
// `garde.demande` : l'adresse que la personne voulait ouvrir, tant qu'elle n'a pas répondu (vide : pas de question).
export const garde = $state({ actif: false, demande: '' })

export const QUESTION_QUITTER = 'Abandonner les changements de la fiche ? Rien ne sera écrit.'

/** Vrai si l'on peut quitter la fiche tout de suite. Sinon, retient l'adresse voulue et laisse App poser la question. */
export function peutQuitter(adresseVoulue = '') {
  if (!garde.actif) return true
  garde.demande = adresseVoulue || '#/'
  return false
}

/** « Abandonner » : on quitte, les changements sont perdus. Rend l'adresse à ouvrir. */
export function abandonner() {
  const vers = garde.demande
  garde.actif = false
  garde.demande = ''
  return vers
}

/** « Rester » : on garde la fiche telle qu'elle est. */
export function rester() {
  garde.demande = ''
}
