<script>
  // Le réglage propre au lien avec carnet (`reglages` de la fiche « carnet », socle 0.17.1), montré SOUS la fiche avec son
  // « Enregistrer » : les groupes de carnet dont les contacts apparaissent dans « À traiter » (« Contacts hors de l'arbre »).
  // Un réglage n'est qu'à un endroit : Réglages ne le montre plus. Valeur lue sur GET /api/reglages, écrite par
  // PUT /api/reglages (le serveur contrôle et la note au Journal, où elle s'annule).
  import { onMount } from 'svelte'
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Interrupteur from '$lib/components/Interrupteur.svelte'

  let { titre = 'Réglage de ce lien' } = $props()
  let groupes = $state(null)        // [{ nom, libelle, nombre }] : ceux de carnet, plus « Sans groupe »
  let valeur = $state([])           // ce que le serveur a
  let brouillon = $state([])
  let message = $state('')
  let envoi = $state(false)
  const modifie = $derived(
    JSON.stringify([...brouillon].sort()) !== JSON.stringify([...valeur].sort()),
  )

  async function lire() {
    try {
      const r = await api.get('/api/carnet/groupes')
      groupes = r.groupes
      valeur = [...(r.coches ?? [])]
      brouillon = [...valeur]
    } catch (err) {
      groupes = []
      message = err.message
    }
  }

  function basculer(nom, coche) {
    brouillon = coche ? [...brouillon.filter((g) => g !== nom), nom] : brouillon.filter((g) => g !== nom)
  }

  async function enregistrer(e) {
    e.preventDefault()
    envoi = true
    message = ''
    try {
      await api.put('/api/reglages', { groupes_carnet: brouillon })
      await lire()
      message = 'Réglage enregistré.'
    } catch (err) {
      message = err.message
    }
    envoi = false
  }

  onMount(lire)
</script>

<form class="mt-4 flex min-w-0 flex-col gap-3 rounded-2xl border bg-card p-5" aria-label={titre} onsubmit={enregistrer} data-extras="reglages-lien">
  <div>
    <h2 class="text-intertitre font-semibold">{titre}</h2>
    <p class="mt-1 text-secondaire text-muted-foreground">
      Les contacts de ces groupes (et tes proches, toujours) sont proposés dans « À traiter » quand aucune fiche ne leur répond.
    </p>
  </div>
  {#if groupes === null}
    <p class="text-secondaire text-muted-foreground" role="status">Lecture des groupes de carnet…</p>
  {:else if groupes.length === 0}
    <p class="text-secondaire text-muted-foreground" role="status">{message || 'carnet ne donne aucun groupe pour l\'instant.'}</p>
  {:else}
    <ul class="flex flex-col divide-y rounded-xl border">
      {#each groupes as g (g.nom)}
        <li class="flex min-h-11 items-center justify-between gap-3 px-3 py-1.5 text-secondaire">
          <span id={'groupe-' + g.nom.replace(/\W+/g, '-')} class="min-w-0 break-words">
            {g.libelle} <span class="text-muted-foreground">· {g.nombre}</span>
          </span>
          <Interrupteur coche={brouillon.includes(g.nom)} libelleId={'groupe-' + g.nom.replace(/\W+/g, '-')}
                        onchange={(c) => basculer(g.nom, c)} />
        </li>
      {/each}
    </ul>
    <div class="flex flex-wrap items-center gap-3">
      <Button type="submit" attente={!modifie} disabled={envoi}>{envoi ? 'Enregistrement…' : 'Enregistrer'}</Button>
      {#if message}<span class="text-secondaire" role="status">{message}</span>{/if}
    </div>
  {/if}
</form>
