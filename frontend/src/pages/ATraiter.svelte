<script>
  // À traiter (0.4.0) : ce qui reste à régler dans l'arbre, relu en direct dans Gramps — une ligne disparaît dès
  // qu'elle est réglée. Noms à séparer (prénom et nom collés, venus de Treemich) et liens suggérés
  // (« … est-il aussi l'enfant de … ? »). Chaque geste s'annule depuis le bandeau ; « Laisser ainsi » / « Non »
  // écartent la ligne pour de bon. La suite (doublons, dates, visages Immich, fiches carnet) viendra en tranche 4.
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Attente from '$lib/components/Attente.svelte'
  import Tuile from '$lib/components/Tuile.svelte'
  import Vide from '$lib/components/Vide.svelte'
  import { dernier, montrer } from '$lib/gestes.svelte.js'

  let { ondeconnecte, lectureSeule = false } = $props()

  let donnees = $state(null)
  let erreur = $state('')
  let message = $state('')
  let enCours = $state('')          // clé de la ligne en cours d'écriture
  let saisies = $state({})          // clé → { prenoms, nom_famille }

  async function lire() {
    erreur = ''
    try {
      donnees = await api.get('/api/a-traiter')
      const s = {}
      for (const n of donnees.noms) s[n.cle] = saisies[n.cle] ?? { prenoms: n.prenoms, nom_famille: n.nom_famille }
      saisies = s
    } catch (err) {
      if (err.statut === 401) ondeconnecte?.()
      else erreur = err.message
    }
  }

  $effect(() => {
    dernier.compteur      // une annulation depuis le bandeau : relire
    lire()
  })

  async function agir(cle, appel) {
    enCours = cle
    message = ''
    try {
      const r = await appel()
      if (r?.geste) montrer(r)
      await lire()
    } catch (err) {
      message = err.message
    } finally {
      enCours = ''
    }
  }

  const separer = (n) => agir(n.cle, () => api.put('/api/personnes/' + n.poignee,
    { prenoms: saisies[n.cle].prenoms, nom: saisies[n.cle].nom_famille }))
  const ecarter = (cle) => agir(cle, () => api.post('/api/suggestions/ecarter', { cle }))
  const relier = (s) => agir(s.cle, () => api.post('/api/suggestions/accepter', { enfant: s.enfant, depuis: s.depuis, vers: s.vers }))

  const classe = 'h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-base outline-none focus:border-ring'
</script>

<header class="mb-5">
  <p class="etiquette">Racines</p>
  <h1 class="titre">À traiter</h1>
</header>

{#if erreur}
  <Vide titre="L'arbre n'a pas pu être lu dans Gramps Web." texte={erreur} action={{ libelle: 'Réessayer', onclick: lire }} />
{:else if !donnees}
  <Attente forme="liste" nombre={5} libelle="Lecture de l'arbre…" />
{:else if donnees.total === 0}
  <Vide titre="Rien à traiter : l'arbre est propre." texte="Les doublons, désaccords de dates, visages Immich et fiches carnet viendront ici plus tard." ton="calme" />
{:else}
  <div class="mb-6 grid grid-cols-2 gap-3">
    <!-- pas de lien « #noms » : le hachage sert à la navigation de l'appli -->
    <button class="block text-left" onclick={() => document.getElementById('noms')?.scrollIntoView({ behavior: 'smooth' })}>
      <Tuile etiquette="Noms à séparer" accent={donnees.noms.length > 0}><p class="chiffre text-4xl">{donnees.noms.length}</p></Tuile>
    </button>
    <button class="block text-left" onclick={() => document.getElementById('liens')?.scrollIntoView({ behavior: 'smooth' })}>
      <Tuile etiquette="Liens suggérés"><p class="chiffre text-4xl">{donnees.liens.length}</p></Tuile>
    </button>
  </div>

  {#if message}<p class="mb-4 rounded-xl border border-destructive/50 px-4 py-2 text-sm" role="alert">{message}</p>{/if}

  {#if donnees.noms.length}
    <section id="noms" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-noms">
      <div>
        <h2 id="titre-noms" class="text-lg font-semibold">Noms à séparer</h2>
        <p class="text-sm text-muted-foreground">Prénom et nom de famille collés (pas en MAJUSCULES dans Treemich). Coupe proposée : le dernier mot devient le nom ; corrige si besoin.</p>
      </div>
      <ul class="flex flex-col gap-2">
        {#each donnees.noms as n (n.cle)}
          <li class="flex min-w-0 flex-col gap-3 rounded-2xl border bg-card p-4">
            <a href={'#/personne/' + n.poignee} class="min-w-0 break-words font-medium hover:underline">{n.nom}</a>
            <div class="grid min-w-0 gap-3 sm:grid-cols-2">
              <label class="flex min-w-0 flex-col gap-1.5 text-sm">Prénoms
                <input type="text" bind:value={saisies[n.cle].prenoms} class={classe} autocomplete="off" />
              </label>
              <label class="flex min-w-0 flex-col gap-1.5 text-sm">Nom
                <input type="text" bind:value={saisies[n.cle].nom_famille} class={classe} autocomplete="off" />
              </label>
            </div>
            <div class="flex flex-wrap gap-2">
              <Button variant="outline" class="h-10" disabled={enCours === n.cle || lectureSeule} onclick={() => separer(n)}>Enregistrer</Button>
              <Button variant="ghost" class="h-10" disabled={enCours === n.cle} onclick={() => ecarter(n.cle)}>Laisser ainsi</Button>
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if donnees.liens.length}
    <section id="liens" class="flex min-w-0 flex-col gap-3" aria-labelledby="titre-liens">
      <div>
        <h2 id="titre-liens" class="text-lg font-semibold">Liens suggérés</h2>
        <p class="text-sm text-muted-foreground">« Oui, relier » fait entrer la personne dans la famille proposée (annulable). Demi-frère ou demi-sœur : « Non », puis « + parent » sur sa fiche pour le seul parent commun.</p>
      </div>
      <ul class="flex flex-col gap-2">
        {#each donnees.liens as s (s.cle)}
          <li class="flex min-w-0 flex-col gap-2 rounded-2xl border bg-card p-4">
            <p class="break-words">{s.texte}</p>
            <p class="break-words text-sm text-muted-foreground">{s.detail}</p>
            <div class="flex flex-wrap items-center gap-2">
              <Button variant="outline" class="h-10" disabled={enCours === s.cle || lectureSeule} onclick={() => relier(s)}>Oui, relier</Button>
              <Button variant="ghost" class="h-10" disabled={enCours === s.cle} onclick={() => ecarter(s.cle)}>Non</Button>
              <a href={'#/personne/' + s.enfant} class="text-sm text-muted-foreground hover:text-foreground">Voir la fiche</a>
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
{/if}
