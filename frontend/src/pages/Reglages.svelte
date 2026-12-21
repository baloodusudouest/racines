<script>
  // « Réglages » (socle 0.17.0, format.md § 8) : seulement ce qui est propre à l'appli, regroupé par fonction ; puis le commun,
  // toujours dans cet ordre : Restaurer les réglages, Journal, lignes d'état, version et déconnexion.
  // Racines (0.11.0) n'a plus de bloc propre : ses deux réglages d'usage vivent là où ils servent. « Personne au centre de
  // l'arbre » se pose depuis l'écran Arbre (« Choisir comme départ ») ; « Groupes de carnet » est sur la fiche carnet de
  // Connexion (réglage d'un lien). Ils se restaurent et s'annulent d'ici : c'est le même Journal.
  //  - Aucun nom de variable, d'identifiant ni de date au format machine à l'écran.
  import { onMount } from 'svelte'
  import { api } from '$lib/api.js'
  import { NOM_APPLI } from '$lib/config.js'
  import { dateCourte, dateHeure } from '$lib/dates.ts'
  import { Button } from '$lib/components/ui/button/index.js'
  import Champ from '$lib/components/Champ.svelte'
  import Journal from '$lib/components/Journal.svelte'

  let { session, deconnecter, onversion = () => {}, liens = [] } = $props()

  // Noms affichés des réglages : UNE seule table, celle du serveur (REGLAGES_LIBELLES, rendue par GET /api/reglages dans
  // `noms`), la même que celle du Journal. Tant qu'elle n'est pas lue, ou pour une clé inconnue : jamais le nom technique.
  let noms = $state({})
  const nom = (cle) => noms[cle] ?? 'Un autre réglage'

  let journal = $state(null)           // le Journal est rechargé par journal.lire(), jamais recréé (F16)

  function prendre(_r, tableau) {
    if (tableau) noms = tableau
  }

  async function lireReglages() {
    try {
      const rep = await api.get('/api/reglages')
      prendre(rep.reglages, rep.noms)
    } catch { /* la table des noms n'est qu'un confort : « Un autre réglage » sert de repli */ }
  }

  // ------------------------------------------------------------ restaurer
  let dates = $state(null)          // null : pas encore demandé
  let choisie = $state('')
  let apercu = $state(null)         // { le, version, differences }
  let confirmer = $state(false)
  let messageRestaurer = $state('')
  let attente = $state(false)
  let lectureDates = $state(false)

  async function lireDates() {
    messageRestaurer = ''
    lectureDates = true
    try {
      dates = (await api.get('/api/restaurer')).dates
      if (dates.length && !choisie) await choisir(dates[0])
    } catch (err) {
      dates = []
      messageRestaurer = err.message
    }
    lectureDates = false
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
      prendre(r.reglages)
      messageRestaurer = `${r.appliques.length} réglage${r.appliques.length > 1 ? 's' : ''} restauré${r.appliques.length > 1 ? 's' : ''}`
        + (r.ignores.length ? ` ; ignoré${r.ignores.length > 1 ? 's' : ''} (valeur d'une autre version) : ${r.ignores.map(nom).join(', ')}.` : '.')
      apercu = { ...apercu, differences: [] }
      journal?.lire()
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
    if (typeof v === 'object') return v.regle ? 'réglé' : '(vide)'
    return String(v)
  }

  // ------------------------------------------------------------ lignes d'état (GET /api/etat)
  let etat = $state(null)
  let erreurEtat = $state(false)
  async function lireEtat() {
    try { etat = await api.get('/api/etat') } catch { erreurEtat = true }
  }
  const lectureSeule = $derived(etat ? etat.lecture_seule : session.lecture_seule)
  // La dernière sauvegarde de nuit de l'arbre (copie de Gramps relue contre l'arbre en ligne)
  function phraseSauvegarde(sv) {
    if (!sv) return 'aucune pour l\'instant'
    const quand = dateHeure(sv.le)
    const ecarts = sv.comparaison?.equivalent === false ? ` ; ${sv.comparaison.ecarts?.length ?? 0} écart(s) à la relecture` : ', relue complète'
    return `${quand}${ecarts}, ${sv.gardes ?? 1} copie${(sv.gardes ?? 1) > 1 ? 's' : ''} gardée${(sv.gardes ?? 1) > 1 ? 's' : ''}`
  }

  onMount(() => {
    lireReglages()
    lireEtat()
  })
</script>

<header class="mb-5">
  <h1 class="titre">Réglages</h1>
</header>

<div class="grid gap-3 md:grid-cols-2 md:gap-4">
  <section class="flex min-w-0 flex-col gap-4 rounded-2xl border bg-card p-5 md:col-span-2" aria-label="Restaurer les réglages">
    <div>
      <h2 class="text-intertitre font-semibold">Restaurer les réglages</h2>
      <p class="mt-1 text-secondaire text-muted-foreground">Reprendre les réglages d'un jour gardé par l'Anneau. Seuls les réglages de l'appli changent.</p>
    </div>
    {#if dates === null}
      <div><Button variant="outline" onclick={lireDates} disabled={lectureDates}>{lectureDates ? 'Lecture…' : 'Voir les sauvegardes'}</Button></div>
    {:else if dates.length === 0}
      <p class="text-secondaire text-muted-foreground" role="status">{messageRestaurer || "L'Anneau n'a encore aucune sauvegarde de cette appli."}</p>
      <div><Button variant="outline" onclick={lireDates} disabled={lectureDates}>Vérifier</Button></div>
    {:else}
      <Champ label="Sauvegarde du">
        <select
          id="date-sauvegarde"
          value={choisie}
          onchange={(e) => choisir(e.currentTarget.value)}
          class="h-11 min-w-0 rounded-lg border border-input bg-card px-3 text-courant outline-none focus:border-ring md:h-10"
        >
          {#each dates as d}<option value={d}>{dateCourte(d)}</option>{/each}
        </select>
      </Champ>
      {#if apercu}
        {#if apercu.differences.length === 0}
          <p class="text-secondaire text-muted-foreground">Rien ne diffère des réglages actuels.</p>
        {:else}
          <ul class="flex flex-col divide-y rounded-xl border" aria-label="Différences">
            {#each apercu.differences as d}
              <li class="flex min-w-0 flex-col gap-0.5 px-3 py-2 text-secondaire">
                <span class="font-medium">{nom(d.cle)}</span>
                <span class="min-w-0 break-words text-muted-foreground">
                  {valeur(d.actuel)} <span aria-hidden="true">→</span><span class="sr-only">devient</span> <span class="text-foreground">{valeur(d.sauve)}</span>
                </span>
              </li>
            {/each}
          </ul>
          {#if confirmer}
            <div class="flex flex-wrap items-center gap-2" role="group" aria-label="Confirmer la restauration">
              <span class="text-secondaire">Remplacer {apercu.differences.length} réglage{apercu.differences.length > 1 ? 's' : ''} ?</span>
              <Button variant="valider" onclick={restaurer} disabled={attente}>Confirmer</Button>
              <Button variant="outline" onclick={() => (confirmer = false)}>Annuler</Button>
            </div>
          {:else}
            <div><Button onclick={() => (confirmer = true)}>Restaurer</Button></div>
          {/if}
        {/if}
      {/if}
      {#if messageRestaurer}<p class="text-secondaire" role="status">{messageRestaurer}</p>{/if}
    {/if}
  </section>

  <div class="min-w-0 md:col-span-2"><Journal bind:this={journal} /></div>

  <section class="rounded-2xl border bg-card p-5 md:col-span-2" aria-label="État">
    <h2 class="text-intertitre font-semibold">État</h2>
    <dl class="mt-3 grid gap-x-6 gap-y-2 text-secondaire sm:grid-cols-[auto_1fr]">
      <dt class="text-muted-foreground">Données</dt>
      <dd>{#if etat}{etat.donnees_ecriture ? 'écriture possible' : 'écriture refusée'}{:else if erreurEtat}état indisponible{:else}lecture…{/if}</dd>
      <dt class="text-muted-foreground">Écriture</dt>
      <dd>{lectureSeule ? 'lecture seule' : 'permise'}</dd>
      <dt class="text-muted-foreground">Sauvegarde de Gramps</dt>
      <dd>{#if etat}{phraseSauvegarde(etat.sauvegarde)}{:else if erreurEtat}état indisponible{:else}lecture…{/if}</dd>
    </dl>
    {#if lectureSeule}
      <p class="mt-2 text-secondaire text-muted-foreground">L'appli lit tout mais n'écrit nulle part hors de chez elle. Les réglages restent modifiables : ils sont à l'appli.</p>
    {/if}
  </section>

  {#if liens.length}
    <!-- iPhone : les écrans rarement utiles ne sont pas dans la barre du bas, on les trouve ici (sur PC, au bas du rail) -->
    <section class="rounded-2xl border bg-card p-5 md:hidden" aria-label="Autres écrans">
      <h2 class="text-intertitre font-semibold">Autres écrans</h2>
      <ul class="mt-2 flex flex-col">
        {#each liens as l (l.page)}
          {@const Icone = l.icone}
          <li><a href={'#/' + l.page} class="flex h-11 items-center gap-3 text-courant"><Icone class="size-4 text-muted-foreground" aria-hidden="true" />{l.nom}</a></li>
        {/each}
      </ul>
    </section>
  {/if}
</div>

<p class="mt-6 flex items-center justify-between gap-3 text-secondaire text-muted-foreground">
  <Button variant="ghost" onclick={onversion} aria-haspopup="dialog" aria-label={`Nouveautés de la version ${session.version}`}>{NOM_APPLI} {session.version}</Button>
  <Button variant="outline" onclick={deconnecter}>Se déconnecter</Button>
</p>
