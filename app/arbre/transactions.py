"""Registre des transactions de Racines (tranche 2, renommé en 0.11.0) : une petite base SQLite dans le dossier de données.

0.11.0 : ce n'est plus « le journal » (le Journal commun, `app/journal.py`, est le seul historique qui s'affiche). Ici reste le
MOTEUR de l'annulation : chaque geste y garde ses transactions Gramps (ancien et nouvel état des objets), dont Annuler a besoin.
Le fichier `journal.sqlite` et la table `gestes` gardent leur nom (les données existantes ne bougent pas).

Un geste (ajouter un parent, supprimer une personne…) = une ou plusieurs écritures dans Gramps ; chacune a rendu sa
transaction (ancien et nouvel état des objets). Le journal garde le geste et TOUTES ses transactions, mises bout à bout
dans l'ordre : Annuler les renvoie à Gramps en un seul envoi (POST /api/transactions/?undo=true), tout ou rien.
Le journal contient des noms de l'arbre : il reste dans le dossier de données, jamais dans un dépôt.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

FAIT, ANNULE, PARTIEL, PERIME = "fait", "annulé", "partiel", "périmé"
DEPUIS_CARNET = " (depuis carnet)"      # 0.13.0 : fin du libellé d'un geste demandé par carnet ; sa ligne a l'origine « externe »


def efface(transactions: list[dict]) -> bool:
    """0.12.0 : annuler ce geste efface-t-il quelque chose ? Vrai s'il a créé un objet, ou posé le genre d'une personne qui
    n'en avait pas (2 : inconnu chez Gramps). Noté une fois, à l'écriture du geste (colonne « ajoute »)."""
    for t in transactions:
        if t.get("type") == "add":
            return True
        ancien, neuf = t.get("old") or {}, t.get("new") or {}
        if "gender" in ancien and ancien["gender"] == 2 and neuf.get("gender", 2) != 2:
            return True
    return False


class Transactions:
    def __init__(self, chemin: Path):
        self.chemin = chemin
        self._verrou = threading.Lock()
        with self._connexion() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS gestes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, quand TEXT NOT NULL, libelle TEXT NOT NULL,
                personne TEXT NOT NULL DEFAULT '', transactions TEXT NOT NULL, etat TEXT NOT NULL,
                annule_le TEXT NOT NULL DEFAULT '', ajoute INTEGER NOT NULL DEFAULT 0)""")
            # 0.12.0 : un registre d'avant n'a pas la colonne : ajoutée et remplie une seule fois, dans la même transaction
            if "ajoute" not in {r["name"] for r in c.execute("PRAGMA table_info(gestes)")}:
                c.execute("BEGIN IMMEDIATE")
                c.execute("ALTER TABLE gestes ADD COLUMN ajoute INTEGER NOT NULL DEFAULT 0")
                for r in c.execute("SELECT id, transactions FROM gestes").fetchall():
                    if efface(json.loads(r["transactions"])):
                        c.execute("UPDATE gestes SET ajoute = 1 WHERE id = ?", (r["id"],))
            # 0.3.2 : suggestions écartées par le propriétaire (« Non ») : ne reviennent plus
            c.execute("CREATE TABLE IF NOT EXISTS suggestions_ecartees (cle TEXT PRIMARY KEY, quand TEXT NOT NULL)")
            # 0.7.0 : ce qu'un geste a fait HORS de Gramps (liaison posée dans carnet), à défaire avec lui
            c.execute("CREATE TABLE IF NOT EXISTS suites (geste INTEGER PRIMARY KEY, suite TEXT NOT NULL)")

    def _connexion(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.chemin)
        c.row_factory = sqlite3.Row
        return c

    def ajouter(self, libelle: str, personne: str, transactions: list[dict], etat: str = FAIT) -> int:
        with self._verrou, self._connexion() as c:
            cur = c.execute("INSERT INTO gestes (quand, libelle, personne, transactions, etat, ajoute) VALUES (?, ?, ?, ?, ?, ?)",
                            (datetime.now().astimezone().isoformat(timespec="seconds"), libelle, personne or "",
                             json.dumps(transactions), etat, int(efface(transactions))))
            return int(cur.lastrowid)

    def poser_suite(self, ident: int, suite: dict) -> None:
        with self._verrou, self._connexion() as c:
            c.execute("INSERT OR REPLACE INTO suites (geste, suite) VALUES (?, ?)", (ident, json.dumps(suite)))

    def suite(self, ident: int) -> dict:
        with self._connexion() as c:
            r = c.execute("SELECT suite FROM suites WHERE geste = ?", (ident,)).fetchone()
        return json.loads(r["suite"]) if r else {}

    def dernier(self) -> str | None:
        """0.11.0 : le moment (ISO) du dernier geste fait, pour la fiche « Gramps Web » de Connexion ; None s'il n'y en a pas."""
        with self._connexion() as c:
            r = c.execute("SELECT quand FROM gestes WHERE etat IN (?, ?) ORDER BY id DESC LIMIT 1", (FAIT, PARTIEL)).fetchone()
        return r["quand"] if r else None

    def lire(self, ident: int) -> dict | None:
        with self._connexion() as c:
            r = c.execute("SELECT * FROM gestes WHERE id = ?", (ident,)).fetchone()
        if not r:
            return None
        d = dict(r)
        d["transactions"] = json.loads(d["transactions"])
        return d

    def liste(self, nombre: int = 50) -> list[dict]:
        with self._connexion() as c:
            lignes = c.execute("SELECT id, quand, libelle, personne, etat, annule_le, transactions FROM gestes "
                               "ORDER BY id DESC LIMIT ?", (nombre,)).fetchall()
        sortie = []
        for r in lignes:
            d = dict(r)
            d["ecritures"] = len(json.loads(d.pop("transactions")))
            sortie.append(d)
        return sortie

    def marquer(self, ident: int, etat: str) -> None:
        with self._verrou, self._connexion() as c:
            c.execute("UPDATE gestes SET etat = ?, annule_le = ? WHERE id = ?",
                      (etat, datetime.now().astimezone().isoformat(timespec="seconds") if etat == ANNULE else "",
                       ident))

    def ecarter(self, cle: str) -> bool:
        """Vrai si la suggestion vient d'être écartée (faux : elle l'était déjà)."""
        with self._verrou, self._connexion() as c:
            return c.execute("INSERT OR IGNORE INTO suggestions_ecartees (cle, quand) VALUES (?, ?)",
                             (cle, datetime.now().astimezone().isoformat(timespec="seconds"))).rowcount > 0

    def rendre(self, cle: str) -> bool:
        """0.11.0 : la suggestion écartée revient (Annuler du Journal). Vrai si elle était encore écartée."""
        with self._verrou, self._connexion() as c:
            return c.execute("DELETE FROM suggestions_ecartees WHERE cle = ?", (cle,)).rowcount > 0

    def ecartees(self) -> set[str]:
        with self._connexion() as c:
            return {r[0] for r in c.execute("SELECT cle FROM suggestions_ecartees")}

    def poser_personne(self, ident: int, personne: str) -> None:
        with self._verrou, self._connexion() as c:
            c.execute("UPDATE gestes SET personne = ? WHERE id = ?", (personne, ident))

    def perimer(self) -> int:
        """0.5.3 (Ultron) : après une restauration de l'arbre, les gestes d'avant ne s'annulent plus."""
        with self._verrou, self._connexion() as c:
            return c.execute("UPDATE gestes SET etat = ? WHERE etat != ?", (PERIME, ANNULE)).rowcount
