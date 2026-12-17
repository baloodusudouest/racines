// 0.9.0 : garde de la fiche en brouillon. Tant que `garde.actif` est vrai (changements non enregistrés), quitter la
// fiche (lien, onglet, retour) demande « Abandonner les changements ? » (App.svelte, naviguer) ; fermer ou recharger
// l'onglet est retenu par le navigateur (beforeunload, Fiche.svelte). Choix de Julien du 18/12/2026.
export const garde = $state({ actif: false })

export const QUESTION_QUITTER = 'Abandonner les changements de la fiche ? Rien ne sera écrit.'

export function peutQuitter() {
  if (!garde.actif) return true
  if (!window.confirm(QUESTION_QUITTER)) return false
  garde.actif = false
  return true
}
