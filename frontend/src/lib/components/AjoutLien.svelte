<script>
  // Ajouter un lien depuis la fiche (tranche 2) : choisir une personne de l'arbre (recherche) ou en créer une.
  // Si Racines demande « dans quelle famille ? », les choix s'affichent ici ; rien n'est écrit avant la réponse.
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import FormPersonne from './FormPersonne.svelte'

  let { poignee, type, titre, lieux = [], onfait, onfermer } = $props()

  let mode = $state('existante')
  let q = $state('')
  let resultats = $state([])
  let cible = $state(null)
  let nouvelle = $state({ prenoms: '', nom: '', genre: 2, naissance: { date: '', lieu: '' }, deces: { decede: false, date: '', lieu: '' } })
  let choix = $state(null)
  let erreur = $state('')
  let erreurs = $state({})
  let attente = $state(false)
  let minuteur = null

  $effect(() => {
    const texte = q
    clearTimeout(minuteur)
    if (texte.trim().length < 2) {
      resultats = []
      return
    }
    minuteur = setTimeout(async () => {
      try {
        const r = await api.get('/api/personnes?q=' + encodeURIComponent(texte))
        resultats = r.personnes.filter((p) => p.poignee !== poignee).slice(0, 8)
      } catch (err) {
        erreur = err.message
      }
    }, 200)
  })

  async function envoyer(famille = null) {
    erreur = ''
    erreurs = {}
    const corps = { type, famille }
    if (mode === 'existante') {
      if (!cible) {
        erreur = 'Choisis une personne dans la liste.'
        return
      }
      corps.cible = cible.poignee
    } else {
      corps.nouvelle = { ...nouvelle, genre: Number(nouvelle.genre) }
    }
    attente = true
    try {
      const r = await api.post(`/api/personnes/${poignee}/liens`, corps)
      if (r.choix) choix = r.choix
      else onfait?.(r)
    } catch (err) {
      if (err.champ) erreurs = { [err.champ]: err.message }
      else erreur = err.message
    } finally {
      attente = false
    }
  }
</script>

<div class="flex min-w-0 flex-col gap-3 rounded-xl border bg-background/40 p-3 md:p-4">
  <div class="flex items-center justify-between gap-2">
    <h3 class="font-medium">{titre}</h3>
    <Button variant="ghost" size="sm" onclick={onfermer}>Fermer</Button>
  </div>

  {#if choix}
    <p class="text-secondaire">{choix.question}</p>
    <div class="flex flex-col gap-2">
      {#each choix.options as o}
        <Button variant="outline" class="h-auto min-h-11 justify-start whitespace-normal py-2 text-left" disabled={attente} onclick={() => envoyer(o.valeur)}>
          {o.libelle}
        </Button>
      {/each}
    </div>
  {:else}
    <div class="flex gap-2" role="group" aria-label="Personne à relier">
      <Button variant={mode === 'existante' ? 'default' : 'outline'} class="min-w-0 flex-1" aria-pressed={mode === 'existante'} onclick={() => (mode = 'existante')}>Déjà dans l'arbre</Button>
      <Button variant={mode === 'nouvelle' ? 'default' : 'outline'} class="min-w-0 flex-1" aria-pressed={mode === 'nouvelle'} onclick={() => (mode = 'nouvelle')}>Nouvelle personne</Button>
    </div>
    {#if mode === 'existante'}
      <label class="flex flex-col gap-1.5 text-secondaire">
        Rechercher
        <input type="search" bind:value={q} placeholder="Prénom, nom, année…" autocomplete="off"
               class="h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-courant outline-none focus:border-ring" />
      </label>
      {#if resultats.length}
        <ul class="flex flex-col divide-y rounded-lg border" aria-label="Résultats">
          {#each resultats as p}
            <li>
              <Button variant="ghost" class="h-auto min-h-11 w-full min-w-0 justify-between gap-2 rounded-none border-transparent px-3 py-2 text-left aria-pressed:bg-secondary"
                      data-selection="propre" aria-pressed={cible?.poignee === p.poignee} onclick={() => (cible = p)}>
                <span class="min-w-0 truncate">{p.nom}</span>
                <span class="shrink-0 text-muted-foreground">{p.naissance}</span>
              </Button>
            </li>
          {/each}
        </ul>
      {/if}
    {:else}
      <FormPersonne bind:valeurs={nouvelle} {erreurs} complet={false} {lieux} />
    {/if}
    <div class="flex flex-wrap items-center gap-2">
      <Button onclick={() => envoyer()} disabled={attente}>{attente ? 'Écriture…' : 'Relier'}</Button>
      {#if mode === 'existante' && cible}<span class="text-secondaire text-muted-foreground">{cible.nom}</span>{/if}
    </div>
  {/if}
  {#if erreur}<p class="text-secondaire text-destructive" role="alert">{erreur}</p>{/if}
</div>
