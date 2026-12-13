// Tranche 2 : le dernier geste écrit dans Gramps, pour le bandeau « Annuler » (quelques secondes),
// et un compteur que la fiche ouverte surveille pour se relire après une annulation.
import { api } from '$lib/api.js'

export const dernier = $state({ geste: null, libelle: '', message: '', compteur: 0 })
let minuteur = null

export function montrer(resultat) {
  clearTimeout(minuteur)
  if (!resultat?.geste) return
  dernier.geste = resultat.geste
  dernier.libelle = resultat.libelle
  dernier.message = ''
  minuteur = setTimeout(() => (dernier.geste = null), 12000)
}

export function fermer() {
  clearTimeout(minuteur)
  dernier.geste = null
  dernier.message = ''
}

export async function annuler(ident = dernier.geste) {
  clearTimeout(minuteur)
  try {
    const r = await api.post(`/api/journal/${ident}/annuler`)
    dernier.message = `Annulé : ${r.libelle}`
    dernier.geste = null
    dernier.compteur++
    minuteur = setTimeout(() => (dernier.message = ''), 6000)
    return r
  } catch (err) {
    dernier.message = err.message
    dernier.geste = null
    throw err
  }
}
