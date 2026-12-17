<script>
  // Navigation commune aux applis (0.2.0) : rail à gauche sur PC, barre d'icônes collée en bas sur iPhone.
  // Les entrées attendues dans une appli : son écran de travail ou « À traiter » en tuiles,
  // « Connexion » (une tuile par service extérieur) et « Réglages » (ce qui n'est pas un service,
  // la version, la déconnexion). Voir docs/format.md.
  import { onMount } from 'svelte'
  import { fly } from 'svelte/transition'
  import GitFork from '@lucide/svelte/icons/git-fork'
  import Users from '@lucide/svelte/icons/users'
  import TreeDeciduous from '@lucide/svelte/icons/tree-deciduous'
  import Inbox from '@lucide/svelte/icons/inbox'
  import Undo2 from '@lucide/svelte/icons/undo-2'
  import Network from '@lucide/svelte/icons/network'
  import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal'
  import { api } from '$lib/api.js'
  import Connexion from './pages/Connexion.svelte'
  import Bascule from './pages/Bascule.svelte'
  import Personnes from './pages/Personnes.svelte'
  import Fiche from './pages/Fiche.svelte'
  import ATraiter from './pages/ATraiter.svelte'
  import Arbre from './pages/Arbre.svelte'
  import { Button } from '$lib/components/ui/button/index.js'
  import { dernier, annuler, fermer } from '$lib/gestes.svelte.js'
  import { peutQuitter } from '$lib/brouillon.svelte.js'
  import Services from '$lib/services/Services.svelte'   // 0.10.0 : écran commun (contrat 3)
  import Reglages from './pages/Reglages.svelte'

  const onglets = [
    { page: 'arbre', nom: 'Arbre', icone: TreeDeciduous },
    { page: 'personnes', nom: 'Personnes', icone: Users },
    { page: 'a-traiter', nom: 'À traiter', icone: Inbox },
    { page: 'bascule', nom: 'Bascule', icone: GitFork },
    { page: 'connexion', nom: 'Connexion', icone: Network },
    { page: 'reglages', nom: 'Réglages', icone: SlidersHorizontal },
  ]

  let connecte = $state(null) // null : on ne sait pas encore
  let session = $state({ version: '', lecture_seule: false, origine_lecture_seule: '' })
  let page = $state(lirePage())
  let fiche = $state(lireFiche())
  // L'onglet allumé : la fiche d'une personne est sous « Personnes »
  const onglet = $derived(page === 'fiche' ? 'personnes' : page)

  // 0.8.0 (contrat 4) : ce qui suit « ? » (« #/a-traiter?tuile=doublons », venu de l'Anneau) n'est pas la page
  function route() { return location.hash.replace('#/', '').split('?')[0] }

  function lirePage() {
    const p = route()
    if (p.startsWith('personne/')) return 'fiche'
    if (p.startsWith('arbre/')) return 'arbre'
    return onglets.some((o) => o.page === p) ? p : 'arbre'
  }

  function lireFiche() {
    const p = route()
    if (p.startsWith('personne/')) return decodeURIComponent(p.slice('personne/'.length))
    if (p.startsWith('arbre/')) return decodeURIComponent(p.slice('arbre/'.length))
    return ''
  }

  // 0.9.0 : une fiche avec des changements non enregistrés demande confirmation avant d'être quittée ; « Non » remet
  // l'adresse d'avant sans recharger l'écran (replaceState ne relance pas hashchange).
  let adresse = location.hash
  function naviguer() {
    if (!peutQuitter()) {
      history.replaceState(null, '', adresse)
      return
    }
    adresse = location.hash
    page = lirePage()
    fiche = lireFiche()
  }

  async function verifier() {
    try {
      const s = await api.get('/api/session')
      session = s
      connecte = s.connecte
    } catch {
      connecte = false
    }
  }

  async function deconnecter() {
    try { await api.post('/api/deconnexion') } catch { /* déjà déconnecté */ }
    connecte = false
  }

  onMount(verifier)
</script>

<svelte:window onhashchange={naviguer} />

{#if connecte === false}
  <Connexion onconnecte={verifier} />
{:else if connecte}
  <div class="md:pl-52">
    <!-- iPhone : barre d'onglets collée au bord bas (22/11/2026), icônes seules (le nom de la section est le titre de l'écran).
         PC : rail à gauche, avec les noms. Mêmes entrées, même ordre. -->
    <nav
      aria-label="Sections"
      class="fixed inset-x-0 bottom-0 z-20 flex items-center justify-around gap-1 border-t bg-card/95 px-2 pt-1.5 pb-[calc(0.375rem+env(safe-area-inset-bottom))] backdrop-blur-md
             md:inset-y-0 md:left-0 md:right-auto md:justify-start md:w-52 md:translate-x-0 md:flex-col md:items-stretch md:gap-1 md:rounded-none md:border-0 md:border-r md:bg-transparent md:p-4 md:shadow-none md:backdrop-blur-none"
    >
      <span class="mb-4 hidden px-2 text-xl font-light tracking-tight md:block">Racines</span>
      {#each onglets as o}
        {@const Icone = o.icone}
        <a
          href={'#/' + o.page}
          aria-label={o.nom}
          aria-current={onglet === o.page ? 'page' : undefined}
          class="flex h-11 items-center gap-2 rounded-full px-4 text-sm font-medium text-muted-foreground transition-colors
                 hover:text-foreground aria-[current=page]:bg-foreground aria-[current=page]:text-background
                 md:h-10 md:rounded-lg md:px-3 md:aria-[current=page]:bg-secondary md:aria-[current=page]:text-foreground"
        >
          <Icone class="size-[1.15rem]" aria-hidden="true" />
          <span class="sr-only md:not-sr-only">{o.nom}</span>
        </a>
      {/each}
    </nav>

    <main
      class="mx-auto max-w-5xl px-[max(1rem,env(safe-area-inset-left))] pt-[calc(1.25rem+env(safe-area-inset-top))] pb-[calc(6rem+env(safe-area-inset-bottom))] md:px-8 md:pt-8 md:pb-10"
    >
      {#if session.lecture_seule}
        <p class="mb-4 rounded-xl border border-primary/50 px-4 py-2 text-sm" role="status">
          Mode lecture seule : l'appli lit tout mais n'écrit nulle part
          ({session.origine_lecture_seule === 'appli' ? 'RACINES_LECTURE_SEULE' : 'MAISON_LECTURE_SEULE'}).
        </p>
      {/if}
      {#key page + fiche}
        <div in:fly={{ y: 6, duration: 180 }}>
          {#if page === 'connexion'}
            <Services etiquette="Racines" lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else if page === 'reglages'}
            <Reglages {session} {deconnecter} />
          {:else if page === 'arbre'}
            <Arbre poignee={fiche} lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else if page === 'a-traiter'}
            <ATraiter lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else if page === 'bascule'}
            <Bascule ondeconnecte={() => (connecte = false)} />
          {:else if page === 'fiche'}
            <Fiche poignee={fiche} lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else}
            <Personnes lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {/if}
        </div>
      {/key}
    </main>

    <!-- Tranche 2 : bandeau « Annuler » quelques secondes après chaque geste (le journal est dans Réglages) -->
    {#if dernier.geste || dernier.message}
      <div
        class="fixed inset-x-3 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-30 mx-auto flex max-w-xl items-center gap-3 rounded-xl border bg-card px-4 py-2 shadow-lg md:bottom-6 md:left-56"
        role="status"
      >
        <span class="min-w-0 flex-1 truncate text-sm">{dernier.geste ? dernier.libelle : dernier.message}</span>
        {#if dernier.geste}
          <Button variant="outline" class="h-10" onclick={() => annuler().catch(() => {})}><Undo2 aria-hidden="true" /> Annuler</Button>
        {/if}
        <Button variant="ghost" class="h-10" onclick={fermer} aria-label="Fermer">×</Button>
      </div>
    {/if}
  </div>
{/if}
