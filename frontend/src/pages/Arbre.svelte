<script>
  // Arbre (0.6.0, tranche 3) : arbre de travail centré sur une personne. Choix de Julien (13/12/2026) :
  // 2 générations au-dessus, 2 en dessous ; frères et sœurs (demi compris) et conjoints sur la ligne du centre ;
  // vignette Immich dans chaque case ; un toucher recentre, la fiche s'ouvre en un 2e geste ; appui long puis toucher
  // une autre personne pour les relier (type de lien demandé, question « dans quelle famille ? » s'il le faut).
  // Positions : rangs et ordre calculés par le serveur (/api/arbre), placés ici sur une grille ; dessin en SVG.
  import { api } from '$lib/api.js'
  import { Button } from '$lib/components/ui/button/index.js'
  import Attente from '$lib/components/Attente.svelte'
  import Vide from '$lib/components/Vide.svelte'
  import { dernier, montrer } from '$lib/gestes.svelte.js'

  let { poignee = '', ondeconnecte, lectureSeule = false } = $props()

  const L = 176, H = 74, GX = 14, GY = 56, MARGE = 12, R = 20

  let vue = $state(null)
  let erreur = $state('')
  let message = $state('')
  let attente = $state(false)
  let source = $state(null)        // appui long : la première personne à relier
  let cible = $state(null)         // la seconde, touchée ensuite
  let choix = $state(null)         // question « dans quelle famille ? »
  let typeChoisi = $state('')
  let q = $state('')
  let trouvees = $state([])
  let cadre = $state(null)
  let minuteur = null
  let longPresse = false

  async function lire() {
    erreur = ''
    try {
      vue = await api.get(poignee ? '/api/arbre/' + encodeURIComponent(poignee) : '/api/arbre')
    } catch (err) {
      if (err.statut === 401) ondeconnecte?.()
      else erreur = err.message
    }
  }

  $effect(() => {
    poignee
    dernier.compteur          // une annulation depuis le bandeau : relire
    lire()
  })

  // ---------------------------------------------------------------- disposition
  const disposition = $derived.by(() => {
    if (!vue?.centre) return null
    const rangs = ['-2', '-1', '0', '1', '2'].filter((r) => vue.rangs[r]?.length)
    const largeurs = rangs.map((r) => vue.rangs[r].length * L + (vue.rangs[r].length - 1) * GX)
    const largeur = Math.max(...largeurs, L) + 2 * MARGE
    const pos = {}
    const cases = []
    rangs.forEach((r, i) => {
      const x0 = (largeur - largeurs[i]) / 2
      vue.rangs[r].forEach((c, j) => {
        const p = { x: x0 + j * (L + GX), y: MARGE + i * (H + GY), ...c, rang: Number(r) }
        pos[c.poignee] = p
        cases.push(p)
      })
    })
    const traits = []
    for (const f of vue.familles) {
      const ps = f.parents.map((h) => pos[h]).filter(Boolean)
      if (!ps.length) continue
      const bas = ps[0].y + H
      if (f.couple && ps.length === 2) {
        const [a, b] = [...ps].sort((u, v) => u.x - v.x)
        traits.push(`M${a.x + L} ${a.y + H / 2} H${b.x}`)
      }
      const es = f.enfants.map((h) => pos[h]).filter(Boolean)
      if (!es.length) continue
      const xs = ps.map((p) => p.x + L / 2)
      const depart = (Math.min(...xs) + Math.max(...xs)) / 2
      const milieu = bas + GY / 2
      const xe = es.map((e) => e.x + L / 2)
      traits.push(`M${depart} ${ps.length === 2 && f.couple ? ps[0].y + H / 2 : bas} V${milieu}`)
      traits.push(`M${Math.min(depart, ...xe)} ${milieu} H${Math.max(depart, ...xe)}`)
      for (const x of xe) traits.push(`M${x} ${milieu} V${es[0].y}`)
    }
    const hauteur = MARGE * 2 + rangs.length * H + (rangs.length - 1) * GY
    return { cases, traits, largeur, hauteur, pos }
  })

  // la personne au centre au milieu de l'écran
  $effect(() => {
    const d = disposition
    if (!d || !cadre || !vue) return
    const p = d.pos[vue.centre]
    if (p) cadre.scrollLeft = p.x + L / 2 - cadre.clientWidth / 2
  })

  // ---------------------------------------------------------------- gestes
  function appuyer(c) {
    longPresse = false
    clearTimeout(minuteur)
    if (lectureSeule) return
    minuteur = setTimeout(() => {
      longPresse = true
      source = c
      cible = null
      choix = null
      message = ''
      navigator.vibrate?.(30)
    }, 550)
  }

  function relacher(c) {
    clearTimeout(minuteur)
    if (longPresse) return            // fin de l'appui long : on attend la seconde personne
    if (source) {
      if (c.poignee !== source.poignee) {
        cible = c
        typeChoisi = ''
      }
      return
    }
    if (c.poignee !== vue.centre) location.hash = '#/arbre/' + c.poignee
  }

  function annulerRelier() {
    source = null
    cible = null
    choix = null
  }

  async function relier(type, famille = null) {
    typeChoisi = type
    attente = true
    message = ''
    try {
      const r = await api.post(`/api/personnes/${source.poignee}/liens`, { type, cible: cible.poignee, famille })
      if (r.choix) {
        choix = r.choix
        return
      }
      montrer(r)
      annulerRelier()
      await lire()
    } catch (err) {
      message = err.message
    } finally {
      attente = false
    }
  }

  async function departIci() {
    try {
      await api.put('/api/reglages', { personne_depart: vue.centre })
      vue.depart = vue.centre
    } catch (err) {
      message = err.message
    }
  }

  let minuteurRecherche = null
  $effect(() => {
    const texte = q
    clearTimeout(minuteurRecherche)
    if (texte.trim().length < 2) {
      trouvees = []
      return
    }
    minuteurRecherche = setTimeout(async () => {
      try { trouvees = (await api.get('/api/personnes?q=' + encodeURIComponent(texte))).personnes.slice(0, 8) } catch { trouvees = [] }
    }, 200)
  })

  async function choisirDepart(p) {
    q = ''
    try { await api.put('/api/reglages', { personne_depart: p.poignee }) } catch { /* l'arbre s'ouvre quand même */ }
    location.hash = '#/arbre/' + p.poignee
  }

  const court = (t, n = 20) => (t.length > n ? t.slice(0, n - 1) + '…' : t)
  const initiales = (nom) => nom.split(/\s+/).filter(Boolean).slice(0, 2).map((m) => m[0]).join('').toUpperCase()
  const TYPES = [['parent', 'son parent'], ['enfant', 'son enfant'], ['conjoint', 'son conjoint'], ['frere', 'son frère ou sa sœur']]
  const classe = 'h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-base outline-none focus:border-ring'
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && annulerRelier()} />

<header class="mb-4 flex flex-wrap items-end justify-between gap-3">
  <div class="min-w-0">
    <p class="etiquette">Arbre</p>
    <h1 class="titre break-words">{vue?.nom || 'Racines'}</h1>
  </div>
  {#if vue?.centre}
    <div class="flex flex-wrap gap-2">
      <Button variant="outline" href={'#/personne/' + vue.centre} class="h-11 px-4">Fiche</Button>
      {#if vue.sillage}<Button variant="outline" href={vue.sillage} target="_blank" rel="noopener" class="h-11 px-4">Voir dans Sillage</Button>{/if}
      {#if vue.depart !== vue.centre}<Button variant="ghost" class="h-11" onclick={departIci}>Ouvrir l'arbre ici</Button>{/if}
    </div>
  {/if}
</header>

<label class="mb-4 flex flex-col gap-1.5 text-sm">
  <span class="sr-only">Aller à une personne</span>
  <input type="search" bind:value={q} placeholder="Aller à une personne…" autocomplete="off" class={classe} />
</label>
{#if trouvees.length}
  <ul class="mb-4 flex flex-col divide-y rounded-xl border bg-card" aria-label="Personnes trouvées">
    {#each trouvees as p (p.poignee)}
      <li><button class="flex min-h-11 w-full min-w-0 items-center justify-between gap-2 px-3 py-2 text-left text-sm" onclick={() => choisirDepart(p)}>
        <span class="min-w-0 truncate">{p.nom}</span><span class="shrink-0 text-muted-foreground">{p.naissance}</span></button></li>
    {/each}
  </ul>
{/if}

{#if source}
  <div class="mb-4 flex min-w-0 flex-col gap-2 rounded-xl border border-primary/50 px-4 py-3" role="region" aria-label="Relier">
    {#if !cible}
      <p class="text-sm">Touche la personne à relier à <strong>{source.nom}</strong>.</p>
    {:else if choix}
      <p class="text-sm">{choix.question}</p>
      <div class="flex flex-col gap-2">
        {#each choix.options as o}
          <Button variant="outline" class="h-auto min-h-11 justify-start whitespace-normal py-2 text-left" disabled={attente} onclick={() => relier(typeChoisi, o.valeur)}>{o.libelle}</Button>
        {/each}
      </div>
    {:else}
      <p class="text-sm"><strong>{cible.nom}</strong> est… de <strong>{source.nom}</strong></p>
      <div class="flex flex-wrap gap-2">
        {#each TYPES as [type, libelle]}
          <Button variant="outline" class="h-10" disabled={attente} onclick={() => relier(type)}>{libelle}</Button>
        {/each}
      </div>
    {/if}
    <div><Button variant="ghost" class="h-10" onclick={annulerRelier}>Annuler</Button></div>
    {#if message}<p class="text-sm text-destructive" role="alert">{message}</p>{/if}
  </div>
{:else if message}
  <p class="mb-4 rounded-xl border border-destructive/50 px-4 py-2 text-sm" role="alert">{message}</p>
{/if}

{#if erreur}
  <Vide titre="L'arbre n'a pas pu être lu dans Gramps Web." texte={erreur} action={{ libelle: 'Réessayer', onclick: lire }} />
{:else if !vue}
  <Attente forme="tuiles" nombre={6} libelle="Lecture de l'arbre…" />
{:else if !vue.centre}
  <Vide titre="Choisis la personne au centre de l'arbre." texte="Cherche-la ci-dessus : l'arbre s'ouvrira sur elle à chaque fois (tu pourras changer)." ton="calme" />
{:else if disposition}
  <p class="mb-2 text-xs text-muted-foreground">Toucher : recentrer · appui long puis toucher une autre personne : les relier.</p>
  <div bind:this={cadre} class="overflow-auto rounded-2xl border bg-card/40 [touch-action:pan-x_pan-y]" role="region" aria-label="Arbre">
    <svg width={disposition.largeur} height={disposition.hauteur} viewBox={`0 0 ${disposition.largeur} ${disposition.hauteur}`} class="block select-none">
      <defs><clipPath id="rond"><circle cx={R} cy={R} r={R} /></clipPath></defs>
      {#each disposition.traits as d}<path {d} fill="none" stroke="var(--border)" stroke-width="1.5" />{/each}
      {#each disposition.cases as c (c.poignee)}
        <g transform={`translate(${c.x},${c.y})`} role="button" tabindex="0" aria-label={c.nom + (c.vie ? ', ' + c.vie : '')}
           class="cursor-pointer outline-none"
           onpointerdown={() => appuyer(c)} onpointerup={() => relacher(c)} onpointerleave={() => clearTimeout(minuteur)}
           oncontextmenu={(e) => e.preventDefault()}
           onkeydown={(e) => e.key === 'Enter' && relacher(c)}>
          <rect width={L} height={H} rx="12"
                fill={c.role === 'centre' ? 'var(--secondary)' : 'var(--card)'}
                stroke={source?.poignee === c.poignee || cible?.poignee === c.poignee ? 'var(--app)' : c.role === 'centre' ? 'var(--app)' : 'var(--border)'}
                stroke-width={c.role === 'centre' || source?.poignee === c.poignee ? 2 : 1} />
          <g transform={`translate(10,${H / 2 - R})`}>
            <circle cx={R} cy={R} r={R} fill="var(--muted)" />
            <text x={R} y={R + 4} text-anchor="middle" font-size="12" fill="var(--muted-foreground)">{initiales(c.nom)}</text>
            {#if c.immich}
              <image href={'/api/immich/vignette/' + c.immich} width={2 * R} height={2 * R} clip-path="url(#rond)"
                     preserveAspectRatio="xMidYMid slice" onerror={(e) => (e.currentTarget.style.visibility = "hidden")} />
            {/if}
          </g>
          <!-- 0.6.1 (demande de Julien) : prénom et nom sur deux lignes ; nom complet au survol -->
          <title>{c.nom}{c.vie ? ' — ' + c.vie : ''}</title>
          <text x={10 + 2 * R + 10} y={H / 2 - 12} font-size="13" fill="var(--foreground)">{court(c.prenoms || c.nom, 15)}</text>
          {#if c.prenoms && c.nom_famille}
            <text x={10 + 2 * R + 10} y={H / 2 + 4} font-size="13" font-weight="600" fill="var(--foreground)">{court(c.nom_famille, 12)}</text>
          {/if}
          <text x={10 + 2 * R + 10} y={H / 2 + 21} font-size="11" fill="var(--muted-foreground)">
            {c.vie}{c.role === 'demi' ? (c.vie ? ' · ' : '') + 'demi' : ''}
          </text>
        </g>
      {/each}
    </svg>
  </div>
{/if}
