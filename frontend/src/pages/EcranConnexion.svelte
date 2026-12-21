<script>
  // « Connexion » (0.11.0) : l'écran commun des services (Services, signé : une fiche par service, ici quatre : tuiles) et,
  // SOUS la fiche du service ouvert, le réglage propre à ce lien (`reglages` de la fiche, avec son « Enregistrer ») :
  // les groupes de carnet. Services ne sait pas le dessiner : il vit juste en dessous et suit la tuile ouverte
  // (aria-expanded). La fiche de Treemich n'existe plus (0.11.0 : Treemich sort de la stack).
  import { onMount } from 'svelte'
  import Services from '$lib/services/Services.svelte'
  import ReglagesCarnet from '$lib/connexion/ReglagesCarnet.svelte'

  let { lectureSeule = false, ondeconnecte = null } = $props()
  let racine = $state(null)
  let ouvert = $state('')            // id du service dont la fiche est ouverte ; « * » : pas de tuiles, tout est montré
  let services = $state([])

  const choisis = $derived(ouvert === '*' ? services : services.filter((s) => s.id === ouvert))
  const reglagesCarnet = $derived(choisis.find((s) => s.id === 'carnet' && s.reglages?.some((r) => r.cle === 'groupes_carnet')))

  function suivre() {
    if (!racine) return
    const tuiles = racine.querySelectorAll('[id^="tuile-"]')
    if (!tuiles.length) { ouvert = services.length && services.length <= 3 ? '*' : ''; return }
    const t = racine.querySelector('[id^="tuile-"][aria-expanded="true"]')
    ouvert = t ? t.id.slice('tuile-'.length) : ''
  }

  async function lireServices() {
    try {
      const r = await fetch('/api/maison/services', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      if (r.status === 401) { ondeconnecte?.(); return }
      services = (await r.json()).services ?? []
      suivre()
    } catch { services = [] }
  }

  onMount(() => {
    lireServices()
    const observateur = new MutationObserver(suivre)
    observateur.observe(racine, { subtree: true, childList: true, attributes: true, attributeFilter: ['aria-expanded'] })
    suivre()
    return () => observateur.disconnect()
  })
</script>

<div bind:this={racine}>
  <Services {lectureSeule} {ondeconnecte} />
  <div id="extras-connexion" class="min-w-0" aria-label="Ce qui est propre à ce lien">
    {#if reglagesCarnet}<ReglagesCarnet titre="Réglage : carnet" />{/if}
  </div>
</div>
