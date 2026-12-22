<script>
  // Fiche d'une personne.
  // Lecture : identité, liens (parents, conjoints avec mariage et divorce, enfants, frères et sœurs), suggestions,
  // « Demi-frère par … », suppression confirmée par un appui maintenu, « Ouvrir dans Gramps ».
  // 0.9.0 (choix du propriétaire du 18/12/2026) : « Modifier la fiche » met TOUTE la fiche en brouillon — identité, mariages,
  // personnes ajoutées (nouvelles ou déjà dans l'arbre) comme parent, conjoint, enfant, frère ou sœur, liens retirés.
  // Rien n'est écrit avant « Enregistrer » : tout part d'un coup (POST /api/personnes/<h>/fiche), un seul geste au
  // journal, un seul Annuler. Quitter la fiche avec des changements demande confirmation.
  import ExternalLink from '@lucide/svelte/icons/external-link'
  import Pencil from '@lucide/svelte/icons/pencil'
  import Plus from '@lucide/svelte/icons/plus'
  import Undo2 from '@lucide/svelte/icons/undo-2'
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Attente from '$lib/components/Attente.svelte'
  import Vide from '$lib/components/Vide.svelte'
  import Champ from '$lib/components/Champ.svelte'
  import ChampDate from '$lib/components/ChampDate.svelte'
  import FormPersonne from '$lib/components/FormPersonne.svelte'
  import LigneAjout from '$lib/components/LigneAjout.svelte'
  import { dernier, montrer } from '$lib/gestes.svelte.js'
  import BoutonMaintenu from '$lib/components/BoutonMaintenu.svelte'
  import { garde, QUESTION_QUITTER } from '$lib/brouillon.svelte.js'

  let { poignee, ondeconnecte, lectureSeule = false } = $props()

  let f = $state(null)
  let erreur = $state('')
  let message = $state('')
  let erreurs = $state({})
  let attente = $state(false)
  let suppression = $state(null)   // bilan de la suppression
  let lieux = $state([])

  // Brouillon de la fiche (null : lecture)
  let edition = $state(null)       // { identite, depart (JSON de l'identité lue), ajouts: [], retraits: [], couples: {} }
  let couple = $state(null)        // couple ouvert : { famille, nom, mariage, divorce }
  let compteur = 0

  async function lire() {
    erreur = ''
    try {
      f = await api.get('/api/personnes/' + poignee)
    } catch (err) {
      if (err.statut === 401) ondeconnecte?.()
      else erreur = err.message
    }
  }

  async function chargerLieux() {
    try { lieux = (await api.get('/api/lieux')).lieux } catch { lieux = [] }
  }

  $effect(() => {
    poignee
    lire()
    edition = null
  })

  // une annulation depuis le bandeau : relire (le brouillon en cours est gardé)
  let vuCompteur = dernier.compteur
  $effect(() => {
    if (dernier.compteur !== vuCompteur) {
      vuCompteur = dernier.compteur
      lire()
    }
  })

  function apres(r) {
    montrer(r)
    message = ''
    if (r.fiche && r.fiche.poignee === poignee) f = r.fiche
    else lire()                 // le geste a rendu la fiche d'une autre personne (suggestion acceptée) : relire
  }

  async function geste(appel) {
    attente = true
    erreurs = {}
    message = ''
    try {
      apres(await appel())
      return true
    } catch (err) {
      if (err.champ) erreurs = { [err.champ]: err.message }
      else message = err.message
      return false
    } finally {
      attente = false
    }
  }

  // ------------------------------------------------------------------ brouillon
  function identiteLue() {
    return {
      prenoms: f.prenoms, nom: f.nom_famille, surnom: f.surnom, genre: f.genre_code,
      naissance: { date: f.naissance_detail.date, lieu: f.naissance_detail.lieu },
      deces: { decede: f.decede, date: f.deces_detail.date, lieu: f.deces_detail.lieu },
    }
  }

  function ouvrirEdition(type = '') {
    chargerLieux()
    const identite = identiteLue()
    edition = { identite, depart: JSON.stringify(identite), ajouts: [], retraits: [], couples: {} }
    erreurs = {}
    message = ''
    if (type) ajouter(type)
  }

  const identiteChangee = $derived(edition ? JSON.stringify(edition.identite) !== edition.depart : false)
  const nbChangements = $derived(edition
    ? (identiteChangee ? 1 : 0) + Object.keys(edition.couples).length + edition.ajouts.length + edition.retraits.length
    : 0)

  $effect(() => {
    garde.actif = nbChangements > 0
  })
  $effect(() => () => (garde.actif = false))      // en quittant l'écran

  function retenir(e) {
    if (garde.actif) {
      e.preventDefault()
      e.returnValue = QUESTION_QUITTER
    }
  }

  // 0.11.0 : « Abandonner » demande une confirmation dans la page (plus de fenêtre du navigateur) quand des changements existent
  let abandonDemande = $state(false)
  function abandonner() {
    if (nbChangements && !abandonDemande) { abandonDemande = true; return }
    abandonDemande = false
    edition = null
    couple = null
    erreurs = {}
    message = ''
  }

  // « avec qui ? » : ligne du brouillon qu'une ligne peut désigner
  const AVEC = { enfant: 'conjoint', parent: 'parent', frere: 'parent' }
  const QUESTIONS = { enfant: 'Avec qui ?', parent: 'Avec quel autre parent ?', frere: 'Par quels parents ?' }

  function nomLigne(l) {
    if (l.mode === 'existante') return l.cible?.nom || 'personne à choisir'
    return `${l.nouvelle.prenoms} ${l.nouvelle.nom}`.trim() || 'personne sans nom'
  }

  function optionsPour(l) {
    if (l.type === 'conjoint') return []
    const lies = edition.ajouts.filter((x) => x !== l && x.type === AVEC[l.type])
    const duBrouillon = lies.map((x) => ({
      valeur: 'brouillon:' + x.id,
      libelle: (l.type === 'frere' ? 'par ' : 'avec ') + nomLigne(x) + ' (ajouté ici)',
    }))
    return [...duBrouillon, ...(f.choix_ajout?.[l.type]?.options ?? [])]
  }

  function avecParDefaut(type) {
    const serveur = f.choix_ajout?.[type]?.defaut ?? ''
    if (type === 'enfant') {
      const conjoints = edition.ajouts.filter((x) => x.type === 'conjoint')
      return conjoints.length === 1 ? 'brouillon:' + conjoints[0].id : serveur
    }
    if (type === 'parent') {
      // le premier parent ajouté ici, encore seul, devient l'autre parent proposé
      const seul = edition.ajouts.find((x) => x.type === 'parent' && x.avec === 'nouvelle'
        && !edition.ajouts.some((y) => y.avec === 'brouillon:' + x.id))
      return seul ? 'brouillon:' + seul.id : serveur
    }
    if (type === 'frere') {
      const parent = edition.ajouts.find((x) => x.type === 'parent')
      return parent ? 'brouillon:' + parent.id : serveur
    }
    return ''
  }

  function ajouter(type) {
    // nom pré-rempli pour un enfant, un frère ou une sœur (choix du propriétaire), modifiable
    const nom = type === 'enfant' || type === 'frere' ? edition.identite.nom : ''
    edition.ajouts.push({
      id: 'l' + ++compteur, type, mode: 'nouvelle', cible: null, avec: avecParDefaut(type),
      nouvelle: { prenoms: '', nom, genre: 2, naissance: { date: '' } },
    })
  }

  function enlever(l) {
    edition.ajouts = edition.ajouts.filter((x) => x !== l)
    for (const x of edition.ajouts) {
      if (x.avec === 'brouillon:' + l.id) x.avec = f.choix_ajout?.[x.type]?.defaut ?? ''
    }
  }

  function estRetire(type, p) {
    return edition?.retraits.some((r) => r.type === type && r.autre === p.poignee && r.famille === p.famille)
  }

  function basculerRetrait(type, p) {
    if (estRetire(type, p)) {
      edition.retraits = edition.retraits.filter((r) => !(r.type === type && r.autre === p.poignee && r.famille === p.famille))
    } else {
      edition.retraits.push({ type, autre: p.poignee, famille: p.famille, nom: p.nom })
    }
  }

  function ouvrirCouple(c) {
    const deja = edition.couples[c.famille]
    couple = { famille: c.famille, nom: c.nom, mariage: { ...(deja?.mariage ?? c.mariage) }, divorce: { ...(deja?.divorce ?? c.divorce) } }
  }

  function garderCouple(e) {
    e.preventDefault()
    const c = f.conjoints.find((x) => x.famille === couple.famille)
    const pareil = (a, b) => (a.date || '') === (b.date || '') && (a.lieu || '') === (b.lieu || '')
    if (c && pareil(c.mariage, couple.mariage) && pareil(c.divorce, couple.divorce)) delete edition.couples[couple.famille]
    else edition.couples[couple.famille] = { famille: couple.famille, mariage: couple.mariage, divorce: couple.divorce }
    couple = null
  }

  function erreursLigne(l) {
    const r = {}
    for (const k of ['prenoms', 'naissance', 'cible', 'avec']) if (erreurs[l.id + '.' + k]) r[k] = erreurs[l.id + '.' + k]
    return r
  }

  async function enregistrer() {
    const corps = {
      couples: Object.values(edition.couples),
      retraits: edition.retraits.map(({ type, autre, famille }) => ({ type, autre, famille })),
      ajouts: edition.ajouts.map((l) => ({
        id: l.id, type: l.type, avec: l.avec || null,
        ...(l.mode === 'existante'
          ? { cible: l.cible?.poignee ?? null }
          : { nouvelle: { ...l.nouvelle, genre: Number(l.nouvelle.genre) } }),
      })),
    }
    if (identiteChangee) corps.identite = { ...edition.identite, genre: Number(edition.identite.genre) }
    attente = true
    erreurs = {}
    message = ''
    try {
      const r = await api.post(`/api/personnes/${poignee}/fiche`, corps)
      garde.actif = false
      edition = null
      couple = null
      apres(r)
    } catch (err) {
      if (err.statut === 401) ondeconnecte?.()
      if (err.champ) erreurs = { [err.champ]: err.message }
      message = err.message + ' Rien n\'a été écrit ; le brouillon est gardé.'
    } finally {
      attente = false
    }
  }

  // ------------------------------------------------------------------ gestes immédiats (hors brouillon)
  async function accepter(s) {
    await geste(() => api.post('/api/suggestions/accepter', { enfant: s.enfant, depuis: s.depuis, vers: s.vers }))
  }

  async function ecarter(s) {
    try {
      await api.post('/api/suggestions/ecarter', { cle: s.cle })
      f.suggestions = f.suggestions.filter((x) => x.cle !== s.cle)
    } catch (err) {
      message = err.message
    }
  }

  async function ouvrirSuppression() {
    try {
      suppression = await api.get(`/api/personnes/${poignee}/suppression`)
    } catch (err) {
      message = err.message
    }
  }

  // 0.11.0 : la suppression se confirme par un appui maintenu (BoutonMaintenu) ; le serveur reçoit toujours le nom, qu'il compare
  async function supprimer() {
    if (await geste(() => api.post(`/api/personnes/${poignee}/supprimer`, { confirmation: suppression.nom }))) {
      location.hash = '#/personnes'
    }
  }

  const groupes = [
    { cle: 'parents', titre: 'Parents', type: 'parent', bouton: 'parent', vide: 'Aucun parent écrit.' },
    { cle: 'conjoints', titre: 'Conjoints', type: 'conjoint', bouton: 'conjoint', vide: 'Aucun conjoint écrit.' },
    { cle: 'enfants', titre: 'Enfants', type: 'enfant', bouton: 'enfant', vide: 'Aucun enfant écrit.' },
    { cle: 'freres', titre: 'Frères et sœurs', type: 'frere', bouton: 'frère ou sœur', vide: 'Aucun frère ni sœur écrit.' },
  ]
  const titresAjout = { parent: 'Nouveau parent', conjoint: 'Nouveau conjoint', enfant: 'Nouvel enfant', frere: 'Nouveau frère ou nouvelle sœur' }
  const vie = (p) => [p.naissance, p.deces].filter(Boolean).join(' – ')
  const classe = 'h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-courant outline-none focus:border-ring'
  const exclus = $derived(edition ? edition.ajouts.filter((x) => x.cible).map((x) => x.cible.poignee) : [])
</script>

<svelte:window onbeforeunload={retenir} />

<p class="mb-3 text-secondaire"><a href="#/personnes" class="text-muted-foreground hover:text-foreground">← Personnes</a></p>

{#if erreur}
  <Vide titre="Cette fiche n'a pas pu être lue." texte={erreur} action={{ libelle: 'Retour aux personnes', href: '#/personnes' }} />
{:else if !f}
  <Attente forme="liste" nombre={6} libelle="Lecture de la fiche…" />
{:else}
  <header class="mb-5 flex flex-wrap items-end justify-between gap-3">
    <div class="min-w-0">
      <h1 class="titre break-words">{f.nom}</h1>
      <p class="mt-1 text-courant text-muted-foreground">{[f.genre, f.surnom ? '« ' + f.surnom + ' »' : '', vie(f) || (f.decede ? 'décédé(e)' : '')].filter(Boolean).join(' · ')}</p>
      {#if lectureSeule}<p class="mt-1 text-secondaire text-muted-foreground">Lecture seule : rien n'est écrit dans Gramps.</p>{/if}
    </div>
    <div class="flex flex-wrap gap-2">
      {#if !edition}
        <Button onclick={() => ouvrirEdition()} disabled={lectureSeule}><Pencil aria-hidden="true" /> Modifier la fiche</Button>
        <Button variant="outline" href={'#/arbre/' + f.poignee}>Voir dans l'arbre</Button>
        {#if f.lien_gramps}
          <Button variant="outline" href={f.lien_gramps} target="_blank" rel="noopener">
            <ExternalLink aria-hidden="true" /> Ouvrir dans Gramps
          </Button>
        {/if}
      {/if}
    </div>
  </header>

  {#if message && !edition}<p class="mb-4 rounded-xl border border-destructive/50 px-4 py-2 text-secondaire" role="alert">{message}</p>{/if}
  {#if f.doublons?.length && !edition}
    <p class="mb-4 rounded-xl border border-primary/50 px-4 py-2 text-secondaire" role="status">
      Doublon probable : {f.doublons.map((d) => d.fiches.map((x) => x.nom).join(' et ')).join(' ; ')}.
      <a href="#/a-traiter" class="underline">Fusionner ou séparer dans À traiter</a>
    </p>
  {/if}
  {#if edition}
    <p class="mb-4 rounded-xl border border-primary/50 px-4 py-2 text-secondaire" role="status">
      Fiche en modification : rien n'est écrit avant « Enregistrer ». Tout part d'un coup, et s'annule d'un coup.
    </p>
  {/if}

  <div class="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
    <!-- Identité -->
    <section class="flex min-w-0 flex-col gap-4 self-start rounded-2xl border bg-card p-4 md:p-5" aria-labelledby="titre-identite">
      <h2 id="titre-identite" class="text-intertitre font-semibold">Identité</h2>
      {#if edition}
        <div class="flex min-w-0 flex-col gap-4" role="form" aria-label="Identité">
          <FormPersonne bind:valeurs={edition.identite} {erreurs} {lieux} />
        </div>
      {:else}
        <dl class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-secondaire">
          <dt class="text-muted-foreground">Prénoms</dt><dd class="break-words">{f.prenoms || '—'}</dd>
          <dt class="text-muted-foreground">Nom</dt><dd class="break-words">{f.nom_famille || '—'}</dd>
          <dt class="text-muted-foreground">Naissance</dt>
          <dd class="break-words">{[f.naissance_detail.date, f.naissance_detail.lieu].filter(Boolean).join(', ') || '—'}</dd>
          {#if f.decede}
            <dt class="text-muted-foreground">Décès</dt>
            <dd class="break-words">{[f.deces_detail.date, f.deces_detail.lieu].filter(Boolean).join(', ') || 'date inconnue'}</dd>
          {/if}
          {#each Object.entries(f.liens_maison) as [cle]}
            <dt class="text-muted-foreground">{cle}</dt><dd>relié(e)</dd>
          {/each}
        </dl>
      {/if}
    </section>

    <!-- Liens -->
    <section class="flex min-w-0 flex-col gap-5 rounded-2xl border bg-card p-4 md:p-5" aria-labelledby="titre-liens">
      <h2 id="titre-liens" class="text-intertitre font-semibold">Liens</h2>
      {#if f.suggestions?.length && !edition}
        <div class="flex min-w-0 flex-col gap-2" role="region" aria-label="Suggestions">
          <h3 class="etiquette">Suggestions</h3>
          {#each f.suggestions as s (s.cle)}
            <div class="flex min-w-0 flex-col gap-2 rounded-xl border border-primary/40 px-3 py-2">
              <p class="text-secondaire">{s.texte}</p>
              <p class="text-petit text-muted-foreground">{s.detail}</p>
              <div class="flex flex-wrap gap-2">
                <Button variant="outline" disabled={attente || lectureSeule} onclick={() => accepter(s)}>Oui, relier</Button>
                <Button variant="ghost" disabled={attente} onclick={() => ecarter(s)}>Non</Button>
              </div>
            </div>
          {/each}
        </div>
      {/if}
      {#each groupes as g}
        {@const lignes = edition ? edition.ajouts.filter((x) => x.type === g.type) : []}
        <div class="flex min-w-0 flex-col gap-2">
          <div class="flex items-center justify-between gap-2">
            <h3 class="etiquette">{g.titre}</h3>
            <Button variant="ghost" size="sm" disabled={lectureSeule}
                    onclick={() => (edition ? ajouter(g.type) : ouvrirEdition(g.type))}>
              <Plus aria-hidden="true" /> {g.bouton}
            </Button>
          </div>
          {#if f[g.cle].length === 0 && lignes.length === 0}
            <p class="text-secondaire text-muted-foreground">{g.vide}</p>
          {/if}
          {#if f[g.cle].length}
            <ul class="flex flex-col divide-y rounded-xl border">
              {#each f[g.cle] as p (p.poignee + p.famille)}
                {@const retire = estRetire(g.type, p)}
                <li class="flex min-w-0 flex-col gap-2 px-3 py-2">
                  <div class="flex min-w-0 flex-wrap items-center justify-between gap-2">
                    <a href={'#/personne/' + p.poignee} class={'min-w-0 flex-1 hover:underline' + (retire ? ' line-through opacity-60' : '')}>
                      <span class="block truncate">{p.nom}</span>
                      <span class="block truncate text-petit text-muted-foreground">
                        {vie(p)}
                        {#if g.type === 'conjoint'}{vie(p) ? ' · ' : ''}{p.en_couple ? 'en couple' : 'parents ensemble'}{/if}
                        {#if g.type === 'enfant' && p.avec}{vie(p) ? ' · ' : ''}avec {p.avec}{/if}
                        {#if g.type === 'frere' && !p.par_les_parents}{vie(p) ? ' · ' : ''}sans parent commun écrit{/if}
                        {#if g.type === 'frere' && p.demi_par}{vie(p) ? ' · ' : ''}demi-{p.genre === 'femme' ? 'sœur' : 'frère'} par {p.demi_par}{/if}
                      </span>
                    </a>
                    {#if edition}
                      <div class="flex shrink-0 gap-1">
                        {#if g.type === 'conjoint' && !retire}
                          <Button variant="ghost" size="sm" onclick={() => ouvrirCouple(p)}>
                            Mariage{edition.couples[p.famille] ? ' (modifié)' : ''}
                          </Button>
                        {/if}
                        {#if !(g.type === 'frere' && p.par_les_parents)}
                          <Button variant="ghost" size="sm" onclick={() => basculerRetrait(g.type, p)}>
                            {#if retire}<Undo2 aria-hidden="true" /> Garder{:else}Retirer{/if}
                          </Button>
                        {/if}
                      </div>
                    {/if}
                  </div>
                  {#if retire}<p class="text-petit text-destructive">Sera retiré(e) des {g.titre.toLowerCase()} à l'enregistrement.</p>{/if}
                  {#if g.type === 'conjoint' && (p.mariage.date || p.mariage.lieu || p.divorce.date)}
                    <p class="text-petit text-muted-foreground">
                      {#if p.mariage.date || p.mariage.lieu}Mariage : {[p.mariage.date, p.mariage.lieu].filter(Boolean).join(', ')}{/if}
                      {#if p.divorce.date || p.divorce.lieu} · Divorce : {[p.divorce.date, p.divorce.lieu].filter(Boolean).join(', ')}{/if}
                    </p>
                  {/if}
                  {#if g.type === 'frere' && p.parents_possibles?.length && !edition}
                    <div class="flex flex-wrap gap-1" role="group" aria-label={'Parent commun avec ' + p.nom}>
                      {#each p.parents_possibles as q}
                        <Button variant="outline" size="sm" disabled={attente || lectureSeule}
                                onclick={() => geste(() => api.post(`/api/personnes/${poignee}/demi`, { frere: p.poignee, parent: q.poignee }))}>
                          Demi-{p.genre === 'femme' ? 'sœur' : 'frère'} par {q.nom}
                        </Button>
                      {/each}
                    </div>
                  {/if}
                  {#if couple && couple.famille === p.famille && g.type === 'conjoint'}
                    <form class="flex min-w-0 flex-col gap-3 rounded-lg bg-secondary/50 p-3" onsubmit={garderCouple} aria-label={'Mariage avec ' + p.nom}>
                      <div class="grid min-w-0 gap-3 sm:grid-cols-2">
                        <ChampDate label="Mariage" bind:value={couple.mariage.date} erreur={erreurs.mariage} />
                        <Champ label="Lieu du mariage"><input type="text" bind:value={couple.mariage.lieu} class={classe} list="lieux-couple" /></Champ>
                        <ChampDate label="Divorce" bind:value={couple.divorce.date} erreur={erreurs.divorce} />
                        <Champ label="Lieu du divorce"><input type="text" bind:value={couple.divorce.lieu} class={classe} list="lieux-couple" /></Champ>
                      </div>
                      <datalist id="lieux-couple">{#each lieux as l}<option value={l}></option>{/each}</datalist>
                      <p class="text-petit text-muted-foreground">Vider une date et son lieu retire l'événement. Écrit avec le reste de la fiche.</p>
                      <div class="flex flex-wrap gap-2">
                        <Button type="submit" variant="outline">Garder dans le brouillon</Button>
                        <Button type="button" variant="ghost" onclick={() => (couple = null)}>Fermer</Button>
                      </div>
                    </form>
                  {/if}
                </li>
              {/each}
            </ul>
          {/if}
          {#each lignes as l (l.id)}
            {@const i = edition.ajouts.indexOf(l)}
            <LigneAjout bind:ligne={edition.ajouts[i]} {poignee} titre={titresAjout[g.type]}
                        options={optionsPour(l)} question={QUESTIONS[g.type] || ''} erreurs={erreursLigne(l)}
                        exclus={exclus} onretirer={() => enlever(l)} />
          {/each}
        </div>
      {/each}
    </section>
  </div>

  {#if !edition}
    <!-- Suppression (geste immédiat, hors brouillon) -->
    <section class="mt-4 flex min-w-0 flex-col gap-3 rounded-2xl border border-destructive/30 p-4 md:p-5" aria-labelledby="titre-supprimer">
      <h2 id="titre-supprimer" class="text-intertitre font-semibold">Supprimer la personne</h2>
      {#if !suppression}
        <p class="text-secondaire text-muted-foreground">Retire la personne de l'arbre avec ses liens. Le geste s'annule depuis le bandeau ou le Journal (Réglages).</p>
        <div><Button variant="outline" disabled={lectureSeule} onclick={ouvrirSuppression}>Supprimer…</Button></div>
      {:else}
        <div class="flex min-w-0 flex-col gap-3">
          <p class="text-secondaire">
            Partent avec {suppression.nom} : {suppression.liens} lien{suppression.liens > 1 ? 's' : ''} dans l'arbre
            {#if Object.keys(suppression.liens_maison).length}, et son lien avec {Object.keys(suppression.liens_maison).join(', ')}
              (carnet et Sillage ne la verront plus ; un Annuler la rend){/if}.
          </p>
          {#if erreurs.confirmation}<p class="text-secondaire text-destructive" role="alert">{erreurs.confirmation}</p>{/if}
          <div class="flex flex-wrap items-center gap-2">
            <BoutonMaintenu forme="bouton" nom="Supprimer" disabled={attente || lectureSeule} onconfirme={supprimer} />
            <Button variant="outline" onclick={() => (suppression = null)}>Garder</Button>
          </div>
        </div>
      {/if}
    </section>
  {:else}
    <!-- espace pour la barre du brouillon -->
    <div class="h-28 md:h-20" aria-hidden="true"></div>
    <div
      class="fixed inset-x-3 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-30 mx-auto flex max-w-xl flex-col gap-2 rounded-xl border bg-card px-4 py-3 shadow-lg md:bottom-6 md:left-56"
      role="region" aria-label="Enregistrer la fiche"
    >
      {#if message}<p class="text-secondaire text-destructive" role="alert">{message}</p>{/if}
      <div class="flex flex-wrap items-center gap-2">
        <span class="min-w-0 flex-1 text-secondaire text-muted-foreground">
          {nbChangements === 0 ? 'Aucun changement' : nbChangements + ' changement' + (nbChangements > 1 ? 's' : '')}
        </span>
        {#if abandonDemande}
          <span class="text-secondaire">Abandonner {nbChangements > 1 ? 'les ' + nbChangements + ' changements' : 'le changement'} ?</span>
          <Button variant="outline" onclick={() => (abandonDemande = false)}>Rester</Button>
        {/if}
        <Button variant="outline" disabled={attente} onclick={abandonner}>Abandonner</Button>
        <Button disabled={attente || nbChangements === 0} onclick={enregistrer}>
          {attente ? 'Écriture…' : 'Enregistrer'}
        </Button>
      </div>
    </div>
  {/if}
{/if}
