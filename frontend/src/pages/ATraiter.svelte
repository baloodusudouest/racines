<script>
  // À traiter (0.4.0) : ce qui reste à régler dans l'arbre, relu en direct dans Gramps — une ligne disparaît dès
  // qu'elle est réglée. Noms à séparer (prénom et nom collés, venus de Treemich) et liens suggérés
  // (« … est-il aussi l'enfant de … ? »). Chaque geste s'annule depuis le bandeau ; « Laisser ainsi » / « Non »
  // écartent la ligne pour de bon. 0.5.0 : doublons. 0.7.0 (tranche 4) : incohérences, visages Immich et contacts carnet
  // hors de l'arbre (ajouter puis relier sur place, ou relier à une fiche), dates différentes de carnet.
  import Repliable from '$lib/components/Repliable.svelte'
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Attente from '$lib/components/Attente.svelte'
  import Tuile from '$lib/components/Tuile.svelte'
  import Vide from '$lib/components/Vide.svelte'
  import AjoutLien from '$lib/components/AjoutLien.svelte'
  import ChoisirPersonne from '$lib/components/ChoisirPersonne.svelte'
  import AllerALaTuile from '$lib/services/AllerALaTuile.svelte'   // 0.8.0 (contrat 4) : « ?tuile=<id> »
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
  let montres = $state({ visages: 20, contacts: 20 })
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

  const classe = 'h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-base outline-none focus:border-ring'
</script>

<AllerALaTuile pret={donnees !== null} />

<header class="mb-5">
  <p class="etiquette">Racines</p>
  <h1 class="titre">À traiter</h1>
</header>

{#if erreur}
  <Vide titre="L'arbre n'a pas pu être lu dans Gramps Web." texte={erreur} action={{ libelle: 'Réessayer', onclick: lire }} />
{:else if !donnees}
  <Attente forme="liste" nombre={5} libelle="Lecture de l'arbre…" />
{:else if donnees.total === 0}
  <Vide titre="Rien à traiter : l'arbre est propre." ton="calme" />
{:else}
  <div class="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
    <!-- pas de lien « #noms » : le hachage sert à la navigation de l'appli -->
    <button class="block text-left" onclick={() => document.getElementById('noms')?.scrollIntoView({ behavior: 'smooth' })}>
      <Tuile etiquette="Noms à séparer" accent={donnees.noms.length > 0}><p class="chiffre text-4xl">{donnees.noms.length}</p></Tuile>
    </button>
    <button class="block text-left" onclick={() => document.getElementById('liens')?.scrollIntoView({ behavior: 'smooth' })}>
      <Tuile etiquette="Liens suggérés"><p class="chiffre text-4xl">{donnees.liens.length}</p></Tuile>
    </button>
    <button class="block text-left" onclick={() => document.getElementById('doublons')?.scrollIntoView({ behavior: 'smooth' })}>
      <Tuile etiquette="Doublons probables"><p class="chiffre text-4xl">{donnees.doublons.length}</p></Tuile>
    </button>
    {#each [['incoherences', 'Incohérences'], ['desaccords', 'Dates différentes de carnet'], ['visages', 'Visages hors de l\'arbre'], ['contacts', 'Contacts hors de l\'arbre']] as [id, nom]}
      <button class="block text-left" onclick={() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' })}>
        <Tuile etiquette={nom}><p class="chiffre text-4xl">{donnees[id].length}</p></Tuile>
      </button>
    {/each}
  </div>
  {#each Object.entries(donnees.erreurs || {}) as [quoi, texte]}
    <p class="mb-3 rounded-xl border px-4 py-2 text-sm text-muted-foreground" role="status">
      {quoi === 'carnet' ? 'Contacts et dates de carnet' : 'Visages Immich'} : {texte}</p>
  {/each}

  {#if message}<p class="mb-4 rounded-xl border border-destructive/50 px-4 py-2 text-sm" role="alert">{message}</p>{/if}

  {#if donnees.noms.length}
    <section id="noms" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-noms">
      <div>
        <h2 id="titre-noms" class="text-lg font-semibold">Noms à séparer</h2>
        <p class="text-sm text-muted-foreground">Prénom et nom de famille collés (pas en MAJUSCULES dans Treemich). Coupe proposée : le dernier mot devient le nom ; corrige si besoin.</p>
      </div>
      <Repliable titre="Fiches aux noms collés" nombre={donnees.noms.length}>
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
      </Repliable>
    </section>
  {/if}

  {#if donnees.doublons.length}
    <section id="doublons" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-doublons">
      <div>
        <h2 id="titre-doublons" class="text-lg font-semibold">Doublons probables</h2>
        <p class="text-sm text-muted-foreground">Même nom ou même visage Immich. « Fusionner » garde la fiche marquée et lui ajoute ce que l'autre sait en plus : liens, dates, lien Immich, et l'identifiant que carnet connaît (annulable). « Personnes différentes » : la paire ne revient plus.</p>
      </div>
      <Repliable titre="Doublons à regarder" nombre={donnees.doublons.length}>
      <ul class="flex flex-col gap-2">
        {#each donnees.doublons as d (d.cle)}
          {@const c = choix(d)}
          <li class="flex min-w-0 flex-col gap-3 rounded-2xl border bg-card p-4">
            <p class="text-sm text-muted-foreground">{d.pourquoi}</p>
            <div class="grid min-w-0 gap-2 sm:grid-cols-2">
              {#each c.fiches as x, i}
                <div class={'flex min-w-0 flex-col gap-1 rounded-xl border p-3 ' + (i === 0 ? 'border-primary/60' : '')}>
                  <span class="etiquette">{i === 0 ? 'Gardée' : 'Fusionnée dans l\'autre'}</span>
                  <a href={'#/personne/' + x.poignee} class="break-words font-medium hover:underline">{x.nom}</a>
                  <span class="text-sm text-muted-foreground">
                    {[x.naissance && 'naissance ' + x.naissance, x.lieu_naissance, x.deces && 'décès ' + x.deces].filter(Boolean).join(' · ') || 'aucune date'}
                  </span>
                  <span class="text-sm text-muted-foreground">
                    {x.liens} lien{x.liens > 1 ? 's' : ''} de famille{x.liens_maison.length ? ' · relié à ' + x.liens_maison.join(', ') : ''}
                  </span>
                </div>
              {/each}
            </div>
            {#if visages[d.cle]}
              <div class="flex min-w-0 flex-col gap-2 rounded-lg bg-secondary px-3 py-3" role="group" aria-label="Choisir le visage Immich">
                <p class="text-sm">{visages[d.cle].question}</p>
                <div class="grid min-w-0 gap-2 sm:grid-cols-2">
                  {#each visages[d.cle].options as o}
                    <button class="flex min-h-14 min-w-0 items-center gap-3 rounded-xl border bg-card px-3 py-2 text-left hover:border-ring"
                            disabled={enCours === d.cle || lectureSeule} onclick={() => fusionner(d, o.valeur)}>
                      <img src={'/api/immich/vignette/' + o.immich} alt="" class="size-12 shrink-0 rounded-full bg-muted object-cover"
                           onerror={(e) => (e.currentTarget.style.visibility = 'hidden')} />
                      <span class="min-w-0 break-words text-sm">{o.libelle}</span>
                    </button>
                  {/each}
                </div>
                <div><Button variant="ghost" class="h-10" onclick={() => { const v = { ...visages }; delete v[d.cle]; visages = v }}>Attendre</Button></div>
              </div>
            {:else if aConfirmer === d.cle}
              <div class="flex flex-wrap items-center gap-2 rounded-lg bg-secondary px-3 py-2" role="group" aria-label="Confirmer la fusion">
                <span class="text-sm">Fusionner dans {c.fiches[0].nom} ?</span>
                <Button disabled={enCours === d.cle || lectureSeule} onclick={() => fusionner(d)}>Fusionner</Button>
                <Button variant="outline" onclick={() => (aConfirmer = '')}>Attendre</Button>
              </div>
            {:else}
              <div class="flex flex-wrap items-center gap-2">
                <Button variant="outline" class="h-10" disabled={enCours === d.cle || lectureSeule} onclick={() => (aConfirmer = d.cle)}>Fusionner…</Button>
                <Button variant="ghost" class="h-10" disabled={enCours === d.cle} onclick={() => ecarter(d.cle)}>Personnes différentes</Button>
                <Button variant="ghost" class="h-10" onclick={() => (inverses[d.cle] = !inverses[d.cle])}>Garder plutôt l'autre</Button>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
      </Repliable>
    </section>
  {/if}

  {#if donnees.liens.length}
    <section id="liens" class="flex min-w-0 flex-col gap-3" aria-labelledby="titre-liens">
      <div>
        <h2 id="titre-liens" class="text-lg font-semibold">Liens suggérés</h2>
        <p class="text-sm text-muted-foreground">« Oui, relier » fait entrer la personne dans la famille proposée (annulable). Demi-frère ou demi-sœur : « Non », puis « + parent » sur sa fiche pour le seul parent commun.</p>
      </div>
      <Repliable titre="Liens à confirmer" nombre={donnees.liens.length}>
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
      </Repliable>
    </section>
  {/if}
  {#if donnees.incoherences.length}
    <section id="incoherences" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-incoherences">
      <div>
        <h2 id="titre-incoherences" class="text-lg font-semibold">Incohérences</h2>
        <p class="text-sm text-muted-foreground">Dates qui ne vont pas ensemble. Corrige sur la fiche, ou « Normal ainsi » (la ligne revient si une date change).</p>
      </div>
      <Repliable titre="Fiches incohérentes" nombre={donnees.incoherences.length}>
      <ul class="flex flex-col gap-2">
        {#each donnees.incoherences as x (x.cle)}
          <li class="flex min-w-0 flex-col gap-2 rounded-2xl border bg-card p-4">
            <a href={'#/personne/' + x.poignee} class="break-words font-medium hover:underline">{x.nom}</a>
            <p class="break-words text-sm">{x.texte}</p>
            <div class="flex flex-wrap gap-2">
              <Button variant="outline" class="h-10" href={'#/personne/' + x.poignee}>Voir la fiche</Button>
              <Button variant="ghost" class="h-10" disabled={enCours === x.cle} onclick={() => ecarter(x.cle)}>Normal ainsi</Button>
            </div>
          </li>
        {/each}
      </ul>
      </Repliable>
    </section>
  {/if}

  {#if donnees.desaccords.length}
    <section id="desaccords" class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby="titre-desaccords">
      <div>
        <h2 id="titre-desaccords" class="text-lg font-semibold">Dates différentes de carnet</h2>
        <p class="text-sm text-muted-foreground">Le contact de carnet (iCloud) et la fiche de l'arbre ne disent pas la même date. Celle que tu gardes est écrite de l'autre côté : dans l'arbre, Annuler la défait ; dans carnet (iCloud), non.</p>
      </div>
      <Repliable titre="Dates à départager" nombre={donnees.desaccords.length}>
      <ul class="flex flex-col gap-2">
        {#each donnees.desaccords as d (d.cle)}
          <li class="flex min-w-0 flex-col gap-2 rounded-2xl border bg-card p-4">
            <a href={'#/personne/' + d.poignee} class="break-words font-medium hover:underline">{d.nom} · {CHAMPS[d.champ]}</a>
            <p class="text-sm">carnet : <strong>{d.carnet}</strong> · arbre : <strong>{d.arbre}</strong></p>
            <div class="flex flex-wrap gap-2">
              <Button variant="outline" class="h-auto min-h-10 whitespace-normal" disabled={enCours === d.cle || lectureSeule} onclick={() => trancher(d, 'carnet')}>Garder carnet ({d.vers_arbre})</Button>
              <Button variant="outline" class="h-auto min-h-10 whitespace-normal" disabled={enCours === d.cle || lectureSeule || !d.vers_carnet} onclick={() => trancher(d, 'arbre')}>Garder l'arbre{d.vers_carnet ? '' : ` (${d.pourquoi})`}</Button>
              <Button variant="ghost" class="h-10" disabled={enCours === d.cle} onclick={() => ecarter(d.cle)}>Laisser</Button>
            </div>
          </li>
        {/each}
      </ul>
      </Repliable>
    </section>
  {/if}

  {#each [['visages', 'Visages Immich hors de l\'arbre', 'Personnes nommées dans Immich qu\'aucune fiche ne relie.'], ['contacts', 'Contacts carnet hors de l\'arbre', 'Proches ou contacts reliés à Immich, sans lien vers une fiche. « Ajouter » crée la fiche et carnet y relie le contact.']] as [sorte, titre, aide]}
    {#if donnees[sorte].length}
      <section id={sorte} class="mb-6 flex min-w-0 flex-col gap-3" aria-labelledby={'titre-' + sorte}>
        <div>
          <h2 id={'titre-' + sorte} class="text-lg font-semibold">{titre}</h2>
          <p class="text-sm text-muted-foreground">{aide}</p>
        </div>
        <Repliable titre="Liste" nombre={donnees[sorte].length}>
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
                  <p class="text-sm text-muted-foreground">
                    {x.naissance || 'naissance inconnue'}{x.lien_perdu ? ' · son lien vers l\'arbre ne mène plus à une fiche' : ''}
                  </p>
                </div>
              </div>
              {#if ajoutes[x.cle]}
                <div class="flex min-w-0 flex-col gap-2 rounded-lg bg-secondary/60 p-3" role="group" aria-label="Relier tout de suite">
                  <p class="text-sm">Fiche créée. Relier {ajoutes[x.cle].nom} tout de suite :</p>
                  <div class="flex flex-wrap gap-2">
                    {#each TYPES as [type, libelle]}
                      <Button variant="outline" class="h-10" onclick={() => (ajoutType = { ...ajoutType, [x.cle]: type })}>{libelle}</Button>
                    {/each}
                    <Button variant="ghost" class="h-10" href={'#/personne/' + ajoutes[x.cle].poignee}>Voir la fiche</Button>
                    <Button variant="ghost" class="h-10" onclick={() => fini(x.cle)}>Terminé</Button>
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
                    <Button variant="outline" class="h-auto min-h-10 whitespace-normal" disabled={enCours === x.cle || lectureSeule}
                            onclick={() => relierContact(x, x.suggestion)}>Relier à {x.suggestion.nom} (même visage)</Button>
                  {:else}
                    <Button variant="outline" class="h-10" disabled={enCours === x.cle || lectureSeule}
                            onclick={() => (sorte === 'visages' ? ajouterVisage(x) : ajouterContact(x))}>Ajouter à l'arbre</Button>
                  {/if}
                  <Button variant="outline" class="h-10" disabled={enCours === x.cle || lectureSeule} onclick={() => (cherche = x.cle)}>Relier à une fiche…</Button>
                  <Button variant="ghost" class="h-10" disabled={enCours === x.cle} onclick={() => ecarter(x.cle)}>Pas dans l'arbre</Button>
                </div>
              {/if}
            </li>
          {/each}
        </ul>
        </Repliable>
        {#if donnees[sorte].length > montres[sorte]}
          <div><Button variant="ghost" class="h-10" onclick={() => (montres = { ...montres, [sorte]: montres[sorte] + 20 })}>Voir 20 de plus ({donnees[sorte].length - montres[sorte]} restants)</Button></div>
        {/if}
      </section>
    {/if}
  {/each}
{/if}
