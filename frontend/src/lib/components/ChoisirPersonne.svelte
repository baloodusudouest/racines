<script>
  // Choisir une personne de l'arbre par recherche (0.7.0) : sert à « Relier à une fiche… » dans À traiter.
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'

  let { libelle = 'Relier à cette personne', onchoisir, onfermer } = $props()
  let q = $state('')
  let trouvees = $state([])
  let minuteur = null

  $effect(() => {
    const texte = q
    clearTimeout(minuteur)
    if (texte.trim().length < 2) {
      trouvees = []
      return
    }
    minuteur = setTimeout(async () => {
      try { trouvees = (await api.get('/api/personnes?q=' + encodeURIComponent(texte))).personnes.slice(0, 8) } catch { trouvees = [] }
    }, 200)
  })
</script>

<div class="flex min-w-0 flex-col gap-2 rounded-lg bg-secondary/60 p-3">
  <label class="flex flex-col gap-1.5 text-secondaire">
    Chercher la fiche
    <input type="search" bind:value={q} placeholder="Prénom, nom, année…" autocomplete="off"
           class="h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-courant outline-none focus:border-ring" />
  </label>
  {#if trouvees.length}
    <ul class="flex flex-col divide-y rounded-lg border bg-card" aria-label="Fiches trouvées">
      {#each trouvees as p (p.poignee)}
        <li>
          <Button variant="ghost" class="h-auto min-h-11 w-full min-w-0 justify-between gap-2 rounded-none border-transparent px-3 py-2 text-left"
                  aria-label={libelle + ' : ' + p.nom} onclick={() => onchoisir?.(p)}>
            <span class="min-w-0 truncate">{p.nom}</span><span class="shrink-0 text-muted-foreground">{p.naissance}</span>
          </Button>
        </li>
      {/each}
    </ul>
  {/if}
  <div><Button variant="ghost" onclick={onfermer}>Fermer</Button></div>
</div>
