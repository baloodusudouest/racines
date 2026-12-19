<script>
  // Bascule (0.1.0, tranche 1) : où en est le passage de l'arbre de Treemich à Gramps Web.
  // L'écran lit le dernier essai et le dernier rapport écrits par `python -m app.bascule` ; il n'écrit rien.
  // C'est l'écran de la porte après la tranche 1 : Julien y vérifie les comptes et les écarts avant de continuer.
  import Repliable from '$lib/components/Repliable.svelte'
  import { onMount } from 'svelte'
  import { api } from '$lib/api.js'
  import Attente from '$lib/components/Attente.svelte'
  import Vide from '$lib/components/Vide.svelte'

  let { ondeconnecte } = $props()

  let donnees = $state(null)
  let erreur = $state('')

  const NOMS = {
    personnes: 'Personnes',
    couples: 'Couples',
    liens_parent_enfant: 'Liens parent → enfant',
    fratries_ecrites_dans_treemich: 'Frères et sœurs écrits dans Treemich',
    liens_immich: 'Liens Immich',
    naissances_datees: 'Naissances datées',
    deces: 'Décès',
  }

  async function lire() {
    try {
      donnees = await api.get('/api/bascule')
    } catch (err) {
      if (err.status === 401) ondeconnecte?.()
      else erreur = err.message
    }
  }

  onMount(lire)

  const dernier = $derived(donnees?.rapport ?? donnees?.essai ?? null)
  const quand = (iso) => (iso ? new Date(iso).toLocaleString('fr-FR', { dateStyle: 'medium', timeStyle: 'short' }) : '')
  const inconnus = $derived(
    dernier ? Object.entries(dernier.champs_inconnus || {}).filter(([, v]) => v.length) : [],
  )
</script>

<p class="etiquette">Racines</p>
<h1 class="titre">Bascule</h1>
{#if donnees?.message_accueil}<p class="mt-2 text-secondaire text-muted-foreground">{donnees.message_accueil}</p>{/if}

<div class="mt-6 flex flex-col gap-6">
  {#if erreur}
    <Vide titre="L'état de la bascule n'a pas pu être lu." texte={erreur} action={{ libelle: 'Réessayer', onclick: lire }} />
  {:else if !donnees}
    <Attente forme="liste" nombre={5} libelle="Lecture de l'état de la bascule…" />
  {:else if !dernier}
    <Vide
      titre="La bascule n'a pas encore commencé."
      texte="Dans le conteneur : « python -m app.bascule instantane », puis « essai ». Le résultat s'affichera ici."
      ton="calme"
    />
  {:else}
    <section class="rounded-2xl border bg-card p-4 md:p-5" aria-labelledby="titre-etat">
      <div class="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="titre-etat" class="text-intertitre">
          {dernier.sorte === 'rapport' ? 'Arbre écrit dans Gramps' : 'Essai à blanc (rien écrit)'}
        </h2>
        <span
          class="rounded-full px-3 py-1 text-petit font-medium {dernier.comparaison.equivalent
            ? 'bg-primary text-primary-foreground'
            : 'border border-destructive text-destructive'}"
        >
          {dernier.comparaison.equivalent ? 'Équivalent' : `${dernier.comparaison.ecarts.length} écart(s)`}
        </span>
      </div>
      <p class="mt-1 text-petit text-muted-foreground">
        Treemich lu le {quand(dernier.lu_le)} · comparé le {quand(dernier.le)} · {dernier.instantane}
      </p>
      <div class="mt-4 overflow-x-auto">
        <table class="w-full min-w-0 text-secondaire">
          <thead>
            <tr class="text-left text-petit text-muted-foreground">
              <th class="py-2 pr-3 font-normal">Ce qui est compté</th>
              <th class="py-2 pr-3 text-right font-normal">Treemich</th>
              <th class="py-2 text-right font-normal">Gramps</th>
            </tr>
          </thead>
          <tbody>
            {#each Object.entries(dernier.comparaison.comptes) as [cle, [t, g]]}
              <tr class="border-t">
                <td class="py-2 pr-3">{NOMS[cle] ?? cle}</td>
                <td class="chiffre py-2 pr-3 text-right">{t}</td>
                <td class="chiffre py-2 text-right {t === g ? '' : 'text-destructive'}">{g}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
      <p class="mt-3 text-petit text-muted-foreground">
        Frères et sœurs que Gramps déduit des familles sans que Treemich les ait écrits : {dernier.comparaison.fratries_deduites}
        (Sillage les verra désormais).
      </p>
    </section>

    {#each [['Écarts', dernier.comparaison.ecarts, 'À corriger avant de continuer.'], ['À vérifier', dernier.a_verifier, 'Liste figée au jour de la bascule : ce qui reste se règle dans À traiter.'], ['Non repris', dernier.non_repris, "Ce que Treemich contient et que la traduction ne sait pas encore écrire."], ['Hors comparaison', dernier.hors_comparaison, "Personnes de Gramps sans identifiant Treemich."]] as [titre, lignes, aide]}
      {#if lignes?.length}
        <section aria-label={titre}>
          <h2 class="text-intertitre">{titre} <span class="chiffre text-muted-foreground">{lignes.length}</span></h2>
          <p class="text-petit text-muted-foreground">{aide}</p>
          <Repliable titre="Lignes" nombre={lignes.length} ouvert={titre === 'Écarts'}>
          <ul class="mt-2 flex flex-col gap-1 text-secondaire">
            {#each lignes as ligne}
              <li class="rounded-lg border px-3 py-2 break-words">{ligne}</li>
            {/each}
          </ul>
          </Repliable>
        </section>
      {/if}
    {/each}

    {#if inconnus.length}
      <section aria-label="Champs pas encore traduits">
        <h2 class="text-intertitre">Champs de Treemich pas encore traduits</h2>
        <p class="text-petit text-muted-foreground">Gardés dans l'instantané brut : rien n'est perdu, mais rien n'est encore écrit dans Gramps.</p>
        <Repliable titre="Champs pas encore traduits" nombre={inconnus.length}>
        <ul class="mt-2 flex flex-col gap-1 text-secondaire">
          {#each inconnus as [ou, champs]}
            <li class="rounded-lg border px-3 py-2 break-words"><span class="text-muted-foreground">{ou} :</span> {champs.join(', ')}</li>
          {/each}
        </ul>
        </Repliable>
      </section>
    {/if}
  {/if}
  {#if donnees?.sauvegarde}
    {@const sv = donnees.sauvegarde}
    <section class="rounded-2xl border bg-card p-4 md:p-5" aria-label="Sauvegarde de Gramps">
      <div class="flex flex-wrap items-baseline justify-between gap-2">
        <h2 class="text-intertitre">Sauvegarde de Gramps</h2>
        <span
          class="rounded-full px-3 py-1 text-petit font-medium {sv.comparaison.equivalent
            ? 'border text-foreground'
            : 'border border-destructive text-destructive'}"
        >
          {sv.comparaison.equivalent ? 'Relue : complète' : `${sv.comparaison.ecarts.length} écart(s)`}
        </span>
      </div>
      <p class="mt-1 text-petit text-muted-foreground break-words">
        {quand(sv.le)} · {sv.fichier} · {Math.round(sv.taille / 1024)} Ko · {sv.gardes} gardée(s), 30 jours · chaque nuit à 02:30
      </p>
      {#if !sv.comparaison.equivalent}
        <Repliable titre="Écarts avec la sauvegarde" nombre={sv.comparaison.ecarts.length}>
        <ul class="mt-2 flex flex-col gap-1 text-secondaire">
          {#each sv.comparaison.ecarts.slice(0, 20) as ligne}
            <li class="rounded-lg border px-3 py-2 break-words">{ligne}</li>
          {/each}
        </ul>
        </Repliable>
      {/if}
    </section>
  {/if}
  {#if donnees?.instantanes?.length}
    <p class="text-petit text-muted-foreground">Instantanés gardés : {donnees.instantanes.length} (le plus récent : {donnees.instantanes.at(-1)}).</p>
  {/if}
</div>
