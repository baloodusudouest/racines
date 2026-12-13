<script>
  // Fiche d'une personne (tranche 2) : identité, naissance et décès modifiables ; liens (parents, conjoints avec mariage
  // et divorce, enfants, frères et sœurs) retirables en un geste confirmé ; + parent / + enfant / + conjoint / + frère ou
  // sœur ; suppression confirmée en tapant le nom ; « Ouvrir dans Gramps ». Chaque geste peut être annulé (bandeau).
  import ExternalLink from '@lucide/svelte/icons/external-link'
  import Pencil from '@lucide/svelte/icons/pencil'
  import Plus from '@lucide/svelte/icons/plus'
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Attente from '$lib/components/Attente.svelte'
  import Vide from '$lib/components/Vide.svelte'
  import Champ from '$lib/components/Champ.svelte'
  import ChampDate from '$lib/components/ChampDate.svelte'
  import FormPersonne from '$lib/components/FormPersonne.svelte'
  import AjoutLien from '$lib/components/AjoutLien.svelte'
  import { dernier, montrer } from '$lib/gestes.svelte.js'

  let { poignee, ondeconnecte, lectureSeule = false } = $props()

  let f = $state(null)
  let erreur = $state('')
  let message = $state('')
  let edition = $state(null)
  let erreurs = $state({})
  let attente = $state(false)
  let ajout = $state('')           // type du lien en cours d'ajout
  let aRetirer = $state(null)      // { type, autre, famille, nom }
  let couple = $state(null)        // { famille, mariage, divorce }
  let suppression = $state(null)   // bilan + texte tapé
  let lieux = $state([])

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
    dernier.compteur        // une annulation depuis le bandeau : relire
    lire()
    ajout = ''
    edition = null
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
      const r = await appel()
      apres(r)
      return true
    } catch (err) {
      if (err.champ) erreurs = { [err.champ]: err.message }
      else message = err.message
      return false
    } finally {
      attente = false
    }
  }

  function ouvrirEdition() {
    chargerLieux()
    edition = {
      prenoms: f.prenoms, nom: f.nom_famille, surnom: f.surnom, genre: f.genre_code,
      naissance: { date: f.naissance_detail.date, lieu: f.naissance_detail.lieu },
      deces: { decede: f.decede, date: f.deces_detail.date, lieu: f.deces_detail.lieu },
    }
  }

  async function enregistrer(e) {
    e.preventDefault()
    if (await geste(() => api.put('/api/personnes/' + poignee, { ...edition, genre: Number(edition.genre) }))) edition = null
  }

  async function retirer() {
    const { type, autre, famille } = aRetirer
    if (await geste(() => api.post(`/api/personnes/${poignee}/liens/retirer`, { type, autre, famille }))) aRetirer = null
  }

  function ouvrirCouple(c) {
    chargerLieux()
    couple = { famille: c.famille, nom: c.nom, mariage: { ...c.mariage }, divorce: { ...c.divorce } }
  }

  async function enregistrerCouple(e) {
    e.preventDefault()
    const corps = { personne: poignee, mariage: couple.mariage, divorce: couple.divorce }
    if (await geste(() => api.put(`/api/familles/${couple.famille}/couple`, corps))) couple = null
  }

  // 0.3.2 : « Aussi l'enfant de C ? »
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
      suppression = { ...(await api.get(`/api/personnes/${poignee}/suppression`)), texte: '' }
    } catch (err) {
      message = err.message
    }
  }

  async function supprimer(e) {
    e.preventDefault()
    if (await geste(() => api.post(`/api/personnes/${poignee}/supprimer`, { confirmation: suppression.texte }))) {
      location.hash = '#/personnes'
    }
  }

  const groupes = [
    { cle: 'parents', titre: 'Parents', type: 'parent', bouton: '+ parent', vide: 'Aucun parent écrit.' },
    { cle: 'conjoints', titre: 'Conjoints', type: 'conjoint', bouton: '+ conjoint', vide: 'Aucun conjoint écrit.' },
    { cle: 'enfants', titre: 'Enfants', type: 'enfant', bouton: '+ enfant', vide: 'Aucun enfant écrit.' },
    { cle: 'freres', titre: 'Frères et sœurs', type: 'frere', bouton: '+ frère ou sœur', vide: 'Aucun frère ni sœur écrit.' },
  ]
  const titresAjout = { parent: 'Ajouter un parent', conjoint: 'Ajouter un conjoint', enfant: 'Ajouter un enfant', frere: 'Ajouter un frère ou une sœur' }
  const vie = (p) => [p.naissance, p.deces].filter(Boolean).join(' – ')
  const classe = 'h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-base outline-none focus:border-ring'
</script>

<p class="mb-3 text-sm"><a href="#/personnes" class="text-muted-foreground hover:text-foreground">← Personnes</a></p>

{#if erreur}
  <Vide titre="Cette fiche n'a pas pu être lue." texte={erreur} action={{ libelle: 'Retour aux personnes', href: '#/personnes' }} />
{:else if !f}
  <Attente forme="liste" nombre={6} libelle="Lecture de la fiche…" />
{:else}
  <header class="mb-5 flex flex-wrap items-end justify-between gap-3">
    <div class="min-w-0">
      <p class="etiquette">{f.genre}{f.surnom ? ' · « ' + f.surnom + ' »' : ''}</p>
      <h1 class="titre break-words">{f.nom}</h1>
      {#if vie(f) || f.decede}<p class="mt-1 text-muted-foreground">{vie(f) || 'décédé(e)'}</p>{/if}
    </div>
    <div class="flex flex-wrap gap-2">
    <Button variant="outline" href={'#/arbre/' + f.poignee} class="h-11 px-4">Voir dans l'arbre</Button>
    {#if f.lien_gramps}
      <Button variant="outline" href={f.lien_gramps} target="_blank" rel="noopener" class="h-11 px-4">
        <ExternalLink aria-hidden="true" /> Ouvrir dans Gramps
      </Button>
    {/if}
    </div>
  </header>

  {#if message}<p class="mb-4 rounded-xl border border-destructive/50 px-4 py-2 text-sm" role="alert">{message}</p>{/if}
  {#if f.doublons?.length}
    <p class="mb-4 rounded-xl border border-primary/50 px-4 py-2 text-sm" role="status">
      Doublon probable : {f.doublons.map((d) => d.fiches.map((x) => x.nom).join(' et ')).join(' ; ')}.
      <a href="#/a-traiter" class="underline">Fusionner ou séparer dans À traiter</a>
    </p>
  {/if}

  <div class="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
    <!-- Identité -->
    <section class="flex min-w-0 flex-col gap-4 self-start rounded-2xl border bg-card p-4 md:p-5" aria-labelledby="titre-identite">
      <div class="flex items-center justify-between gap-2">
        <h2 id="titre-identite" class="text-lg font-semibold">Identité</h2>
        {#if !edition}
          <Button variant="ghost" onclick={ouvrirEdition} disabled={lectureSeule}><Pencil aria-hidden="true" /> Modifier</Button>
        {/if}
      </div>
      {#if edition}
        <form class="flex min-w-0 flex-col gap-4" onsubmit={enregistrer}>
          <FormPersonne bind:valeurs={edition} {erreurs} {lieux} />
          <div class="flex flex-wrap gap-2">
            <Button type="submit" disabled={attente}>{attente ? 'Écriture…' : 'Enregistrer'}</Button>
            <Button type="button" variant="outline" onclick={() => (edition = null)}>Fermer</Button>
          </div>
        </form>
      {:else}
        <dl class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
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
      <h2 id="titre-liens" class="text-lg font-semibold">Liens</h2>
      {#if f.suggestions?.length}
        <div class="flex min-w-0 flex-col gap-2" role="region" aria-label="Suggestions">
          <h3 class="etiquette">Suggestions</h3>
          {#each f.suggestions as s (s.cle)}
            <div class="flex min-w-0 flex-col gap-2 rounded-xl border border-primary/40 px-3 py-2">
              <p class="text-sm">{s.texte}</p>
              <p class="text-xs text-muted-foreground">{s.detail}</p>
              <div class="flex flex-wrap gap-2">
                <Button variant="outline" class="h-10" disabled={attente || lectureSeule} onclick={() => accepter(s)}>Oui, relier</Button>
                <Button variant="ghost" class="h-10" disabled={attente} onclick={() => ecarter(s)}>Non</Button>
              </div>
            </div>
          {/each}
        </div>
      {/if}
      {#each groupes as g}
        <div class="flex min-w-0 flex-col gap-2">
          <div class="flex items-center justify-between gap-2">
            <h3 class="etiquette">{g.titre}</h3>
            {#if ajout !== g.type}
              <Button variant="ghost" size="sm" class="h-9" disabled={lectureSeule} onclick={() => { chargerLieux(); ajout = g.type }}>
                <Plus aria-hidden="true" /> {g.bouton.slice(2)}
              </Button>
            {/if}
          </div>
          {#if f[g.cle].length === 0}
            <p class="text-sm text-muted-foreground">{g.vide}</p>
          {:else}
            <ul class="flex flex-col divide-y rounded-xl border">
              {#each f[g.cle] as p (p.poignee + p.famille)}
                <li class="flex min-w-0 flex-col gap-2 px-3 py-2">
                  <div class="flex min-w-0 flex-wrap items-center justify-between gap-2">
                    <a href={'#/personne/' + p.poignee} class="min-w-0 flex-1 hover:underline">
                      <span class="block truncate">{p.nom}</span>
                      <span class="block truncate text-xs text-muted-foreground">
                        {vie(p)}
                        {#if g.type === 'conjoint'}{vie(p) ? ' · ' : ''}{p.en_couple ? 'en couple' : 'parents ensemble'}{/if}
                        {#if g.type === 'enfant' && p.avec}{vie(p) ? ' · ' : ''}avec {p.avec}{/if}
                        {#if g.type === 'frere' && !p.par_les_parents}{vie(p) ? ' · ' : ''}sans parent commun écrit{/if}
                        {#if g.type === 'frere' && p.demi_par}{vie(p) ? ' · ' : ''}demi-{p.genre === 'femme' ? 'sœur' : 'frère'} par {p.demi_par}{/if}
                      </span>
                    </a>
                    <div class="flex shrink-0 gap-1">
                      {#if g.type === 'conjoint'}
                        <Button variant="ghost" size="sm" class="h-9" disabled={lectureSeule} onclick={() => ouvrirCouple(p)}>Mariage</Button>
                      {/if}
                      {#if !(g.type === 'frere' && p.par_les_parents)}
                        <Button variant="ghost" size="sm" class="h-9" disabled={lectureSeule}
                                onclick={() => (aRetirer = { type: g.type, autre: p.poignee, famille: p.famille, nom: p.nom })}>Retirer</Button>
                      {/if}
                    </div>
                  </div>
                  {#if g.type === 'conjoint' && (p.mariage.date || p.mariage.lieu || p.divorce.date)}
                    <p class="text-xs text-muted-foreground">
                      {#if p.mariage.date || p.mariage.lieu}Mariage : {[p.mariage.date, p.mariage.lieu].filter(Boolean).join(', ')}{/if}
                      {#if p.divorce.date || p.divorce.lieu} · Divorce : {[p.divorce.date, p.divorce.lieu].filter(Boolean).join(', ')}{/if}
                    </p>
                  {/if}
                  {#if g.type === 'frere' && p.parents_possibles?.length}
                    <div class="flex flex-wrap gap-1" role="group" aria-label={'Parent commun avec ' + p.nom}>
                      {#each p.parents_possibles as q}
                        <Button variant="outline" size="sm" class="h-9" disabled={attente || lectureSeule}
                                onclick={() => geste(() => api.post(`/api/personnes/${poignee}/demi`, { frere: p.poignee, parent: q.poignee }))}>
                          Demi-{p.genre === 'femme' ? 'sœur' : 'frère'} par {q.nom}
                        </Button>
                      {/each}
                    </div>
                  {/if}
                  {#if aRetirer && aRetirer.autre === p.poignee && aRetirer.type === g.type}
                    <div class="flex flex-wrap items-center gap-2 rounded-lg bg-secondary px-3 py-2" role="group" aria-label="Confirmer le retrait">
                      <span class="text-sm">Retirer {p.nom} des {g.titre.toLowerCase()} ?</span>
                      <Button variant="destructive" disabled={attente} onclick={retirer}>Retirer</Button>
                      <Button variant="outline" onclick={() => (aRetirer = null)}>Garder</Button>
                    </div>
                  {/if}
                  {#if couple && couple.famille === p.famille && g.type === 'conjoint'}
                    <form class="flex min-w-0 flex-col gap-3 rounded-lg bg-secondary/50 p-3" onsubmit={enregistrerCouple}>
                      <div class="grid min-w-0 gap-3 sm:grid-cols-2">
                        <ChampDate label="Mariage" bind:value={couple.mariage.date} erreur={erreurs.mariage} />
                        <Champ label="Lieu du mariage"><input type="text" bind:value={couple.mariage.lieu} class={classe} list="lieux-couple" /></Champ>
                        <ChampDate label="Divorce" bind:value={couple.divorce.date} erreur={erreurs.divorce} />
                        <Champ label="Lieu du divorce"><input type="text" bind:value={couple.divorce.lieu} class={classe} list="lieux-couple" /></Champ>
                      </div>
                      <datalist id="lieux-couple">{#each lieux as l}<option value={l}></option>{/each}</datalist>
                      <p class="text-xs text-muted-foreground">Vider une date et son lieu retire l'événement.</p>
                      <div class="flex flex-wrap gap-2">
                        <Button type="submit" disabled={attente}>{attente ? 'Écriture…' : 'Enregistrer'}</Button>
                        <Button type="button" variant="outline" onclick={() => (couple = null)}>Fermer</Button>
                      </div>
                    </form>
                  {/if}
                </li>
              {/each}
            </ul>
          {/if}
          {#if ajout === g.type}
            <AjoutLien {poignee} type={g.type} titre={titresAjout[g.type]} {lieux}
                       onfait={(r) => { apres(r); ajout = '' }} onfermer={() => (ajout = '')} />
          {/if}
        </div>
      {/each}
    </section>
  </div>

  <!-- Suppression -->
  <section class="mt-4 flex min-w-0 flex-col gap-3 rounded-2xl border border-destructive/30 p-4 md:p-5" aria-labelledby="titre-supprimer">
    <h2 id="titre-supprimer" class="text-lg font-semibold">Supprimer la personne</h2>
    {#if !suppression}
      <p class="text-sm text-muted-foreground">Retire la personne de l'arbre avec ses liens. Le geste s'annule depuis le bandeau ou le journal (Réglages).</p>
      <div><Button variant="destructive" disabled={lectureSeule} onclick={ouvrirSuppression}>Supprimer…</Button></div>
    {:else}
      <form class="flex min-w-0 flex-col gap-3" onsubmit={supprimer}>
        <p class="text-sm">
          Partent avec {suppression.nom} : {suppression.liens} lien{suppression.liens > 1 ? 's' : ''} dans l'arbre
          {#if Object.keys(suppression.liens_maison).length}, et son lien avec {Object.keys(suppression.liens_maison).join(', ')}
            (carnet et Sillage ne la verront plus ; un Annuler la rend){/if}.
        </p>
        <Champ label={`Pour confirmer, tape « ${suppression.nom} »`} erreur={erreurs.confirmation}>
          <input type="text" bind:value={suppression.texte} autocomplete="off" class={classe} />
        </Champ>
        <div class="flex flex-wrap gap-2">
          <Button type="submit" variant="destructive" disabled={attente || !suppression.texte.trim()}>Supprimer</Button>
          <Button type="button" variant="outline" onclick={() => (suppression = null)}>Garder</Button>
        </div>
      </form>
    {/if}
  </section>
{/if}
