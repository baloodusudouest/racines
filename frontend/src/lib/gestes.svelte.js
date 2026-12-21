// Le dernier geste écrit dans Gramps, pour le bandeau « Annuler » (quelques secondes), et un compteur que l'écran ouvert
// surveille pour se relire après une annulation. 0.11.0 : l'annulation passe par le Journal commun (POST /api/journal/<ligne>/annuler) ;
// un geste n'a de bouton « Annuler » que si le serveur lui a donné une ligne du Journal (`ligne`).
import { api } from '$lib/api.js'

export const dernier = $state({ geste: null, ligne: null, le: '', phrase: '', libelle: '', message: '', compteur: 0 })
let minuteur = null

export function montrer(resultat) {
  clearTimeout(minuteur)
  if (!resultat?.geste) return
  dernier.geste = resultat.geste
  dernier.ligne = resultat.ligne ?? null
  dernier.le = resultat.le ?? ''           // 0.11.0 : renvoyés à l'annulation, le Journal refuse une ligne qui a changé
  dernier.phrase = resultat.phrase ?? ''
  dernier.libelle = resultat.libelle
  dernier.message = ''
  minuteur = setTimeout(() => (dernier.geste = null), 12000)
}

export function fermer() {
  clearTimeout(minuteur)
  dernier.geste = null
  dernier.ligne = null
  dernier.message = ''
}

export async function annuler(ligne = dernier.ligne) {
  clearTimeout(minuteur)
  const libelle = dernier.libelle
  const { le, phrase } = dernier
  try {
    await api.post(`/api/journal/${ligne}/annuler`, { le, phrase })
    dernier.message = `Annulé : ${libelle}`
    dernier.geste = null
    dernier.ligne = null
    dernier.compteur++
    minuteur = setTimeout(() => (dernier.message = ''), 6000)
  } catch (err) {
    dernier.message = err.message
    dernier.geste = null
    dernier.ligne = null
    throw err
  }
}
