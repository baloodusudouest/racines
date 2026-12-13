<script>
  // Personnes (tranche 2) : écran de travail en attendant l'arbre 2D (tranche 3). Les cinq dernières modifiées,
  // puis tout l'arbre trié par nom ; recherche sans accents ; « Ajouter une personne » (formulaire libre).
  import { onMount } from 'svelte'
  import Plus from '@lucide/svelte/icons/plus'
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Attente from '$lib/components/Attente.svelte'
  import Vide from '$lib/components/Vide.svelte'
  import FormPersonne from '$lib/components/FormPersonne.svelte'
  import { montrer } from '$lib/gestes.svelte.js'

  let { ondeconnecte, lectureSeule = false } = $props()

  let donnees = $state(null)
  let erreur = $state('')
  let q = $state('')
  let ajout = $state(false)
  let nouvelle = $state(vierge())
  let erreurs = $state({})
  let erreurAjout = $state('')
  let attente = $state(false)
  let lieux = $state([])
  let minuteur = null

  function vierge() {
    return { prenoms: '', nom: '', surnom: '', genre: 2, naissance: { date: '', lieu: '' }, deces: { decede: false, date: '', lieu: '' } }
  }

  async function lire() {
    erreur = ''
    try {
      donnees = await api.get('/api/personnes' + (q.trim() ? '?q=' + encodeURIComponent(q) : ''))
    } catch (err) {
      if (err.statut === 401) ondeconnecte?.()
      else erreur = err.message
    }
  }

  $effect(() => {
    q
    clearTimeout(minuteur)
    minuteur = setTimeout(lire, 200)
  })

  async function ouvrirAjout() {
    ajout = true
    try { lieux = (await api.get('/api/lieux')).lieux } catch { lieux = [] }
  }

  async function creer(e) {
    e.preventDefault()
    erreurs = {}
    erreurAjout = ''
    attente = true
    try {
      const r = await api.post('/api/personnes', { ...nouvelle, genre: Number(nouvelle.genre) })
      montrer(r)
      nouvelle = vierge()
      ajout = false
      location.hash = '#/personne/' + r.poignee
    } catch (err) {
      if (err.champ) erreurs = { [err.champ]: err.message }
      else erreurAjout = err.message
    } finally {
      attente = false
    }
  }

  onMount(lire)
  const annees = (p) => [p.naissance, p.deces].filter(Boolean).join(' – ') || (p.decede ? 'décédé(e)' : '')
</script>

<header class="mb-5 flex flex-wrap items-end justify-between gap-3">
  <div>
    <p class="etiquette">Racines</p>
    <h1 class="titre">Personnes</h1>
  </div>
  {#if !ajout}
    <Button size="lg" class="h-11 px-4" onclick={ouvrirAjout} disabled={lectureSeule}>
      <Plus aria-hidden="true" /> Ajouter une personne
    </Button>
  {/if}
</header>

{#if ajout}
  <form class="mb-6 flex min-w-0 flex-col gap-4 rounded-2xl border bg-card p-4 md:p-5" onsubmit={creer} aria-label="Nouvelle personne">
    <h2 class="text-lg font-semibold">Nouvelle personne</h2>
    <FormPersonne bind:valeurs={nouvelle} {erreurs} {lieux} />
    <div class="flex flex-wrap items-center gap-2">
      <Button type="submit" disabled={attente}>{attente ? 'Écriture…' : 'Ajouter à l\'arbre'}</Button>
      <Button variant="outline" type="button" onclick={() => (ajout = false)}>Fermer</Button>
      {#if erreurAjout}<p class="text-sm text-destructive" role="alert">{erreurAjout}</p>{/if}
    </div>
  </form>
{/if}

<label class="mb-5 flex flex-col gap-1.5 text-sm">
  <span class="sr-only">Rechercher</span>
  <input type="search" bind:value={q} placeholder="Rechercher : prénom, nom, surnom, année…" autocomplete="off"
         class="h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-base outline-none focus:border-ring" />
</label>

{#if erreur}
  <Vide titre="L'arbre n'a pas pu être lu dans Gramps Web." texte={erreur} action={{ libelle: 'Réessayer', onclick: lire }} />
{:else if !donnees}
  <Attente forme="liste" nombre={8} libelle="Lecture de l'arbre…" />
{:else}
  {#if donnees.recentes.length}
    <section class="mb-6" aria-labelledby="titre-recentes">
      <h2 id="titre-recentes" class="etiquette mb-2">Modifiées récemment</h2>
      <ul class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {#each donnees.recentes as p}
          <li>
            <a href={'#/personne/' + p.poignee} class="flex min-h-14 min-w-0 flex-col justify-center rounded-xl border bg-card px-4 py-2 hover:border-ring">
              <span class="truncate font-medium">{p.nom}</span>
              <span class="truncate text-sm text-muted-foreground">{annees(p)}</span>
            </a>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
  <section aria-labelledby="titre-toutes">
    <h2 id="titre-toutes" class="etiquette mb-2">
      {q.trim() ? `${donnees.personnes.length} trouvée${donnees.personnes.length > 1 ? 's' : ''}` : `Tout l'arbre · ${donnees.total}`}
    </h2>
    {#if donnees.personnes.length === 0}
      <Vide titre="Personne ne correspond." texte="Essaie avec moins de lettres, ou ajoute la personne." ton="calme" />
    {:else}
      <ul class="flex flex-col divide-y rounded-2xl border bg-card">
        {#each donnees.personnes as p (p.poignee)}
          <li>
            <a href={'#/personne/' + p.poignee} class="flex min-h-12 min-w-0 items-center justify-between gap-3 px-4 py-2 hover:bg-secondary/60">
              <span class="min-w-0 truncate">{p.nom}</span>
              <span class="shrink-0 text-sm tabular-nums text-muted-foreground">{annees(p)}</span>
            </a>
          </li>
        {/each}
      </ul>
    {/if}
  </section>
{/if}
