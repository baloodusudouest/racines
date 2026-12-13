<script>
  // « Réglages » : ce qui n'est pas un service. Toujours en bas : la version et la déconnexion.
  // 0.6.0 (motif commun, docs/format.md § 8) :
  //  - tuile « Réglages » : les réglages d'usage de l'appli (GET/PUT /api/reglages). Ils ne sont plus dans la stack :
  //    la variable n'a servi qu'une fois, au premier démarrage, pour reprendre la valeur ;
  //  - tuile « Restaurer les réglages » : l'Anneau garde chaque nuit une copie des réglages de chaque appli
  //    (sans secret). On choisit une date, on voit ce qui changerait (avant → sauvegardé), on confirme.
  // 0.10.0 : la tuile « Dossier de données » vient d'ici (ce n'est pas un service extérieur : plus dans Connexion).
  import { onMount } from 'svelte'
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import { annuler } from '$lib/gestes.svelte.js'

  let { session, deconnecter } = $props()

  // Nom affiché de chaque réglage (une appli remplace cette table par la sienne)
  const NOMS = { message_accueil: "Message d'accueil" }
  const nom = (cle) => NOMS[cle] ?? cle

  // ------------------------------------------------------------ réglages
  let reglages = $state(null)
  let brouillon = $state({ message_accueil: '' })
  let messageReglages = $state('')
  let enregistrement = $state(false)
  const modifie = $derived(reglages && JSON.stringify(brouillon) !== JSON.stringify(reglages))

  async function lireReglages() {
    try {
      reglages = (await api.get('/api/reglages')).reglages
      brouillon = { ...reglages }
    } catch (err) {
      messageReglages = err.message
    }
  }

  async function enregistrer(e) {
    e.preventDefault()
    enregistrement = true
    try {
      reglages = (await api.put('/api/reglages', brouillon)).reglages
      brouillon = { ...reglages }
      messageReglages = 'Réglages enregistrés.'
    } catch (err) {
      messageReglages = err.message
    }
    enregistrement = false
  }

  // ------------------------------------------------------------ restaurer
  let dates = $state(null)          // null : pas encore lu
  let choisie = $state('')
  let apercu = $state(null)         // { le, version, differences }
  let confirmer = $state(false)
  let messageRestaurer = $state('')
  let attente = $state(false)

  async function lireDates() {
    messageRestaurer = ''
    try {
      dates = (await api.get('/api/restaurer')).dates
      if (dates.length && !choisie) choisir(dates[0])
    } catch (err) {
      dates = []
      messageRestaurer = err.message
    }
  }

  async function choisir(le) {
    choisie = le
    apercu = null
    confirmer = false
    messageRestaurer = ''
    if (!le) return
    try {
      apercu = await api.get('/api/restaurer?le=' + encodeURIComponent(le))
    } catch (err) {
      messageRestaurer = err.message
    }
  }

  async function restaurer() {
    attente = true
    try {
      const r = await api.post('/api/restaurer', { le: choisie })
      reglages = r.reglages
      brouillon = { ...reglages }
      messageRestaurer = `${r.appliques.length} réglage${r.appliques.length > 1 ? 's' : ''} restauré${r.appliques.length > 1 ? 's' : ''}`
        + (r.ignores.length ? ` ; ignoré${r.ignores.length > 1 ? 's' : ''} (valeur d'une autre version) : ${r.ignores.map(nom).join(', ')}.` : '.')
      apercu = { ...apercu, differences: [] }
    } catch (err) {
      messageRestaurer = err.message
    }
    confirmer = false
    attente = false
  }

  function valeur(v) {
    if (v === true) return 'oui'
    if (v === false) return 'non'
    if (v === '' || v === null || v === undefined) return '(vide)'
    if (Array.isArray(v)) return v.length ? v.join(', ') : '(vide)'
    return String(v)
  }

  // ------------------------------------------------------------ dossier de données (0.10.0)
  let inscriptible = $state(null)
  let messageDonnees = $state('')
  let ecriture = $state(false)

  async function lireDonnees() {
    try { inscriptible = (await api.get('/api/bascule')).donnees_inscriptibles } catch (err) { messageDonnees = err.message }
  }
  async function ecrireTemoin() {
    ecriture = true
    try { await api.post('/api/essai-ecriture'); messageDonnees = 'Fichier témoin écrit dans le dossier de données.' }
    catch (err) { messageDonnees = err.message }
    ecriture = false
    lireDonnees()
  }

  const jour = (le) => new Date(le + 'T12:00:00').toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })

  // Tranche 2 : journal des gestes écrits dans Gramps, chacun avec Annuler (refusé si un objet a changé depuis)
  let gestes = $state(null)
  let messageJournal = $state('')
  async function lireJournal() {
    try { gestes = (await api.get('/api/journal')).gestes } catch (err) { messageJournal = err.message; gestes = [] }
  }
  async function annulerGeste(g) {
    messageJournal = ''
    try {
      const r = await annuler(g.id)
      messageJournal = 'Annulé : ' + r.libelle
    } catch (err) {
      messageJournal = err.message
    }
    lireJournal()
  }
  const quand = (iso) => new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })

  onMount(() => {
    lireJournal()
    lireReglages()
    lireDates()
    lireDonnees()
  })
</script>

<header class="mb-5">
  <p class="etiquette">Racines</p>
  <h1 class="titre">Réglages</h1>
</header>

<div class="grid gap-3 md:grid-cols-2 md:gap-4">
  <section class="flex min-w-0 flex-col gap-3 rounded-2xl border bg-card p-5 md:col-span-2" aria-label="Journal des gestes">
    <div>
      <h2 class="text-lg font-semibold">Journal des gestes</h2>
      <p class="mt-1 text-sm text-muted-foreground">Ce que Racines a écrit dans Gramps, le plus récent en haut. Annuler rétablit le geste entier, ou refuse si l'arbre a changé depuis.</p>
    </div>
    {#if gestes === null}
      <p class="text-sm text-muted-foreground" role="status">Lecture du journal…</p>
    {:else if gestes.length === 0}
      <p class="text-sm text-muted-foreground">Aucun geste pour l'instant.</p>
    {:else}
      <ul class="flex flex-col divide-y rounded-xl border">
        {#each gestes as g (g.id)}
          <li class="flex min-w-0 flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
            <span class="min-w-0 flex-1">
              <span class="block break-words">{g.libelle}</span>
              <span class="block text-xs text-muted-foreground">{quand(g.quand)} · {g.etat}{g.etat === 'annulé' && g.annule_le ? ' le ' + quand(g.annule_le) : ''}</span>
            </span>
            {#if g.etat !== 'annulé'}
              <Button variant="outline" class="h-10" disabled={session.lecture_seule} onclick={() => annulerGeste(g)}>Annuler</Button>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}
    {#if messageJournal}<p class="text-sm" role="status">{messageJournal}</p>{/if}
  </section>

  <section class="flex min-w-0 flex-col gap-4 rounded-2xl border bg-card p-5" aria-label="Réglages">
    <div>
      <h2 class="text-lg font-semibold">Réglages</h2>
      <p class="mt-1 text-sm text-muted-foreground">Ils se changent ici, plus dans la stack. L'Anneau en garde une copie chaque nuit.</p>
    </div>
    {#if !reglages}
      <p class="text-sm text-muted-foreground" role="status">{messageReglages || 'Lecture des réglages…'}</p>
    {:else}
      <form class="flex flex-col gap-4" onsubmit={enregistrer}>
        <label class="flex flex-col gap-1.5 text-sm">
          {nom('message_accueil')}
          <input
            id="message-accueil"
            type="text"
            maxlength="200"
            placeholder="Affiché en tête de l'écran Bascule"
            bind:value={brouillon.message_accueil}
            class="h-10 min-w-0 rounded-lg border border-input bg-transparent px-3 text-base outline-none focus:border-ring"
          />
        </label>
        <div class="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={!modifie || enregistrement}>{enregistrement ? 'Enregistrement…' : 'Enregistrer'}</Button>
          {#if messageReglages}<p class="text-sm" role="status">{messageReglages}</p>{/if}
        </div>
      </form>
    {/if}
  </section>

  <section class="flex min-w-0 flex-col gap-4 rounded-2xl border bg-card p-5" aria-label="Restaurer les réglages">
    <div>
      <h2 class="text-lg font-semibold">Restaurer les réglages</h2>
      <p class="mt-1 text-sm text-muted-foreground">Reprendre les réglages d'un jour gardé par l'Anneau. Seuls les réglages de l'appli changent.</p>
    </div>
    {#if dates === null}
      <p class="text-sm text-muted-foreground" role="status">Lecture des sauvegardes…</p>
    {:else if dates.length === 0}
      <p class="text-sm text-muted-foreground" role="status">{messageRestaurer || "L'Anneau n'a encore aucune sauvegarde de Racines."}</p>
      <div><Button variant="outline" onclick={lireDates}>Réessayer</Button></div>
    {:else}
      <label class="flex flex-col gap-1.5 text-sm">
        Sauvegarde du
        <select
          id="date-sauvegarde"
          value={choisie}
          onchange={(e) => choisir(e.currentTarget.value)}
          class="h-10 min-w-0 rounded-lg border border-input bg-card px-3 text-base outline-none focus:border-ring"
        >
          {#each dates as d}<option value={d}>{jour(d)}</option>{/each}
        </select>
      </label>
      {#if apercu}
        {#if apercu.differences.length === 0}
          <p class="text-sm text-muted-foreground">Rien ne diffère des réglages actuels.</p>
        {:else}
          <ul class="flex flex-col divide-y rounded-xl border" aria-label="Différences">
            {#each apercu.differences as d}
              <li class="flex min-w-0 flex-col gap-0.5 px-3 py-2 text-sm">
                <span class="font-medium">{nom(d.cle)}</span>
                <span class="min-w-0 break-words text-muted-foreground">
                  {valeur(d.actuel)} <span aria-hidden="true">→</span><span class="sr-only">devient</span> <span class="text-foreground">{valeur(d.sauve)}</span>
                </span>
              </li>
            {/each}
          </ul>
          {#if confirmer}
            <div class="flex flex-wrap items-center gap-2" role="group" aria-label="Confirmer la restauration">
              <span class="text-sm">Remplacer {apercu.differences.length} réglage{apercu.differences.length > 1 ? 's' : ''} ?</span>
              <Button onclick={restaurer} disabled={attente}>Confirmer</Button>
              <Button variant="outline" onclick={() => (confirmer = false)}>Annuler</Button>
            </div>
          {:else}
            <div><Button onclick={() => (confirmer = true)}>Restaurer</Button></div>
          {/if}
        {/if}
      {/if}
      {#if messageRestaurer}<p class="text-sm" role="status">{messageRestaurer}</p>{/if}
    {/if}
  </section>

  <section class="flex min-w-0 flex-col gap-3 rounded-2xl border bg-card p-5 md:col-span-2" aria-label="Dossier de données">
    <div>
      <h2 class="text-lg font-semibold">Dossier de données</h2>
      <p class="mt-1 text-sm text-muted-foreground">Le seul endroit où Racines écrit. {inscriptible === null ? '' : inscriptible ? 'Écriture possible.' : 'Écriture refusée.'}</p>
    </div>
    <div class="flex flex-wrap items-center gap-2">
      <Button variant="outline" onclick={ecrireTemoin} disabled={ecriture || session.lecture_seule}>Écrire le fichier témoin</Button>
      {#if messageDonnees}<p class="text-sm" role="status">{messageDonnees}</p>{/if}
    </div>
  </section>

  <section class="rounded-2xl border bg-card p-5 md:col-span-2" aria-label="Écriture">
    <h2 class="text-lg font-semibold">Écriture</h2>
    <p class="mt-1 text-sm text-muted-foreground">
      {#if session.lecture_seule}
        Lecture seule : l'appli lit tout mais n'écrit nulle part hors de chez elle
        ({session.origine_lecture_seule === 'appli' ? 'RACINES_LECTURE_SEULE, pour cette appli seule' : 'MAISON_LECTURE_SEULE, pour toute la maison'}).
        Les réglages ci-dessus restent modifiables : ils sont à l'appli.
      {:else}
        L'appli écrit normalement. Pour le premier jour d'une nouvelle version : RACINES_LECTURE_SEULE=oui dans la stack (cette appli seule) ou MAISON_LECTURE_SEULE=oui (toutes).
      {/if}
    </p>
  </section>
</div>

<p class="mt-6 flex items-center justify-between gap-3 text-sm text-muted-foreground">
  <span>Racines {session.version}</span>
  <Button variant="outline" onclick={deconnecter}>Se déconnecter</Button>
</p>
