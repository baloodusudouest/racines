<script>
  // À traiter (0.4.0, refait en 0.11.0 : tuiles du socle) : ce qui reste à régler dans l'arbre, relu en direct dans Gramps — une
  // ligne disparaît dès qu'elle est réglée. Une tuile par type de chose à faire, avec son nombre ; une tuile à 0 ne s'affiche
  // pas ; tout à 0 : « Rien à traiter. », sans bouton. Toucher une tuile ouvre sa liste dessous (une seule à la fois).
  // L'Anneau ouvre cet écran sur une tuile par « #/a-traiter?tuile=<id> » (AllerALaTuile) : l'id de la tuile est celui du
  // contrat 4. Noms à séparer (prénom et nom collés, venus de l'ancien Treemich) et liens suggérés
  // (« … est-il aussi l'enfant de … ? »). Chaque geste s'annule depuis le bandeau ; « Laisser ainsi » / « Non »
  // écartent la ligne pour de bon. 0.5.0 : doublons. 0.7.0 (tranche 4) : incohérences, visages Immich et contacts carnet
  // hors de l'arbre (ajouter puis relier sur place, ou relier à une fiche), dates différentes de carnet.
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Attente from '$lib/components/Attente.svelte'
  import Vide from '$lib/components/Vide.svelte'
  import AjoutLien from '$lib/components/AjoutLien.svelte'
  import ChoisirPersonne from '$lib/components/ChoisirPersonne.svelte'
  import AllerALaTuile from '$lib/services/AllerALaTuile.svelte'   // 0.8.0 (contrat 4) : « ?tuile=<id> »
  import { dernier, montrer } from '$lib/gestes.svelte.js'

  let { ondeconnecte, lectureSeule = false, onmaj = () => {} } = $props()

  let donnees = $state(null)
  let erreur = $state('')
  let message = $state('')
  let enCours = $state('')          // clé de la ligne en cours d'écriture
  let saisies = $state({})          // clé → { prenoms, nom_famille }
  let ouvert = $state('')           // id de la tuile dont la liste est ouverte

  // Les tuiles, dans l'ordre de l'Anneau (contrat 4) : [id, nom]
  const TUILES = [['noms', 'Noms à séparer'], ['genres', 'Genre manquant'], ['liens', 'Liens suggérés'], ['doublons', 'Doublons probables'],
                  ['incoherences', 'Incohérences'], ['desaccords', 'Dates différentes de carnet'],
                  ['visages', "Visages hors de l'arbre"], ['contacts', "Contacts hors de l'arbre"], ['donnees', 'Dossier de données']]
  const tuiles = $derived(donnees ? TUILES.filter(([id]) => (donnees[id]?.length ?? 0) > 0) : [])

  // La liste ouverte : celle de l'adresse (« ?tuile=… » venu de l'Anneau) la première fois, puis celle qu'on a touchée ;
  // si elle est vide (réglée), la première qui reste.
  let adresseLue = false
  function choisirTuile() {
    if (!adresseLue) {
      adresseLue = true
      const h = location.hash, i = h.indexOf('?')
      const voulue = i < 0 ? '' : new URLSearchParams(h.slice(i + 1)).get('tuile') || ''
      if (voulue && (donnees[voulue]?.length ?? 0) > 0) { ouvert = voulue; return }
    }
    if (!ouvert || !(donnees[ouvert]?.length > 0)) ouvert = TUILES.find(([id]) => donnees[id]?.length > 0)?.[0] ?? ''
  }

  async function lire() {
    erreur = ''
    try {
      donnees = await api.get('/api/a-traiter')
      onmaj(TUILES.reduce((n, [id]) => n + (donnees[id]?.length ?? 0), 0))
      choisirTuile()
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
  // 0.12.0 : même geste que la fiche (PUT identité) ; 0 femme, 1 homme (valeurs de Gramps). Rien n'est deviné.
  const GENRES = [[0, 'Femme'], [1, 'Homme']]
  const poserGenre = (x, genre) => agir(x.cle, () => api.put('/api/personnes/' + x.poignee, { genre }))
  const dates = (x) => [x.naissance && 'naissance ' + x.naissance, x.deces && 'décès ' + x.deces].filter(Boolean).join(' · ')
  const ecarter = (cle) => agir(cle, () => api.post('/api/suggestions/ecarter', { cle }))
  // 0.5.0 : doublons — garder la plus complète (proposée), ou l'autre ; fusion confirmée, annulable
  let inverses = $state({})         // clé → true : garder l'autre fiche
  let aConfirmer = $state('')
  const choix = (d) => (inverses[d.cle] ? { garder: d.retirer, retirer: d.garder, fiches: [d.fiches[1], d.fiches[0]] }
                                         : { garder: d.garder, retirer: d.retirer, fiches: d.fiches })
  let visages = $state({})          // 0.5.1 : clé → question « quel visage Immich garder ? »
  const fusionner = (d, immich = null) => agir(d.cle, async () => {
    const c = choix(d)
    aConfirmer = ''
    const r = await api.post('/api/doublons/fusionner', { garder: c.garder, retirer: c.retirer, immich })
    if (r.choix) visages = { ...visages, [d.cle]: r.choix }
    else { const v = { ...visages }; delete v[d.cle]; visages = v }
    return r
  })
  // ---------------------------------------------------------------- 0.7.0 (tranche 4)
  let cherche = $state('')          // clé de la ligne où l'on cherche une fiche à relier
  let ajoutes = $state({})          // clé → { poignee, nom } : fiche créée, à relier sur place
  let ajoutType = $state({})        // clé → type de lien en cours d'ajout
  let montres = $state({ genres: 20, laisses: 20, visages: 20, contacts: 20 })
  let voirLaisses = $state(false)
  const TYPES = [['parent', '+ parent'], ['enfant', '+ enfant'], ['conjoint', '+ conjoint'], ['frere', '+ frère ou sœur']]

  async function ajouter(cle, appel) {
    enCours = cle
    message = ''
    try {
      const r = await appel()
      montrer(r)
      if (r.carnet) message = r.carnet
      ajoutes = { ...ajoutes, [cle]: { poignee: r.poignee, nom: r.fiche?.nom || '' } }
    } catch (err) {
      message = err.message
    } finally {
      enCours = ''
    }
  }
  const fini = async (cle) => { const a = { ...ajoutes }; delete a[cle]; ajoutes = a; await lire() }
  const ajouterVisage = (v) => ajouter(v.cle, () => api.post('/api/immich/ajouter', { immich: v.immich, nom: v.nom, naissance: v.naissance }))
  const ajouterContact = (c) => ajouter(c.cle, () => api.post('/api/carnet/ajouter', { uid: c.uid }))
  const relierVisage = (v, p) => agir(v.cle, async () => { cherche = ''; return api.post('/api/immich/relier', { immich: v.immich, poignee: p.poignee }) })
  const relierContact = (c, p) => agir(c.cle, async () => { cherche = ''; return api.post('/api/carnet/relier', { uid: c.uid, poignee: p.poignee }) })
  const trancher = (d, garder) => agir(d.cle, () => api.post('/api/carnet/trancher', { cle: d.cle, garder }))
  const CHAMPS = { naissance: 'Naissance', deces: 'Décès' }

  const relier = (s) => agir(s.cle, () => api.post('/api/suggestions/accepter', { enfant: s.enfant, depuis: s.depuis, vers: s.vers }))

  const classe = 'h-(--hauteur-bouton) min-w-0 rounded-lg border border-input bg-transparent px-3 text-courant outline-none focus:border-ring'
</script>

{#snippet ligneGenre(x, peutLaisser)}
  <li class="flex min-w-0 flex-col gap-3 rounded-2xl border bg-card p-4 sm:flex-row sm:items-center sm:justify-between">
    <div class="min-w-0">
      <a href={'#/personne/' + x.poignee} class="break-words font-medium hover:underline">{x.nom}</a>
      {#if dates(x)}<p class="break-words text-secondaire text-muted-foreground">{dates(x)}</p>{/if}
    </div>
    <div class="flex shrink-0 flex-wrap items-start gap-2" role="group" aria-label={'Genre de ' + x.nom}>
      {#each GENRES as [code, libelle]}
        <Button variant="outline" class="min-w-24" disabled={enCours !== ''} attente={lectureSeule}
                pourquoi="Lecture seule : rien n'est écrit dans Gramps." onclick={() => poserGenre(x, code)}>{libelle}</Button>
      {/each}
      {#if peutLaisser}
        <Button variant="outline" disabled={enCours !== ''} onclick={() => ecarter(x.cle)}>Je ne sais pas</Button>
      {/if}
    </div>
  </li>
{/snippet}

<AllerALaTuile pret={donnees !== null} />

<header class="mb-5">
  <h1 class="titre">À traiter</h1>
</header>

{#if erreur}
  <Vide titre="L'arbre n'a pas pu être lu dans Gramps Web." texte={erreur} action={{ libelle: 'Réessayer', onclick: lire }} />
{:else if !donnees}
  <Attente forme="liste" nombre={5} libelle="Lecture de l'arbre…" />
{:else if tuiles.length === 0}
  <Vide titre="Rien à traiter." ton="calme" />
  {#if message}<p class="mt-4 rounded-xl border border-destructive/50 px-4 py-2 text-secondaire" role="alert">{message}</p>{/if}
{:else}
  <div class="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
    {#each tuiles as [id, nom] (id)}
      <!-- pas de lien « #noms » : le hachage sert à la navigation de l'appli ; l'id est celui du contrat 4 (AllerALaTuile) -->
      <Button {id} variant={ouvert === id ? 'default' : 'outline'} aria-pressed={ouvert === id} class="h-auto min-h-20 min-w-0 flex-col items-start justify-between gap-1 whitespace-normal px-4 py-3 text-left"
              onclick={() => (ouvert = id)}>
        <span class="text-petit uppercase tracking-wider">{nom}</span>
        <span class="chiffre text-grand">{donnees[id].length}</span>
      </Button>
    {/each}
  </div>
  {#each Object.entries(donnees.erreurs || {}) as [quoi, texte]}
    <p class="mb-3 rounded-xl border px-4 py-2 text-secondaire text-muted-foreground" role="status">
      {quoi === 'carnet' ? 'Contacts et dates de carnet' : 'Visages Immich'} : {texte}</p>
  {/each}

  {#if message}<p class="mb-4 rounded-xl border border-destructive/50 px-4 py-2 text-secondaire" role="alert">{message}</p>{/if}

  {#if ouvert === 'noms'}
    <section id="liste-noms" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-noms">
      <div>
        <h2 id="titre-noms" class="text-intertitre font-semibold">Noms à séparer</h2>
        <p class="text-secondaire text-muted-foreground">Prénom et nom de famille collés (le nom n'est pas en MAJUSCULES). Coupe proposée : le dernier mot devient le nom ; corrige si besoin.</p>
      </div>
      <ul class="flex flex-col gap-2">
        {#each donnees.noms as n (n.cle)}
          <li class="flex min-w-0 flex-col gap-3 rounded-2xl border bg-card p-4">
            <a href={'#/personne/' + n.poignee} class="min-w-0 break-words font-medium hover:underline">{n.nom}</a>
            <div class="grid min-w-0 gap-3 sm:grid-cols-2">
              <label class="flex min-w-0 flex-col gap-1.5 text-secondaire">Prénoms
                <input type="text" bind:value={saisies[n.cle].prenoms} class={classe} autocomplete="off" />
              </label>
              <label class="flex min-w-0 flex-col gap-1.5 text-secondaire">Nom
                <input type="text" bind:value={saisies[n.cle].nom_famille} class={classe} autocomplete="off" />
              </label>
            </div>
            <div class="flex flex-wrap gap-2">
              <Button variant="outline"  disabled={enCours === n.cle || lectureSeule} onclick={() => separer(n)}>Enregistrer</Button>
              <Button variant="ghost"  disabled={enCours === n.cle} onclick={() => ecarter(n.cle)}>Laisser ainsi</Button>
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if ouvert === 'genres'}
    <section id="liste-genres" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-genres">
      <div>
        <h2 id="titre-genres" class="text-intertitre font-semibold">Genre manquant</h2>
        <p class="text-secondaire text-muted-foreground">Choisis le genre : il est écrit dans l'arbre tout de suite, et la personne sort de la liste. « Je ne sais pas » la range à part, sans rien écrire dans l'arbre. Rien n'est deviné d'après le prénom.</p>
      </div>
      <ul class="flex flex-col gap-2">
        {#each donnees.genres.slice(0, montres.genres) as x (x.cle)}
          {@render ligneGenre(x, true)}
        {/each}
      </ul>
      {#if donnees.genres.length > montres.genres}
        <div><Button variant="ghost" onclick={() => (montres = { ...montres, genres: montres.genres + 20 })}>Voir 20 de plus ({donnees.genres.length - montres.genres} restants)</Button></div>
      {/if}
    </section>
  {/if}

  {#if ouvert === 'doublons'}
    <section id="liste-doublons" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-doublons">
      <div>
        <h2 id="titre-doublons" class="text-intertitre font-semibold">Doublons probables</h2>
        <p class="text-secondaire text-muted-foreground">Même nom ou même visage Immich. « Fusionner » garde la fiche marquée et lui ajoute ce que l'autre sait en plus : liens, dates, lien Immich, et l'identifiant que carnet connaît (annulable). « Personnes différentes » : la paire ne revient plus.</p>
      </div>
      <ul class="flex flex-col gap-2">
        {#each donnees.doublons as d (d.cle)}
          {@const c = choix(d)}
          <li class="flex min-w-0 flex-col gap-3 rounded-2xl border bg-card p-4">
            <p class="text-secondaire text-muted-foreground">{d.pourquoi}</p>
            <div class="grid min-w-0 gap-2 sm:grid-cols-2">
              {#each c.fiches as x, i}
                <div class={'flex min-w-0 flex-col gap-1 rounded-xl border p-3 ' + (i === 0 ? 'border-primary/60' : '')}>
                  <span class="etiquette">{i === 0 ? 'Gardée' : 'Fusionnée dans l\'autre'}</span>
                  <a href={'#/personne/' + x.poignee} class="break-words font-medium hover:underline">{x.nom}</a>
                  <span class="text-secondaire text-muted-foreground">
                    {[x.naissance && 'naissance ' + x.naissance, x.lieu_naissance, x.deces && 'décès ' + x.deces].filter(Boolean).join(' · ') || 'aucune date'}
                  </span>
                  <span class="text-secondaire text-muted-foreground">
                    {x.liens} lien{x.liens > 1 ? 's' : ''} de famille{x.liens_maison.length ? ' · relié à ' + x.liens_maison.join(', ') : ''}
                  </span>
                </div>
              {/each}
            </div>
            {#if visages[d.cle]}
              <div class="flex min-w-0 flex-col gap-2 rounded-lg bg-secondary px-3 py-3" role="group" aria-label="Choisir le visage Immich">
                <p class="text-secondaire">{visages[d.cle].question}</p>
                <div class="grid min-w-0 gap-2 sm:grid-cols-2">
                  {#each visages[d.cle].options as o}
                    <Button variant="outline" class="h-auto min-h-14 min-w-0 justify-start gap-3 whitespace-normal px-3 py-2 text-left"
                            disabled={enCours === d.cle || lectureSeule} onclick={() => fusionner(d, o.valeur)}>
                      <img src={'/api/immich/vignette/' + o.immich} alt="" class="size-12 shrink-0 rounded-full bg-muted object-cover"
                           onerror={(e) => (e.currentTarget.style.visibility = 'hidden')} />
                      <span class="min-w-0 break-words text-secondaire">{o.libelle}</span>
                    </Button>
                  {/each}
                </div>
                <div><Button variant="ghost"  onclick={() => { const v = { ...visages }; delete v[d.cle]; visages = v }}>Attendre</Button></div>
              </div>
            {:else if aConfirmer === d.cle}
              <div class="flex flex-wrap items-center gap-2 rounded-lg bg-secondary px-3 py-2" role="group" aria-label="Confirmer la fusion">
                <span class="text-secondaire">Fusionner dans {c.fiches[0].nom} ?</span>
                <Button disabled={enCours === d.cle || lectureSeule} onclick={() => fusionner(d)}>Fusionner</Button>
                <Button variant="outline" onclick={() => (aConfirmer = '')}>Attendre</Button>
              </div>
            {:else}
              <div class="flex flex-wrap items-center gap-2">
                <Button variant="outline"  disabled={enCours === d.cle || lectureSeule} onclick={() => (aConfirmer = d.cle)}>Fusionner…</Button>
                <Button variant="ghost"  disabled={enCours === d.cle} onclick={() => ecarter(d.cle)}>Personnes différentes</Button>
                <Button variant="ghost"  onclick={() => (inverses[d.cle] = !inverses[d.cle])}>Garder plutôt l'autre</Button>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if ouvert === 'liens'}
    <section id="liste-liens" class="flex min-w-0 flex-col gap-3" aria-labelledby="titre-liens">
      <div>
        <h2 id="titre-liens" class="text-intertitre font-semibold">Liens suggérés</h2>
        <p class="text-secondaire text-muted-foreground">« Oui, relier » fait entrer la personne dans la famille proposée (annulable). Demi-frère ou demi-sœur : « Non », puis « + parent » sur sa fiche pour le seul parent commun.</p>
      </div>
      <ul class="flex flex-col gap-2">
        {#each donnees.liens as s (s.cle)}
          <li class="flex min-w-0 flex-col gap-2 rounded-2xl border bg-card p-4">
            <p class="break-words">{s.texte}</p>
            <p class="break-words text-secondaire text-muted-foreground">{s.detail}</p>
            <div class="flex flex-wrap items-center gap-2">
              <Button variant="outline"  disabled={enCours === s.cle || lectureSeule} onclick={() => relier(s)}>Oui, relier</Button>
              <Button variant="ghost"  disabled={enCours === s.cle} onclick={() => ecarter(s.cle)}>Non</Button>
              <a href={'#/personne/' + s.enfant} class="text-secondaire text-muted-foreground hover:text-foreground">Voir la fiche</a>
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
  {#if ouvert === 'incoherences'}
    <section id="liste-incoherences" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-incoherences">
      <div>
        <h2 id="titre-incoherences" class="text-intertitre font-semibold">Incohérences</h2>
        <p class="text-secondaire text-muted-foreground">Dates qui ne vont pas ensemble. Corrige sur la fiche, ou « Normal ainsi » (la ligne revient si une date change).</p>
      </div>
      <ul class="flex flex-col gap-2">
        {#each donnees.incoherences as x (x.cle)}
          <li class="flex min-w-0 flex-col gap-2 rounded-2xl border bg-card p-4">
            <a href={'#/personne/' + x.poignee} class="break-words font-medium hover:underline">{x.nom}</a>
            <p class="break-words text-secondaire">{x.texte}</p>
            <div class="flex flex-wrap gap-2">
              <Button variant="outline"  href={'#/personne/' + x.poignee}>Voir la fiche</Button>
              <Button variant="ghost"  disabled={enCours === x.cle} onclick={() => ecarter(x.cle)}>Normal ainsi</Button>
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if ouvert === 'desaccords'}
    <section id="liste-desaccords" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-desaccords">
      <div>
        <h2 id="titre-desaccords" class="text-intertitre font-semibold">Dates différentes de carnet</h2>
        <p class="text-secondaire text-muted-foreground">Le contact de carnet (iCloud) et la fiche de l'arbre ne disent pas la même date. Celle que tu gardes est écrite de l'autre côté : dans l'arbre, Annuler la défait ; dans carnet (iCloud), non.</p>
      </div>
      <ul class="flex flex-col gap-2">
        {#each donnees.desaccords as d (d.cle)}
          <li class="flex min-w-0 flex-col gap-2 rounded-2xl border bg-card p-4">
            <a href={'#/personne/' + d.poignee} class="break-words font-medium hover:underline">{d.nom} · {CHAMPS[d.champ]}</a>
            <p class="text-secondaire">carnet : <strong>{d.carnet}</strong> · arbre : <strong>{d.arbre}</strong></p>
            <div class="flex flex-wrap gap-2">
              <Button variant="outline" class="h-auto min-h-(--hauteur-bouton) whitespace-normal" disabled={enCours === d.cle || lectureSeule} onclick={() => trancher(d, 'carnet')}>Garder carnet ({d.vers_arbre})</Button>
              <Button variant="outline" class="h-auto min-h-(--hauteur-bouton) whitespace-normal" disabled={enCours === d.cle || lectureSeule || !d.vers_carnet} onclick={() => trancher(d, 'arbre')}>Garder l'arbre{d.vers_carnet ? '' : ` (${d.pourquoi})`}</Button>
              <Button variant="ghost"  disabled={enCours === d.cle} onclick={() => ecarter(d.cle)}>Laisser</Button>
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if ouvert === 'donnees'}
    <section id="liste-donnees" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-donnees">
      <h2 id="titre-donnees" class="text-intertitre font-semibold">Dossier de données</h2>
      {#each donnees.donnees as x (x.cle)}<p class="break-words text-courant" role="alert">{x.texte}</p>{/each}
      <p class="text-secondaire text-muted-foreground">Rien à régler ici : la tuile disparaît d'elle-même à l'essai suivant, quand le dossier accepte de nouveau l'écriture.</p>
    </section>
  {/if}

  {#each [['visages', 'Visages Immich hors de l\'arbre', 'Personnes nommées dans Immich qu\'aucune fiche ne relie.'], ['contacts', 'Contacts carnet hors de l\'arbre', 'Proches ou contacts reliés à Immich, sans lien vers une fiche. « Ajouter » crée la fiche et carnet y relie le contact.']] as [sorte, titre, aide]}
    {#if ouvert === sorte}
      <section id={'liste-' + sorte} class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby={'titre-' + sorte}>
        <div>
          <h2 id={'titre-' + sorte} class="text-intertitre font-semibold">{titre}</h2>
          <p class="text-secondaire text-muted-foreground">{aide}</p>
        </div>
        <ul class="flex flex-col gap-2">
          {#each donnees[sorte].slice(0, montres[sorte]) as x (x.cle)}
            <li class="flex min-w-0 flex-col gap-2 rounded-2xl border bg-card p-4">
              <div class="flex min-w-0 items-center gap-3">
                {#if sorte === 'visages'}
                  <img src={'/api/immich/vignette/' + x.immich} alt="" class="size-11 shrink-0 rounded-full bg-muted object-cover"
                       onerror={(e) => (e.currentTarget.style.visibility = 'hidden')} />
                {/if}
                <div class="min-w-0">
                  <p class="break-words font-medium">{x.nom}</p>
                  <p class="text-secondaire text-muted-foreground">
                    {x.naissance || 'naissance inconnue'}{x.lien_perdu ? ' · son lien vers l\'arbre ne mène plus à une fiche' : ''}
                  </p>
                </div>
              </div>
              {#if ajoutes[x.cle]}
                <div class="flex min-w-0 flex-col gap-2 rounded-lg bg-secondary/60 p-3" role="group" aria-label="Relier tout de suite">
                  <p class="text-secondaire">Fiche créée. Relier {ajoutes[x.cle].nom} tout de suite :</p>
                  <div class="flex flex-wrap gap-2">
                    {#each TYPES as [type, libelle]}
                      <Button variant="outline"  onclick={() => (ajoutType = { ...ajoutType, [x.cle]: type })}>{libelle}</Button>
                    {/each}
                    <Button variant="ghost"  href={'#/personne/' + ajoutes[x.cle].poignee}>Voir la fiche</Button>
                    <Button variant="ghost"  onclick={() => fini(x.cle)}>Terminé</Button>
                  </div>
                  {#if ajoutType[x.cle]}
                    <AjoutLien poignee={ajoutes[x.cle].poignee} type={ajoutType[x.cle]} titre={TYPES.find((t) => t[0] === ajoutType[x.cle])[1]}
                               onfait={(r) => { montrer(r); ajoutType = { ...ajoutType, [x.cle]: '' } }}
                               onfermer={() => (ajoutType = { ...ajoutType, [x.cle]: '' })} />
                  {/if}
                </div>
              {:else if cherche === x.cle}
                <ChoisirPersonne onchoisir={(p) => (sorte === 'visages' ? relierVisage(x, p) : relierContact(x, p))} onfermer={() => (cherche = '')} />
              {:else}
                <div class="flex flex-wrap gap-2">
                  {#if x.suggestion}
                    <Button variant="outline" class="h-auto min-h-(--hauteur-bouton) whitespace-normal" disabled={enCours === x.cle || lectureSeule}
                            onclick={() => relierContact(x, x.suggestion)}>Relier à {x.suggestion.nom} (même visage)</Button>
                  {:else}
                    <Button variant="outline"  disabled={enCours === x.cle || lectureSeule}
                            onclick={() => (sorte === 'visages' ? ajouterVisage(x) : ajouterContact(x))}>Ajouter à l'arbre</Button>
                  {/if}
                  <Button variant="outline"  disabled={enCours === x.cle || lectureSeule} onclick={() => (cherche = x.cle)}>Relier à une fiche…</Button>
                  <Button variant="ghost"  disabled={enCours === x.cle} onclick={() => ecarter(x.cle)}>Pas dans l'arbre</Button>
                </div>
              {/if}
            </li>
          {/each}
        </ul>
        {#if donnees[sorte].length > montres[sorte]}
          <div><Button variant="ghost"  onclick={() => (montres = { ...montres, [sorte]: montres[sorte] + 20 })}>Voir 20 de plus ({donnees[sorte].length - montres[sorte]} restants)</Button></div>
        {/if}
      </section>
    {/if}
  {/each}
{/if}

<!-- 0.12.0 : les personnes rangées par « Je ne sais pas » : sous la liste « Genre manquant », ou seules quand elle est vide -->
{#if !erreur && donnees?.genres_laisses?.length && (ouvert === 'genres' || !donnees.genres.length)}
  <div class="mt-4 flex min-w-0 flex-col items-start gap-3">
    <Button variant="link" class="h-auto min-h-(--hauteur-bouton) whitespace-normal px-0 text-left text-muted-foreground"
            aria-expanded={voirLaisses} onclick={() => (voirLaisses = !voirLaisses)}>
      {voirLaisses ? 'Masquer' : 'Voir'} {donnees.genres_laisses.length > 1 ? `les ${donnees.genres_laisses.length} laissées` : 'la personne laissée'} en inconnu
    </Button>
    {#if voirLaisses}
      <ul class="flex w-full flex-col gap-2" aria-label="Laissées en inconnu">
        {#each donnees.genres_laisses.slice(0, montres.laisses) as x (x.cle)}
          {@render ligneGenre(x, false)}
        {/each}
      </ul>
      {#if donnees.genres_laisses.length > montres.laisses}
        <Button variant="ghost" onclick={() => (montres = { ...montres, laisses: montres.laisses + 20 })}>Voir 20 de plus ({donnees.genres_laisses.length - montres.laisses} restants)</Button>
      {/if}
    {/if}
  </div>
{/if}
