<script>
  // Date tapée en français (tranche 2) : « 12/03/1921 », « mars 1921 », « vers 1920 », « avant 1950 »,
  // « entre 1920 et 1925 »… Sous le champ, ce que Racines a compris (lu par /api/dates) avant toute écriture.
  import { api } from '$lib/api.js'
  import Champ from './Champ.svelte'

  let { label, value = $bindable(''), erreur = '' } = $props()
  let compris = $state('')
  let incompris = $state('')
  let minuteur = null

  $effect(() => {
    const texte = value
    clearTimeout(minuteur)
    if (!texte?.trim()) {
      compris = ''
      incompris = ''
      return
    }
    minuteur = setTimeout(async () => {
      try {
        const r = await api.get('/api/dates?texte=' + encodeURIComponent(texte))
        compris = r.ok ? r.compris : ''
        incompris = r.ok ? '' : r.message
      } catch {
        compris = ''
      }
    }, 300)
  })
</script>

<Champ {label} erreur={erreur || incompris} aide={compris ? 'Compris : ' + compris : 'Ex. 12/03/1921, mars 1921, vers 1920, entre 1920 et 1925'}>
  <input
    type="text"
    bind:value
    autocomplete="off"
    class="h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-courant outline-none focus:border-ring"
  />
</Champ>
