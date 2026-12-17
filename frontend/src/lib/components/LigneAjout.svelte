<script>
  // 0.9.0 : une personne ajoutée dans la fiche en brouillon. Rien n'est écrit ici : la fiche envoie tout d'un coup.
  // Nouvelle personne (prénoms, nom, genre, date de naissance — choix de Julien du 18/12/2026) ou personne déjà dans
  // l'arbre (recherche). « Avec qui ? » pour un parent, un enfant, un frère ou une sœur : les familles de l'arbre et
  // les personnes du brouillon ; la fiche propose un choix, Julien confirme.
  // `ligne` : { id, type, mode: 'nouvelle' | 'existante', nouvelle: {prenoms, nom, genre, naissance: {date}},
  //             cible: {poignee, nom} | null, avec }
  // `erreurs` : { prenoms, naissance, cible, avec } (champ « <id>.<champ> » rendu par le serveur).
  import X from '@lucide/svelte/icons/x'
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Champ from './Champ.svelte'
  import ChampDate from './ChampDate.svelte'

  let { ligne = $bindable(), poignee, titre, options = [], question = '', erreurs = {}, exclus = [], onretirer } = $props()

  const classe = 'h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-base outline-none focus:border-ring'
  let q = $state('')
  let resultats = $state([])
  let erreurRecherche = $state('')
  let minuteur = null

  $effect(() => {
    const texte = q
    clearTimeout(minuteur)
    if (ligne.mode !== 'existante' || texte.trim().length < 2) {
      resultats = []
      return
    }
    minuteur = setTimeout(async () => {
      try {
        const r = await api.get('/api/personnes?q=' + encodeURIComponent(texte))
        resultats = r.personnes.filter((p) => p.poignee !== poignee && !exclus.includes(p.poignee)).slice(0, 6)
        erreurRecherche = ''
      } catch (err) {
        erreurRecherche = err.message
      }
    }, 200)
  })
</script>

<div class="flex min-w-0 flex-col gap-3 rounded-xl border border-primary/40 bg-background/40 p-3" role="group" aria-label={titre}>
  <div class="flex items-center justify-between gap-2">
    <h4 class="text-sm font-medium">{titre}</h4>
    <Button variant="ghost" size="sm" class="h-9" onclick={onretirer} aria-label={'Enlever : ' + titre}>
      <X aria-hidden="true" /> Enlever
    </Button>
  </div>

  <div class="flex gap-1 rounded-lg bg-secondary p-1 text-sm" role="tablist" aria-label="Personne">
    <button type="button" role="tab" aria-selected={ligne.mode === 'nouvelle'} class="h-9 flex-1 rounded-md aria-selected:bg-background"
            onclick={() => (ligne.mode = 'nouvelle')}>Nouvelle personne</button>
    <button type="button" role="tab" aria-selected={ligne.mode === 'existante'} class="h-9 flex-1 rounded-md aria-selected:bg-background"
            onclick={() => (ligne.mode = 'existante')}>Déjà dans l'arbre</button>
  </div>

  {#if ligne.mode === 'nouvelle'}
    <div class="grid min-w-0 gap-3 sm:grid-cols-2">
      <Champ label="Prénoms" erreur={erreurs.prenoms}>
        <input type="text" bind:value={ligne.nouvelle.prenoms} autocomplete="off" class={classe} />
      </Champ>
      <Champ label="Nom">
        <input type="text" bind:value={ligne.nouvelle.nom} autocomplete="off" class={classe} />
      </Champ>
      <Champ label="Genre">
        <select bind:value={ligne.nouvelle.genre} class={classe + ' bg-card'}>
          <option value={0}>Femme</option>
          <option value={1}>Homme</option>
          <option value={2}>Inconnu</option>
        </select>
      </Champ>
      <ChampDate label="Naissance" bind:value={ligne.nouvelle.naissance.date} erreur={erreurs.naissance} />
    </div>
  {:else}
    <div class="flex min-w-0 flex-col gap-2">
      {#if ligne.cible}
        <div class="flex min-w-0 items-center justify-between gap-2 rounded-lg bg-secondary px-3 py-2 text-sm">
          <span class="min-w-0 truncate">{ligne.cible.nom}</span>
          <Button variant="ghost" size="sm" class="h-9" onclick={() => (ligne.cible = null)}>Changer</Button>
        </div>
      {:else}
        <Champ label="Rechercher" erreur={erreurs.cible || erreurRecherche}>
          <input type="search" bind:value={q} placeholder="Prénom, nom, année…" autocomplete="off" class={classe} />
        </Champ>
        {#if resultats.length}
          <ul class="flex flex-col divide-y rounded-lg border" aria-label="Résultats">
            {#each resultats as p (p.poignee)}
              <li>
                <button type="button" class="flex min-h-11 w-full min-w-0 items-center justify-between gap-2 px-3 py-2 text-left text-sm hover:bg-secondary"
                        onclick={() => { ligne.cible = { poignee: p.poignee, nom: p.nom }; q = '' }}>
                  <span class="min-w-0 truncate">{p.nom}</span>
                  <span class="shrink-0 text-muted-foreground">{p.naissance}</span>
                </button>
              </li>
            {/each}
          </ul>
        {/if}
      {/if}
      {#if ligne.cible && erreurs.cible}<p class="text-xs text-destructive" role="alert">{erreurs.cible}</p>{/if}
    </div>
  {/if}

  {#if question}
    <Champ label={question} erreur={erreurs.avec}>
      <select bind:value={ligne.avec} class={classe + ' bg-card'}>
        <option value="" disabled>Choisir…</option>
        {#each options as o (o.valeur)}<option value={o.valeur}>{o.libelle}</option>{/each}
      </select>
    </Champ>
  {/if}
</div>
