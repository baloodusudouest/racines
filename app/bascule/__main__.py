"""Commande de la bascule, à lancer dans le conteneur Racines :

    docker exec -it racines python -m app.bascule instantane
    docker exec -it racines python -m app.bascule essai
    docker exec -it racines python -m app.bascule ecrire
    docker exec -it racines python -m app.bascule comparer

Sauvegarde (0.2.0) :

    … python -m app.bascule sauvegarder           export Gramps XML, relu et comparé (aussi chaque nuit à 02:30)
    … python -m app.bascule verifier-sauvegarde   relit une sauvegarde et la compare à Gramps en ligne
    … python -m app.bascule vider                 vide Gramps (répétition ; compte Owner, confirmation « VIDER »)
    … python -m app.bascule restaurer             importe la sauvegarde dans un Gramps vide, puis compare
    … python -m app.bascule annuler-ecriture      retire une écriture de bascule ratée (seulement des objets « tm… »)

Les fichiers vont dans <données de Racines>/bascule/ : instantanés bruts de Treemich (jamais modifiés), essai.json
et rapport.json (lus par l'écran « Bascule »). Rien n'est écrit dans Treemich, à aucune étape.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .. import maison
from .gramps import ErreurGramps, Gramps
from .rapport import comparer, faits_gramps, faits_treemich
from .traduction import traduire
from .treemich import ErreurTreemich, Treemich


def dossier() -> Path:
    d = Path(os.environ.get("RACINES_DATA", "/data")) / "bascule"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ecrire_json(chemin: Path, donnees: dict) -> None:
    temporaire = chemin.with_suffix(chemin.suffix + ".tmp")
    temporaire.write_text(json.dumps(donnees, ensure_ascii=False, indent=1, default=sorted))
    temporaire.replace(chemin)


def dernier_instantane(d: Path, nom: str | None) -> tuple[Path, dict]:
    if nom:
        chemin = Path(nom) if Path(nom).is_absolute() else d / nom
    else:
        tous = sorted(d.glob("treemich-*.json"))
        if not tous:
            raise SystemExit("Aucun instantané : lance d'abord « python -m app.bascule instantane ».")
        chemin = tous[-1]
    return chemin, json.loads(chemin.read_text())


def treemich() -> Treemich:
    return Treemich(os.environ.get("RACINES_TREEMICH_URL", "http://treemich-api:4000"),
                    os.environ.get("RACINES_TREEMICH_EMAIL", ""), os.environ.get("RACINES_TREEMICH_PASSWORD", ""))


def gramps() -> Gramps:
    return Gramps(os.environ.get("RACINES_GRAMPS_URL", "http://grampsweb:5000"),
                  os.environ.get("RACINES_GRAMPS_UTILISATEUR", "racines"),
                  os.environ.get("RACINES_GRAMPS_PASSWORD", ""),
                  lecture_seule=maison.lecture_seule("RACINES_LECTURE_SEULE"))


def resume_essai(instantane: dict, source: str) -> dict:
    plan = traduire(instantane)
    personnes = [o for o in plan.objets if o["_class"] == "Person"]
    evenements = [o for o in plan.objets if o["_class"] == "Event"]
    g, sans_id = faits_gramps(personnes, plan.familles, evenements)
    return {
        "sorte": "essai",
        "le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "instantane": source,
        "lu_le": instantane.get("lu_le", ""),
        "objets": plan.compte(),
        "comparaison": comparer(faits_treemich(plan.arbre), g),
        "a_verifier": plan.a_verifier,
        "non_repris": plan.arbre.ecarts,
        "champs_inconnus": {k: sorted(v) for k, v in plan.arbre.champs_inconnus.items()},
        "hors_comparaison": sans_id,
    }


def relire(g: Gramps, instantane: dict, source: str) -> dict:
    plan = traduire(instantane)
    lus, sans_id = faits_gramps(g.liste("people"), g.liste("families"), g.liste("events"))
    return {
        "sorte": "rapport",
        "le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "instantane": source,
        "lu_le": instantane.get("lu_le", ""),
        "comparaison": comparer(faits_treemich(plan.arbre), lus),
        "a_verifier": plan.a_verifier,
        "non_repris": plan.arbre.ecarts,
        "champs_inconnus": {k: sorted(v) for k, v in plan.arbre.champs_inconnus.items()},
        "hors_comparaison": sans_id,
    }


def afficher(resultat: dict) -> None:
    c = resultat["comparaison"]
    print("Équivalent" if c["equivalent"] else f"NON équivalent : {len(c['ecarts'])} écart(s)")
    for nom, (t, g) in c["comptes"].items():
        print(f"  {nom:32} Treemich {t:>5}   Gramps {g:>5}")
    print(f"  fratries déduites par Gramps (nouvelles pour Sillage) : {c['fratries_deduites']}")
    if resultat.get("hors_comparaison"):
        print(f"  personnes de Gramps sans attribut « treemich » (hors comparaison) : {len(resultat['hors_comparaison'])}")
    for titre, cle in (("Écarts", None), ("À vérifier", "a_verifier"), ("Non repris", "non_repris")):
        lignes = c["ecarts"] if cle is None else resultat[cle]
        if lignes:
            print(f"{titre} ({len(lignes)}) :")
            for ligne in lignes[:40]:
                print("  - " + ligne)
            if len(lignes) > 40:
                print(f"  … et {len(lignes) - 40} de plus (voir le fichier).")
    inconnus = {k: v for k, v in resultat["champs_inconnus"].items() if v}
    if inconnus:
        print("Champs de Treemich pas encore traduits : " + "; ".join(f"{k} : {', '.join(v)}"
                                                                     for k, v in inconnus.items()))


def main(arguments: list[str] | None = None) -> int:
    analyse = argparse.ArgumentParser(prog="python -m app.bascule", description="Bascule Treemich → Gramps Web.")
    analyse.add_argument("etape", choices=["instantane", "essai", "ecrire", "comparer",
                                           "sauvegarder", "verifier-sauvegarde", "vider", "restaurer",
                                           "annuler-ecriture"])
    analyse.add_argument("--instantane", help="fichier d'instantané (défaut : le plus récent)")
    analyse.add_argument("--fichier", help="sauvegarde .gramps (défaut : la plus récente)")
    args = analyse.parse_args(arguments)
    d = dossier()
    try:
        if args.etape in ("sauvegarder", "verifier-sauvegarde", "vider", "restaurer", "annuler-ecriture"):
            return sauvegardes(args)
        if args.etape == "instantane":
            inst = treemich().instantane()
            chemin = d / ("treemich-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json")
            ecrire_json(chemin, inst)
            print(f"Instantané gardé : {chemin.name} — {len(inst['personnes'])} personnes, "
                  f"{len(inst['relations'])} liens.")
            return 0
        chemin, inst = dernier_instantane(d, args.instantane)
        if args.etape == "essai":
            resultat = resume_essai(inst, chemin.name)
            ecrire_json(d / "essai.json", resultat)
            afficher(resultat)
            return 0 if resultat["comparaison"]["equivalent"] else 1
        g = gramps()
        if args.etape == "ecrire":
            if not g.est_vide():
                raise SystemExit("Gramps contient déjà des personnes : la bascule n'écrit que dans un arbre vide. "
                                 "Rien n'a été écrit.")
            plan = traduire(inst)
            g.ajouter(plan.objets)
            print(f"Arbre écrit dans Gramps en une transaction : {plan.compte()}")
        resultat = relire(g, inst, chemin.name)
        ecrire_json(d / "rapport.json", resultat)
        afficher(resultat)
        return 0 if resultat["comparaison"]["equivalent"] else 1
    except (ErreurTreemich, ErreurGramps) as exc:
        print(str(exc), file=sys.stderr)
        return 2


def proprietaire() -> Gramps:
    """Compte propriétaire de Gramps (rôle Owner), tapé dans la console, jamais gardé ni écrit."""
    import getpass
    utilisateur = input("Compte propriétaire de Gramps Web (Owner) : ").strip()
    mot_de_passe = getpass.getpass("Mot de passe (rien ne s'affiche) : ")
    return Gramps(os.environ.get("RACINES_GRAMPS_URL", "http://grampsweb:5000"), utilisateur, mot_de_passe,
                  lecture_seule=maison.lecture_seule("RACINES_LECTURE_SEULE"))


def fichier_sauvegarde(nom: str | None) -> Path:
    from .. import sauvegarde
    d = sauvegarde.dossier(Path(os.environ.get("RACINES_DATA", "/data")))
    if nom:
        return Path(nom) if Path(nom).is_absolute() else d / nom
    tous = sorted(d.glob("gramps-*.gramps"))
    if not tous:
        raise SystemExit("Aucune sauvegarde : lance d'abord « python -m app.bascule sauvegarder ».")
    return tous[-1]


def afficher_comparaison(c: dict, titre: str) -> None:
    print(f"{titre} : " + ("équivalent" if c["equivalent"] else f"NON équivalent, {len(c['ecarts'])} écart(s)"))
    for nom, (a, b) in c["comptes"].items():
        print(f"  {nom:34} {a:>5}   {b:>5}")
    for ligne in c["ecarts"][:40]:
        print("  - " + ligne)


def sauvegardes(args) -> int:
    from .. import sauvegarde
    data = Path(os.environ.get("RACINES_DATA", "/data"))
    if args.etape == "annuler-ecriture":
        p = proprietaire()
        print("Retirer de Gramps l'arbre écrit par la bascule (rien d'autre). Tape ANNULER pour confirmer : ", end="")
        if input().strip() != "ANNULER":
            print("Rien n'a été fait.")
            return 1
        n = sauvegarde.annuler_ecriture(p)
        print(f"Retiré de Gramps : {n}. Gramps est vide : la bascule peut être refaite (« ecrire »).")
        return 0
    if args.etape == "sauvegarder":
        r = sauvegarde.sauvegarder(gramps(), data)
        print(f"Sauvegarde : {r['fichier']} ({r['taille'] // 1024} Ko), {r['gardes']} gardée(s).")
        afficher_comparaison(r["comparaison"], "Relue et comparée à Gramps en ligne")
        return 0
    chemin = fichier_sauvegarde(args.fichier)
    if args.etape == "verifier-sauvegarde":
        c = sauvegarde.comparer_fichier(chemin, gramps())
        afficher_comparaison(c, f"{chemin.name} comparée à Gramps en ligne")
        return 0 if c["equivalent"] else 1
    p = proprietaire()
    if args.etape == "vider":
        print("Vider l'arbre de Gramps (répétition de restauration). Tape VIDER pour confirmer : ", end="")
        if input().strip() != "VIDER":
            print("Rien n'a été fait.")
            return 1
        sauvegarde.vider(p, data)
        _perimer_journal(data)
        print("Arbre de Gramps vidé. Suite : « python -m app.bascule restaurer ».")
        return 0
    c = sauvegarde.restaurer(p, chemin)
    _perimer_journal(data)
    afficher_comparaison(c, f"Restauration de {chemin.name}")
    return 0 if c["equivalent"] else 1


def _perimer_journal(data: Path) -> None:
    """0.5.3 (Ultron) : après un vidage ou une restauration, les gestes d'avant ne s'annulent plus ; les suggestions
    écartées restent (leurs clés sont des poignées, gardées par la sauvegarde)."""
    chemin = data / "journal.sqlite"
    if chemin.exists():
        from ..arbre.transactions import Transactions
        registre = Transactions(chemin)
        n = registre.perimer()
        if n:
            print(f"Journal des gestes : {n} geste(s) d'avant marqué(s) « périmé » (plus d'Annuler).")
        # 0.11.0 : leurs lignes du Journal commun deviennent non annulables aussitôt (sinon elles attendraient le prochain démarrage)
        base = data / "journal.db"
        if base.exists():
            from ..arbre import gestes_au_journal as gj
            from ..journal import Journal
            m = gj.invalider_orphelines(registre, Journal(base))
            if m:
                print(f"Journal : {m} ligne(s) rendue(s) non annulable(s).")


if __name__ == "__main__":
    sys.exit(main())
