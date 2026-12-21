<script>
  // Identité d'une personne (tranche 2) : prénoms, nom, surnom, genre, naissance et décès (date en texte + lieu).
  // Sert à la création (formulaire libre, nouvelle personne reliée) et à la modification de la fiche.
  // `erreurs` : { champ: message } rendu par le serveur (api.js, `champ`).
  import Champ from './Champ.svelte'
  import ChampDate from './ChampDate.svelte'

  let { valeurs = $bindable(), erreurs = {}, complet = true, lieux = [] } = $props()
  const uid = $props.id()
  const classe = 'h-11 min-w-0 rounded-lg border border-input bg-transparent px-3 text-courant outline-none focus:border-ring'
</script>

<div class="grid min-w-0 gap-3 sm:grid-cols-2">
  <Champ label="Prénoms" erreur={erreurs.prenoms}>
    <input type="text" bind:value={valeurs.prenoms} autocomplete="off" class={classe} />
  </Champ>
  <Champ label="Nom">
    <input type="text" bind:value={valeurs.nom} autocomplete="off" class={classe} />
  </Champ>
  {#if complet}
    <Champ label="Surnom">
      <input type="text" bind:value={valeurs.surnom} autocomplete="off" class={classe} />
    </Champ>
  {/if}
  <Champ label="Genre">
    <select bind:value={valeurs.genre} class={classe + ' bg-card'}>
      <option value={0}>Femme</option>
      <option value={1}>Homme</option>
      <option value={2}>Inconnu</option>
      {#if valeurs.genre === 3}<option value={3}>Autre</option>{/if}
    </select>
  </Champ>
  <ChampDate label="Naissance" bind:value={valeurs.naissance.date} erreur={erreurs.naissance} />
  <Champ label="Lieu de naissance">
    <input type="text" bind:value={valeurs.naissance.lieu} list={'lieux-' + uid} autocomplete="off" class={classe} />
  </Champ>
  {#if complet}
    <label class="flex min-h-11 items-center gap-2 text-secondaire sm:col-span-2">
      <input type="checkbox" bind:checked={valeurs.deces.decede} class="size-5 accent-[var(--app)]" />
      Décédé(e)
    </label>
    {#if valeurs.deces.decede}
      <ChampDate label="Décès" bind:value={valeurs.deces.date} erreur={erreurs.deces} />
      <Champ label="Lieu de décès">
        <input type="text" bind:value={valeurs.deces.lieu} list={'lieux-' + uid} autocomplete="off" class={classe} />
      </Champ>
    {/if}
  {/if}
</div>
<datalist id={'lieux-' + uid}>
  {#each lieux as l}<option value={l}></option>{/each}
</datalist>
