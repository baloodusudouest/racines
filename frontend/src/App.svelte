<script>
  // Navigation commune aux applis (0.2.0, revue en 0.17.0) : rail à gauche sur PC, barre d'icônes collée en bas sur iPhone
  // (lib/components/Rail.svelte). Entrées, dans cet ordre (format.md § 1) : « À traiter » en premier (avec son nombre),
  // les écrans de travail (Arbre, Personnes), puis « Connexion » et « Réglages » en dernier. L'appli s'ouvre sur son écran
  // principal (ECRAN_PRINCIPAL, lib/config.js : l'Arbre) quand l'adresse est vide ; une adresse précise ouvre toujours
  // l'écran demandé. 0.11.0 : l'écran Bascule est retiré ; la version est en bas du rail et ouvre le changelog.
  import { onMount } from 'svelte'
  import { fly } from 'svelte/transition'
  import ListTodo from '@lucide/svelte/icons/list-todo'
  import Users from '@lucide/svelte/icons/users'
  import TreeDeciduous from '@lucide/svelte/icons/tree-deciduous'
  import Undo2 from '@lucide/svelte/icons/undo-2'
  import Network from '@lucide/svelte/icons/network'
  import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal'
  import { api } from '$lib/api.js'
  import paquet from '../package.json'
  import { NOM_APPLI, ICONE_APPLI, ECRAN_PRINCIPAL } from '$lib/config.js'
  import Rail from '$lib/components/Rail.svelte'
  import Changelog from '$lib/components/Changelog.svelte'
  import Connexion from './pages/Connexion.svelte'
  import Personnes from './pages/Personnes.svelte'
  import Fiche from './pages/Fiche.svelte'
  import ATraiter from './pages/ATraiter.svelte'
  import Arbre from './pages/Arbre.svelte'
  import EcranConnexion from './pages/EcranConnexion.svelte'
  import Reglages from './pages/Reglages.svelte'
  import { Button } from '$lib/components/ui/button/index.js'
  import { dernier, annuler, fermer } from '$lib/gestes.svelte.js'
  import { garde, peutQuitter, abandonner, rester, QUESTION_QUITTER } from '$lib/brouillon.svelte.js'

  // Menu : À traiter, puis le travail de l'appli, puis Connexion et Réglages
  const onglets = [
    { page: 'a-traiter', nom: 'À traiter', icone: ListTodo },
    { page: 'arbre', nom: 'Arbre', icone: TreeDeciduous },
    { page: 'personnes', nom: 'Personnes', icone: Users },
    { page: 'connexion', nom: 'Connexion', icone: Network },
    { page: 'reglages', nom: 'Réglages', icone: SlidersHorizontal },
  ]

  let connecte = $state(null) // null : on ne sait pas encore
  let session = $state({ version: '', lecture_seule: false, origine_lecture_seule: '' })
  let page = $state(lirePage())
  let fiche = $state(lireFiche())
  let aTraiter = $state(0)
  let changelog = $state(false)
  let retourFocus = $state(null)
  function ouvrirChangelog() { retourFocus = document.activeElement; changelog = true }

  // L'onglet allumé : la fiche d'une personne est sous « Personnes »
  const onglet = $derived(page === 'fiche' ? 'personnes' : page)
  const entrees = $derived(onglets.map((o) => (o.page === 'a-traiter' && aTraiter > 0 ? { ...o, compteur: aTraiter } : o)))

  // 0.8.0 (contrat 4) : ce qui suit « ? » (« #/a-traiter?tuile=doublons », venu de l'Anneau) n'est pas la page
  function route() { return location.hash.replace(/^#\/?/, '').split('?')[0] }

  function lirePage() {
    const p = route()
    if (!p) return ECRAN_PRINCIPAL
    if (p.startsWith('personne/')) return 'fiche'
    if (p.startsWith('arbre/')) return 'arbre'
    if (onglets.some((o) => o.page === p)) return p
    // Adresse inconnue : on la réécrit vers l'écran principal, pour que l'adresse affichée dise vrai (et se partage juste)
    history.replaceState(null, '', '#/' + ECRAN_PRINCIPAL)
    return ECRAN_PRINCIPAL
  }

  function lireFiche() {
    const p = route()
    if (p.startsWith('personne/')) return decodeURIComponent(p.slice('personne/'.length))
    if (p.startsWith('arbre/')) return decodeURIComponent(p.slice('arbre/'.length))
    return ''
  }

  // 0.9.0 : une fiche avec des changements non enregistrés demande avant d'être quittée ; l'adresse d'avant est remise sans
  // recharger l'écran (replaceState ne relance pas hashchange). 0.11.0 : la question est posée dans la page (panneau plus bas).
  let adresse = location.hash
  function naviguer() {
    if (!peutQuitter(location.hash)) {
      history.replaceState(null, '', adresse)
      return
    }
    adresse = location.hash
    page = lirePage()
    fiche = lireFiche()
  }

  function quitter() {
    const vers = abandonner()
    if (vers) location.hash = vers          // relance hashchange : la garde est tombée, on part
  }

  // 0.11.0 : un écran resté ouvert d'avant une mise à jour parle l'ancien langage au serveur (les numéros du Journal ont changé de
  // sens) : si le serveur annonce une autre version que celle de cette interface, on recharge, une seule fois par version.
  function rechargerSiPeriime(version) {
    if (!version || version === paquet.version) return false
    const cle = 'racines-rechargee-' + version
    if (sessionStorage.getItem(cle)) return false
    sessionStorage.setItem(cle, '1')
    location.reload()
    return true
  }

  async function verifier() {
    try {
      const s = await api.get('/api/session')
      if (rechargerSiPeriime(s.version)) return
      session = s
      connecte = s.connecte
      if (connecte) lireATraiter()
    } catch {
      connecte = false
    }
  }

  // Le nombre du rail est celui de l'Anneau : le même calcul (GET /api/maison/a-traiter)
  async function lireATraiter() {
    try { aTraiter = (await api.get('/api/maison/a-traiter')).total ?? 0 } catch { /* le compteur se tait */ }
  }

  async function deconnecter() {
    try { await api.post('/api/deconnexion') } catch { /* déjà déconnecté */ }
    connecte = false
  }

  onMount(() => {
    verifier()
    const id = setInterval(() => {
      if (!connecte) return
      lireATraiter()
      api.get('/api/session').then((s) => rechargerSiPeriime(s.version)).catch(() => {})
    }, 60000)
    return () => clearInterval(id)
  })

  // Un geste écrit (fiche, À traiter…) change ce qui attend : le nombre du rail se relit
  $effect(() => {
    dernier.compteur
    dernier.geste
    if (connecte) lireATraiter()
  })
</script>

<svelte:window onhashchange={naviguer} />

{#if connecte === false}
  <Connexion onconnecte={verifier} />
{:else if connecte}
  <!-- Modale ouverte : tout le reste est inerte (ni focus, ni lecteur d'écran, ni clic derrière le panneau) -->
  <div class="md:pl-52" inert={changelog}>
    <Rail nom={NOM_APPLI} icone={ICONE_APPLI} {entrees} page={onglet} version={session.version} onversion={ouvrirChangelog} />

    <main
      class="mx-auto max-w-5xl px-[max(1rem,env(safe-area-inset-left))] pt-[calc(1.25rem+env(safe-area-inset-top))] pb-[calc(6rem+env(safe-area-inset-bottom))] md:px-8 md:pt-8 md:pb-10"
    >
      {#key page + fiche}
        <div in:fly={{ y: 6, duration: 180 }}>
          {#if page === 'connexion'}
            <EcranConnexion lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else if page === 'reglages'}
            <Reglages {session} {deconnecter} onversion={ouvrirChangelog} />
          {:else if page === 'arbre'}
            <Arbre poignee={fiche} lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else if page === 'a-traiter'}
            <ATraiter lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} onmaj={(n) => (aTraiter = n)} />
          {:else if page === 'fiche'}
            <Fiche poignee={fiche} lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {:else}
            <Personnes lectureSeule={session.lecture_seule} ondeconnecte={() => (connecte = false)} />
          {/if}
        </div>
      {/key}
    </main>

    <!-- Fiche en brouillon : la personne a voulu partir avec des changements non enregistrés -->
    {#if garde.demande}
      <div
        class="fixed inset-x-3 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-40 mx-auto flex max-w-xl flex-wrap items-center gap-3 rounded-xl border bg-card px-4 py-3 shadow-lg md:bottom-6 md:left-56"
        role="alertdialog" aria-label="Changements non enregistrés"
      >
        <span class="min-w-0 flex-1 text-secondaire">{QUESTION_QUITTER}</span>
        <Button variant="outline" onclick={rester}>Rester</Button>
        <Button onclick={quitter}>Abandonner</Button>
      </div>
    {/if}

    <!-- Tranche 2 : bandeau « Annuler » quelques secondes après chaque geste (le Journal est dans Réglages) -->
    {#if dernier.geste || dernier.message}
      <div
        class="fixed inset-x-3 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-30 mx-auto flex max-w-xl items-center gap-3 rounded-xl border bg-card px-4 py-2 shadow-lg md:bottom-6 md:left-56"
        role="status"
      >
        <span class="min-w-0 flex-1 truncate text-secondaire">{dernier.geste ? dernier.libelle : dernier.message}</span>
        {#if dernier.geste && dernier.ligne}
          <Button variant="outline" onclick={() => annuler().catch(() => {})}><Undo2 aria-hidden="true" /> Annuler</Button>
        {/if}
        <Button variant="ghost" onclick={fermer} aria-label="Fermer">×</Button>
      </div>
    {/if}
  </div>
  <Changelog ouvert={changelog} retour={retourFocus} onferme={() => (changelog = false)} />
{/if}
