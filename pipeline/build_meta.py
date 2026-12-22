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
  "generated": "...", "n_decks": 123, "since": "AAAA-MM-JJ",   # decks pris à partir de cette date (DEBUT_META)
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


# Méta calculé sur les decks joués depuis le dernier ban (choix de Flo) :
# c'est la fenêtre évaluée dans evaluate.py (recouvrement 0,767 contre 0,533 pour la référence).
# À changer au prochain ban ou à la prochaine extension.
DEBUT_META = "2026-11-23"
# Début de l'extension en cours (Radiance) : fenêtre « avant le ban » de analyse_ban.py.
DEBUT_EXTENSION = "2026-10-23"

# Petites Légendes (moins de MIN_RECENTS decks depuis DEBUT_META) : complétées par les decks plus anciens,
# comptés POIDS_ANCIEN chacun. Mesuré dans evaluate.py (evaluer_complement) : 30,4 cartes justes sur 40 avec 0,1,
# contre 28,6 avec les récents seuls et 18,1 pour la référence globale (101 decks de test).
MIN_RECENTS = 20
POIDS_ANCIEN = 0.1
# Remplacer les cartes bannies des anciens decks par les remplaçantes observées (analyse_ban.py) ?
# Mesuré : pas de gain (32,2 cartes / 40 contre 32,4 sans, sur les 33 decks de test concernés) → désactivé.
REMPLACER_BANNIES = False
# Poids de chaque deck × taux_lisse ** ALPHA_VICTOIRES (les decks qui gagnent comptent plus).
# Mesuré (evaluate.py, evaluer_victoires) : +0,25 carte / 40 sur 183 decks de test (55 mieux, 29 moins bien),
# alors qu'alpha = 16 fait moins bien. Choisi parmi 6 valeurs testées : « modéré aide », pas « 4 est optimal ».
# Appliqué seulement aux Légendes avec au moins MIN_RECENTS decks récents (voir stats_legende).
ALPHA_VICTOIRES = 4

# Cartes bannies le 23/11/2026 (liste confirmée par Flo).
BANNIS = {"Zhonya's Hourglass", "Stellacorn Herder", "Rhasa the Sunderer", "Riven, Broken Blade",
          "Brynhir Thundersong", "Nocturne - Horrifying", "Baited Hook", "Dazzling Aurora"}


# ---------------------------------------------------------------- à améliorer
def taux_lisse(deck, a=1, b=2):
    """Taux de victoire lissé : (victoires + a) / (parties + b).
    Tire les petits échantillons vers 50 % : 3-0 → 80 %, 7-1 → 80 %, 0-0 → 50 %.
    ⚠️ Usage interne seulement (poids) : un taux de victoire ne doit jamais être affiché ni publié."""
    v = deck.get("wins") or 0
    parties = v + (deck.get("losses") or 0) + (deck.get("draws") or 0)
    return (v + a) / (parties + b)


def deck_weight(deck, debut=DEBUT_META, poids_ancien=1.0, alpha=0.0):
    """Poids d'un deck : 1 s'il est joué à partir de `debut`, sinon poids_ancien,
    multiplié par taux_lisse ** alpha (alpha = 0 : le bilan ne compte pas).
    Avec les valeurs par défaut, tous les decks comptent pareil."""
    w = 1.0 if deck["date"] >= debut else poids_ancien
    if alpha:
        w *= taux_lisse(deck) ** alpha
    return w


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


def card_stats(decks: list[dict], debut: str = DEBUT_META, poids_ancien: float = 1.0,
               alpha: float = 0.0) -> list[dict]:
    """Taux d'inclusion pondéré et nombre moyen d'exemplaires par carte.
    Poids de chaque deck : deck_weight(d, debut, poids_ancien, alpha). Les decks de poids 0 sont ignorés."""
    decks = [d for d in decks if deck_weight(d, debut, poids_ancien, alpha) > 0]
    w_total = sum(deck_weight(d, debut, poids_ancien, alpha) for d in decks) or 1.0
    incl: Counter = Counter()
    copies: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for d in decks:
        w = deck_weight(d, debut, poids_ancien, alpha)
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


def synergies(decks: list[dict], min_support: float = 0.2, min_count: int = 5) -> dict[str, dict[str, list[list]]]:
    """Lift calculé par Légende, présence, lift minimum 1.2, 10 partenaires maximum.
    Seuil relatif : une paire doit apparaître dans au moins max(min_count, min_support × N) decks,
    N = nombre de decks de la Légende (ex. 0.2 × 50 = 10 decks ; plancher de 5 pour les petites Légendes)."""
    out = {}
    groups: dict[str, list[dict]] = defaultdict(list)
    for d in decks:
        groups[d["legend"]].append(d)
    for legend, ds in groups.items():
        N = len(ds)                     # nombre de decks de cette Légende
        seuil = max(min_count, math.ceil(min_support * N))
        n_card = Counter()              # carte → nb de decks qui la jouent
        n_pair = Counter()              # (A, B) → nb de decks qui jouent A et B

        for d in ds:
            cartes = sorted(set(d["main"]))   # présence, pas exemplaires ; trié pour que (A, B) soit toujours dans le même ordre
            for c in cartes:
                n_card[c] += 1
            for a, b in combinations(cartes, 2):
                n_pair[(a, b)] += 1

        res = defaultdict(list)
        for (a, b), nab in n_pair.items():
            if nab < seuil:
                continue
            p_ab = nab / N
            p_a = n_card[a] / N
            p_b = n_card[b] / N
            lift = p_ab / (p_a * p_b) if p_a * p_b > 0 else 0
            res[a].append((b, lift))
            res[b].append((a, lift))

        for a in res:
            res[a].sort(key=lambda x: -x[1])
            res[a] = res[a][:10]  # garder les 10 meilleures synergies
        for a in res:
            res[a] = [[b, round(lift, 2)] for b, lift in res[a] if lift > 1.2]

        out[legend] = res
    return out


def battlefield_stats(decks: list[dict]) -> list[dict]:
    n = len(decks) or 1
    c = Counter(b for d in decks for b in set(d.get("battlefields", [])))
    return [{"name": b, "inclusion": round(k / n, 4)} for b, k in c.most_common()]


# ---------------------------------------------------------------- assemblage
def reecrire_deck(deck, remplacantes, est_legale_pour):
    """Copie du deck où chaque carte bannie devient sa première remplaçante observée
    légale pour la Légende et absente du deck (mêmes exemplaires). Sans remplaçante : retirée."""
    main = {c: k for c, k in deck["main"].items() if c not in BANNIS}
    for carte, k in deck["main"].items():
        if carte not in BANNIS:
            continue
        for r in remplacantes.get(carte, []):
            if r not in main and est_legale_pour(r):
                main[r] = min(3, k)
                break
    return {**deck, "main": main}


def stats_legende(decks_legende, debut=DEBUT_META, min_recents=20, poids_ancien=0.3,
                  remplacantes=None, est_legale_pour=None, alpha=0.0):
    """Stats d'UNE Légende : decks récents seuls s'il y en a assez, sinon complétés par les anciens
    (poids poids_ancien). Avec `remplacantes` (carte bannie → remplaçantes observées), les cartes bannies
    des anciens decks sont remplacées au lieu d'être retirées. Les cartes bannies sont retirées dans tous les cas."""
    recents = [d for d in decks_legende if d["date"] >= debut]
    if len(recents) >= min_recents:
        stats = card_stats(recents, debut, alpha=alpha)
    else:
        if remplacantes:
            ok = est_legale_pour or (lambda nom: True)
            decks_legende = [d if d["date"] >= debut else reecrire_deck(d, remplacantes, ok)
                             for d in decks_legende]
        # alpha seulement pour les Légendes avec assez de decks récents : sur les petites Légendes,
        # alpha = 4 fait moins bien (30,0 cartes / 40 contre 30,4 sur 101 decks de test) — trop peu de decks à pondérer.
        stats = card_stats(decks_legende, debut=debut, poids_ancien=poids_ancien)
    return [c for c in stats if c["name"] not in BANNIS]


def build(debut: str = DEBUT_META, min_recents: int = MIN_RECENTS, poids_ancien: float = POIDS_ANCIEN,
          alpha: float = ALPHA_VICTOIRES) -> dict:
    tous = load_decks()
    decks = [d for d in tous if d.get("date", "") >= debut]          # decks récents (depuis le ban)
    # Remplaçantes observées : avant = début de l'extension → ban ; après = ban → aujourd'hui
    # (la fenêtre « après » grandit toute seule avec les nouveaux decks).
    from analyse_ban import remplacantes_observees                  # import ici : analyse_ban importe build_meta
    from add_deck import load_book, est_legale
    remplacantes = (remplacantes_observees(tous, (DEBUT_EXTENSION, debut), (debut, "9999-12-31"))
                    if REMPLACER_BANNIES else {})
    book = load_book()
    archetypes = []
    for legend, ds in group_archetypes(tous).items():
        recents = [d for d in ds if d["date"] >= debut]
        complement = len(recents) < min_recents
        arch = {
            "legend": legend,
            "label": legend,
            "n_decks": len(recents),                                  # decks récents
            "cards": stats_legende(ds, debut, min_recents, poids_ancien, remplacantes,
                                   lambda nom, lg=legend: est_legale(nom, lg, book), alpha),
            # champs de bataille : decks récents s'il y en a assez, sinon tous (sans pondération)
            "battlefields": battlefield_stats(ds if complement else recents),
        }
        if complement:
            arch["n_anciens"] = len(ds) - len(recents)                # decks d'avant `debut`
            arch["poids_ancien"] = poids_ancien
        if arch["cards"]:
            archetypes.append(arch)
    archetypes.sort(key=lambda a: (-a["n_decks"], -a.get("n_anciens", 0)))
    return {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_decks": len(decks),
        "since": debut,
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
