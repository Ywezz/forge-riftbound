"""Construit data/meta.json (les statistiques de tournoi lues par l'appli)
à partir des decklists rangées dans data/decks/*.json.

>>> C'EST LE « CERVEAU » DU PROJET — LA PARTIE DE FLO. <<<

Ce fichier contient une VERSION 0 qui marche (simples comptages par Légende)
et des fonctions marquées TODO à améliorer. L'appli lit le résultat tel quel :
si tu ajoutes un champ "score" à une carte, l'appli l'utilise à la place
du taux d'inclusion.

Format d'une decklist (un fichier JSON par deck, ou une liste de decks) :
{
  "date": "2026-11-30",            # date du tournoi (ISO)
  "event": "Regional Paris",       # facultatif
  "placement": 3,                  # facultatif (1 = vainqueur)
  "legend": "Nom exact de la Légende",
  "champion": "Nom exact du Champion choisi",
  "main": {"Nom de carte": 3, "...": 2},   # les 40 cartes, champion inclus
  "runes": {"Nom de rune": 6, "...": 6},
  "battlefields": ["...", "...", "..."]
}

Format de sortie (data/meta.json) :
{
  "generated": "...", "n_decks": 123,
  "archetypes": [{
      "legend": "...", "label": "...", "n_decks": 25,
      "cards": [{"name": "...", "inclusion": 0.92, "avg_copies": 2.8, "score": 87.0?}],
      "battlefields": [{"name": "...", "inclusion": 0.6}]
  }],
  "synergies": {"Légende": {"Carte A": [["Carte B", 2.4], ...]}},   # lift de co-occurrence, par Légende
  "roles": {"Carte A": ["Élimination", "Pioche"]},     # facultatif, sinon l'appli devine
  "prices": {"Carte A": 1.2}                            # en euros, facultatif
}
Usage :  python pipeline/build_meta.py
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from itertools import combinations
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECKS_DIR = ROOT / "data" / "decks"
OUT = ROOT / "data" / "meta.json"


# ---------------------------------------------------------------- chargement
def load_decks() -> list[dict]:
    decks = []
    for f in sorted(DECKS_DIR.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        decks.extend(data if isinstance(data, list) else [data])
    return [d for d in decks if d.get("legend") and d.get("main")]


# ---------------------------------------------------------------- à améliorer
def deck_weight(deck: dict, today: date | None = None) -> float:
    """Poids d'un deck dans les statistiques.

    VERSION 0 : tous les decks comptent pareil.
    TODO (Flo) :
      - pondération temporelle (demi-vie de quelques semaines) pour suivre
        l'évolution du méta pendant une extension ;
      - ignorer les decks d'avant la dernière extension / ban list ;
      - éventuellement pondérer par le classement (top 8 > top 64).
    """
    return 1.0


def group_archetypes(decks: list[dict]) -> dict[str, list[dict]]:
    """Regroupe les decks en archétypes.

    VERSION 0 : un archétype = une Légende.
    TODO (Flo) : une même Légende peut avoir plusieurs versions (agressive,
    contrôle…). Un clustering sur les vecteurs de cartes (Jaccard, k-medoids,
    HDBSCAN…) permettrait de les séparer.
    """
    groups: dict[str, list[dict]] = defaultdict(list)
    for d in decks:
        groups[d["legend"]].append(d)
    return groups


def card_stats(decks: list[dict]) -> list[dict]:
    """Taux d'inclusion pondéré et nombre moyen d'exemplaires par carte."""
    w_total = sum(deck_weight(d) for d in decks) or 1.0
    incl: Counter = Counter()
    copies: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for d in decks:
        w = deck_weight(d)
        for name, k in d["main"].items():
            incl[name] += w
            copies[name].append((w, int(k)))
    out = []
    for name, w in incl.items():
        ws = sum(x for x, _ in copies[name])
        out.append({
            "name": name,
            "inclusion": round(w / w_total, 4),
            "avg_copies": round(sum(x * k for x, k in copies[name]) / ws, 2),
            # TODO (Flo) : un vrai "score" (ex. tenir compte des résultats,
            # de la nouveauté de la carte, du démarrage à froid…)
        })
    return sorted(out, key=lambda c: -c["inclusion"])


def synergies(decks: list[dict], min_support: int = 3) -> dict[str, list[list]]:
    """TODO (Flo) : co-occurrence entre cartes, mesurée par le lift
    P(A et B) / (P(A) P(B)), pour expliquer « souvent jouée avec ».
    Pense à un seuil de support minimum, sinon le lift explose sur les cartes rares.
    """
    out = {}
    # 1. Grouper les decks par Légende (d["legend"]).
    #    Plutôt directement ici que via group_archetypes(), qui changera si tu fais du clustering.
    for legend, ds in group_archetypes(decks).items():
        N = len(ds)                     # nombre de decks de cette Légende
        n_card = Counter()              # carte → nb de decks qui la jouent
        n_pair = Counter()              # (A, B) → nb de decks qui jouent A et B

        for d in ds:
            cartes = sorted(set(d["main"]))   # présence, pas exemplaires ; trié pour que (A, B) soit toujours dans le même ordre
            # TODO : compter chaque carte
            for c in cartes:
                n_card[c] += 1
            # TODO : compter chaque paire avec combinations
            for a, b in combinations(cartes, 2):
                n_pair[(a, b)] += 1

        res = defaultdict(list)
        for (a, b), nab in n_pair.items():
            # TODO : appliquer le seuil de support
            if nab < min_support:
                continue
            # TODO : calculer le lift (attention au N !)
            p_ab = nab / N
            p_a = n_card[a] / N
            p_b = n_card[b] / N
            lift = p_ab / (p_a * p_b) if p_a * p_b > 0 else 0
            # TODO : le lift est symétrique → ajouter b à la liste de a ET a à la liste de b
            res[a].append((b, lift))
            res[b].append((a, lift))

        # TODO : trier chaque liste par lift décroissant, garder les k meilleures (combien ?)
        for a in res:
            res[a].sort(key=lambda x: -x[1])
            res[a] = res[a][:10]  # garder les 10 meilleures synergies
        # TODO : arrondir les lifts, ignorer les lifts ≤ 1 ? (à toi de voir)
        for a in res:
            res[a] = [[b, round(lift, 2)] for b, lift in res[a] if lift > 1]

        out[legend] = res
    return out


def battlefield_stats(decks: list[dict]) -> list[dict]:
    n = len(decks) or 1
    c = Counter(b for d in decks for b in set(d.get("battlefields", [])))
    return [{"name": b, "inclusion": round(k / n, 4)} for b, k in c.most_common()]


# ---------------------------------------------------------------- assemblage
def build() -> dict:
    decks = load_decks()
    archetypes = []
    for legend, ds in group_archetypes(decks).items():
        archetypes.append({
            "legend": legend,
            "label": legend,
            "n_decks": len(ds),
            "cards": card_stats(ds),
            "battlefields": battlefield_stats(ds),
        })
    archetypes.sort(key=lambda a: -a["n_decks"])
    return {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_decks": len(decks),
        "archetypes": archetypes,
        "synergies": synergies(decks),
        "roles": {},
        "prices": {},
    }


if __name__ == "__main__":
    meta = build()
    if meta["n_decks"] == 0:
        print("Aucun deck dans data/decks/ : meta.json non écrit (l'appli restera en mode heuristique).")
    else:
        OUT.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{meta['n_decks']} decks, {len(meta['archetypes'])} archétypes → {OUT}")
