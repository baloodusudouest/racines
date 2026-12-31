"""Les gestes de Racines au Journal commun (0.11.0, charte § 11).

Racines garde, depuis sa 0.3.0, un registre de transactions (`journal.sqlite`, table `gestes`, `arbre/transactions.py`) : chaque
geste écrit dans Gramps y laisse ses transactions (ancien et nouvel état des objets), que « Annuler » renvoie à Gramps en un seul
envoi, refusé en entier si un objet a changé depuis. Ce registre reste le MOTEUR de l'annulation et ne s'affiche plus.

Ce module le montre dans le Journal commun (`app/journal.py`, `journal.db`), le seul historique qui s'affiche : chaque geste y a
UNE ligne, en phrase du quotidien, qui garde seulement le numéro du geste et son empreinte. Aucune transaction n'est recopiée dans
`journal.db`. Annuler la ligne appelle `Atelier.annuler` (voir `main._defaire_geste`), qui relit Gramps et refuse si un objet du geste
a changé depuis : rien n'est alors touché.

Reprise sans perte : chaque geste du registre a une clé « racines-geste-<n°>-<empreinte> » dans la table `migrations` du Journal
(jamais de marque globale) ; la clé et la ligne s'écrivent dans la MÊME transaction. La reprise compare TOUJOURS les clés du
registre à celles du Journal (jamais « depuis le dernier numéro ») : un registre restauré en arrière, ou un Journal refait, se rattrape
seul au démarrage suivant, sans doublon. L'empreinte ne dépend que du numéro, de la date et du texte du geste (pas de la personne
rouverte ni de l'état : ils changent après coup). Un geste déjà annulé, ou d'avant une restauration de l'arbre (« périmé »), est
repris « ancien » : non annulable, jamais purgé. Un geste encore annulable reprend sa date et reste annulable. Une ligne encore
annulable dont le geste a disparu du registre, a été annulé ailleurs ou est devenu périmé (registre restauré en arrière, `vider` en
console) devient non annulable au rattrapage (`invalider_orphelines`).
"""
from __future__ import annotations

import hashlib
import logging
import sqlite3
from datetime import datetime

from .. import journal as historique
from .. import maison
from .transactions import ANNULE, DEPUIS_CARNET, PERIME

log = logging.getLogger("racines.journal")

QUOI = "geste"
CLE = "racines-geste-{}-{}"
SERVICE = "gramps"


def _empreinte_de(numero: int, quand: str, libelle: str) -> str:
    graine = "\x1f".join(str(x) for x in (numero, quand or "", libelle or ""))
    return hashlib.sha1(graine.encode()).hexdigest()[:12]


def empreinte(g: dict) -> str:
    return _empreinte_de(g["id"], g["quand"], g["libelle"])


def cle(g: dict) -> str:
    return CLE.format(g["id"], empreinte(g))


def phrase(g: dict) -> str:
    """La phrase du geste : son libellé, plus ce qui explique qu'on ne puisse plus l'annuler."""
    texte = str(g["libelle"]).strip() or "Geste sur l'arbre"
    if g["etat"] == ANNULE:
        return f"{texte} (annulé)"
    if g["etat"] == PERIME:
        return f"{texte} (d'avant une restauration de l'arbre)"
    return texte


def _annulable(g: dict) -> bool:
    return g["etat"] not in (ANNULE, PERIME)


def _instant(g: dict) -> datetime | None:
    try:
        d = datetime.fromisoformat(g["quand"])
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.astimezone()


def _legers(registre) -> list[dict]:
    """Les gestes du registre SANS leurs transactions (colonnes légères) : {id, quand, libelle, etat, ajoute}."""
    with registre._connexion() as c:                                  # noqa: SLF001 — même paquet
        return [dict(r) for r in c.execute("SELECT id, quand, libelle, etat, ajoute FROM gestes ORDER BY id")]


def geste_leger(registre, ident: int) -> dict | None:
    with registre._connexion() as c:                                  # noqa: SLF001
        r = c.execute("SELECT id, quand, libelle, etat, ajoute FROM gestes WHERE id = ?", (int(ident),)).fetchone()
    return dict(r) if r else None


def _cles_reprises(j) -> set[str]:
    """Les clés de reprise déjà posées dans journal.db (table `migrations` du module commun)."""
    try:
        c = sqlite3.connect(f"file:{j.chemin}?mode=ro", uri=True, timeout=5)
        try:
            return {r[0] for r in c.execute("SELECT cle FROM migrations WHERE cle LIKE 'racines-geste-%'")}
        finally:
            c.close()
    except sqlite3.Error:
        return set()


def ligne(j, g: dict) -> int | None:
    """Écrit la ligne de ce geste, UNE seule fois (sa clé), la clé et la ligne dans la même transaction. Rend le numéro de la
    ligne, ou None si le geste avait déjà la sienne."""
    k = cle(g)
    annulable = _annulable(g)
    with j._transaction() as c:                                        # noqa: SLF001 — module commun, même processus
        if c.execute("SELECT 1 FROM migrations WHERE cle = ?", (k,)).fetchone():
            return None
        c.execute("INSERT INTO migrations (cle, le) VALUES (?, ?)", (k, j._maintenant().isoformat(timespec="seconds")))  # noqa: SLF001
        return j._inserer(c, QUOI if annulable else "ancien", phrase(g),                                           # noqa: SLF001
                          "externe" if str(g["libelle"]).endswith(DEPUIS_CARNET) else "ecran", SERVICE,
                          {"geste": g["id"], "empreinte": empreinte(g)}, {"geste": g["id"]}, None, annulable,
                          f"Geste n° {g['id']} du registre des transactions de Racines", _instant(g),
                          maintenir=bool(g.get("ajoute")))


def ligne_de(j, numero: int) -> int | None:
    """Le numéro de la ligne (encore annulable) qui porte ce geste, ou None."""
    with j._connexion() as c:                                          # noqa: SLF001
        r = c.execute("SELECT id FROM lignes WHERE quoi = ? AND annulable = 1 AND annulee = 0 "
                      "AND json_extract(avant, '$.geste') = ?", (QUOI, int(numero))).fetchone()
    return r["id"] if r else None


def noter(j, registre, ident: int) -> int | None:
    """Écrit au Journal le geste qui vient d'entrer au registre ; rend le numéro de sa ligne (annulable). Une panne est notée et
    ne remonte pas : le geste est déjà écrit dans Gramps, la reprise le rattrapera au démarrage suivant."""
    if j is None:
        return None
    try:
        g = geste_leger(registre, ident)
        if g is None:
            return None
        ligne(j, g)
        return ligne_de(j, g["id"])
    except Exception as exc:                                           # noqa: BLE001
        log.warning("geste fait, mais non noté au Journal (%s)", maison.message_erreur(exc))
        return None


def reprendre(registre, j) -> int:
    """Reprend les gestes du registre qui n'ont pas encore leur ligne (comparaison PAR CLÉ). Un geste en échec est noté et
    n'empêche pas les suivants ; il n'a pas sa clé : il est repris au rattrapage suivant. Rend le nombre de lignes écrites."""
    if j is None:
        return 0
    try:
        deja = _cles_reprises(j)
        a_reprendre = [g for g in _legers(registre) if cle(g) not in deja]
    except Exception as exc:                                           # noqa: BLE001 — le Journal ne bloque jamais Racines
        log.warning("gestes non repris au Journal (%s)", maison.message_erreur(exc))
        return 0
    n = 0
    for g in a_reprendre:
        try:
            if ligne(j, g) is not None:
                n += 1
        except Exception as exc:                                       # noqa: BLE001 — un geste en échec ne bloque pas les autres
            log.warning("geste n° %s non repris au Journal (%s)", g.get("id"), maison.message_erreur(exc))
    return n


def invalider_orphelines(registre, j) -> int:
    """Une ligne encore annulable dont le geste n'est plus celui du registre (numéro disparu ou repris par un autre geste après
    une restauration en arrière), ou qui est annulé ou périmé, devient NON annulable. Rend le nombre de lignes rendues non
    annulables."""
    if j is None:
        return 0
    try:
        # Les lignes d'abord, le registre ensuite : un geste qui entre entre-temps a déjà son numéro au registre (il y est écrit
        # avant sa ligne), donc il n'est jamais pris pour un orphelin.
        with j._connexion() as c:                                      # noqa: SLF001
            lues = c.execute("SELECT id, json_extract(avant, '$.geste') AS n, json_extract(avant, '$.empreinte') AS emp "
                             "FROM lignes WHERE quoi = ? AND annulable = 1 AND annulee = 0", (QUOI,)).fetchall()
        en_base = {g["id"]: g for g in _legers(registre)}
        orphelines = []
        for r in lues:
            g = en_base.get(r["n"])
            if g is None or empreinte(g) != r["emp"] or not _annulable(g):
                orphelines.append(r["id"])
        if not orphelines:
            return 0
        with j._transaction() as c:                                    # noqa: SLF001
            for i in orphelines:
                c.execute("UPDATE lignes SET annulable = 0 WHERE id = ?", (i,))
        return len(orphelines)
    except Exception as exc:                                           # noqa: BLE001
        log.warning("lignes du Journal à geste disparu non rendues non annulables (%s)", maison.message_erreur(exc))
        return 0


CLE_MAINTENIR = "racines-maintenir-0.12.0"


def marquer_a_maintenir(registre, j) -> None:
    """0.12.0, UNE seule fois (clé dans `migrations`) : les lignes écrites avant cette version n'ont pas la marque « appui
    maintenu » ; elle est posée sur celles, encore annulables, dont l'annulation efface quelque chose (colonne « ajoute »)."""
    try:
        with j._connexion() as c:                                      # noqa: SLF001
            if c.execute("SELECT 1 FROM migrations WHERE cle = ?", (CLE_MAINTENIR,)).fetchone():
                return
        numeros = [(g["id"], empreinte(g)) for g in _legers(registre) if g["ajoute"]]
        with j._transaction() as c:                                    # noqa: SLF001
            c.executemany("UPDATE lignes SET maintenir = 1 WHERE quoi = ? AND annulable = 1 AND annulee = 0 "
                          "AND json_extract(avant, '$.geste') = ? AND json_extract(avant, '$.empreinte') = ?",
                          [(QUOI, n, e) for n, e in numeros])
            c.execute("INSERT OR IGNORE INTO migrations (cle, le) VALUES (?, ?)",
                      (CLE_MAINTENIR, j._maintenant().isoformat(timespec="seconds")))     # noqa: SLF001
    except Exception as exc:                                           # noqa: BLE001
        log.warning("lignes du Journal non marquées « appui maintenu » (%s)", maison.message_erreur(exc))


def rattraper(registre, j) -> int:
    """Les gestes qui n'ont pas leur ligne (par clé), puis les lignes dont le geste a disparu ou n'est plus annulable."""
    if j is None:
        return 0
    n = reprendre(registre, j)
    invalider_orphelines(registre, j)
    marquer_a_maintenir(registre, j)
    return n


# ---------------------------------------------------------------- suggestions écartées
# « Non », « Laisser ainsi », « Pas dans l'arbre »… : la clé est gardée dans `suggestions_ecartees` (registre), Racines n'écrit rien dans
# Gramps. La ligne dit QUOI en mots (jamais la clé) ; l'annuleur retire la clé si elle y est encore.

_SORTES = {
    "nom": "Nom laissé tel quel",
    "genre": "Genre laissé inconnu",
    "doublon": "Deux fiches gardées séparées",
    "immich": "Visage d'Immich laissé hors de l'arbre",
    "contact": "Contact de carnet laissé hors de l'arbre",
    "incoh": "Incohérence laissée telle quelle",
    "date": "Dates différentes laissées telles quelles",
}


def phrase_ecartee(cle_: str) -> str:
    return _SORTES.get(str(cle_).split("|", 1)[0], "Lien suggéré refusé")


QUOI_ECARTEE = "ecartee"


def noter_ecartee(j, cle_: str) -> int | None:
    if j is None:
        return None
    try:
        return j.ecrire(QUOI_ECARTEE, phrase_ecartee(cle_), "ecran", None, avant={"cle": cle_}, apres={"cle": cle_},
                        annulable=True)
    except Exception as exc:                                           # noqa: BLE001
        log.warning("geste fait, mais non noté au Journal (%s)", maison.message_erreur(exc))
        return None


def defaire_ecartee(registre, avant, _apres) -> None:
    """Annuleur : la suggestion revient, SEULEMENT si elle est encore écartée (sinon : déjà revenue, rien à remettre)."""
    cle_ = (avant or {}).get("cle")
    if not isinstance(cle_, str) or not cle_:
        raise historique.PlusAnnulable("Cette ligne ne peut plus être annulée.")
    if not registre.rendre(cle_):
        raise historique.PlusAnnulable("Cette suggestion n'est plus écartée : rien à remettre.")


__all__ = ["QUOI", "QUOI_ECARTEE", "cle", "defaire_ecartee", "empreinte", "invalider_orphelines", "ligne", "ligne_de", "noter",
           "noter_ecartee", "phrase", "phrase_ecartee", "rattraper", "reprendre"]
