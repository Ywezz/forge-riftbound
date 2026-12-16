"""Récupération des decklists de tournoi via l'API TopDeck.gg → data/decks/topdeck_*.json

Données fournies par TopDeck.gg — https://topdeck.gg
Source autorisée : API officielle, gratuite (Developer Terms de TopDeck.gg).
Conditions à respecter :
  - afficher « Data provided by TopDeck.gg » avec un lien là où les données apparaissent ;
  - garder la clé secrète (secret GitHub TOPDECK_API_KEY, jamais dans le code ni l'appli) ;
  - aucun usage commercial ; ne garder que les données utiles : AUCUN pseudo ni
    identifiant de joueur n'est enregistré, seulement le classement et le deck ;
  - 5 recherches de tournois par minute au maximum (ce script en fait une seule).
RiftDecks.com, lui, refuse la récupération automatique : ne pas l'utiliser.

Un fichier par tournoi : data/decks/topdeck_<date>_<TID>.json, liste de decks au
format décrit en tête de build_meta.py, avec ces champs en plus :
  "source": "topdeck.gg", "tid": identifiant du tournoi,
  "players": nombre de joueurs classés, "top_cut": taille du top cut (0 = aucun),
  "wins", "losses", "draws", "win_rate": résultats du joueur,
  "unknown_cards": cartes absentes de data/cards.json et de data/cards_extra.json
                   (extension pas encore dans l'API Riftcodex), gardées avec l'orthographe de TopDeck.
Les identifiants TopDeck de ces cartes inconnues (ex. "RAD-032" : extension et numéro)
sont gardés dans data/topdeck_cards.json, pour infer_cards.py.
"placement" = rang dans le classement final renvoyé par l'API (1 = vainqueur).

Les tournois récents sont réécrits à chaque passage (decks publiés en retard) ;
les plus anciens ne sont plus touchés une fois enregistrés.

Usage :
  python pipeline/fetch_decks.py                   les 14 derniers jours
  python pipeline/fetch_decks.py 365               rattrapage sur un an
  python pipeline/fetch_decks.py 90 --relire       relit aussi les tournois déjà enregistrés
Clé : variable d'environnement TOPDECK_API_KEY. Bibliothèque standard uniquement.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from add_deck import DECKS_DIR, MAIN_SIZE, MAX_COPIES, RUNES, BATTLEFIELDS, ROOT, load_book  # noqa: E402

API = "https://topdeck.gg/api/v2/tournaments"
REFRESH_DAYS = 14  # un tournoi plus récent que ça est réécrit à chaque passage
IDS = ROOT / "data" / "topdeck_cards.json"  # {nom de carte inconnue: identifiant TopDeck}


def query(days: int) -> list[dict]:
    key = os.environ.get("TOPDECK_API_KEY", "").strip()
    if not key:
        raise SystemExit("TOPDECK_API_KEY absente : rien à récupérer.")
    body = {"game": "Riftbound", "format": "Constructed", "last": days,
            "columns": ["decklist", "wins", "draws", "losses", "winRate"]}
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": key, "Content-Type": "application/json",
                 "User-Agent": "forge-deckbuilder (projet perso)"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                time.sleep(65)  # limite : 5 requêtes par minute
                continue
            raise SystemExit(f"TopDeck.gg : HTTP {e.code} {e.read()[:200].decode(errors='replace')}")
        except urllib.error.URLError as e:
            if attempt == 2:
                raise SystemExit(f"TopDeck.gg inaccessible : {e}")
            time.sleep(10)
    raise SystemExit("TopDeck.gg inaccessible")


def convert(obj: dict, book, ids: dict | None = None) -> tuple[dict | None, str]:
    """deckObj de TopDeck → deck au format build_meta (sans date ni tournoi). Renvoie (deck, raison du refus).
    Si ids est donné, y note l'identifiant TopDeck de chaque carte inconnue."""
    unknown: set[str] = set()

    def name(n: str, v: dict | None) -> str:
        c = book.get(n)
        if c is None:
            unknown.add(n)
            if ids is not None and (v or {}).get("id"):
                ids[n] = v["id"]
            return n
        return c["name"]

    def zone(z: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for n, v in (obj.get(z) or {}).items():
            k = name(n, v)
            out[k] = out.get(k, 0) + int((v or {}).get("count", 0))
        return out

    legends, champs = zone("Legend"), zone("Champion")
    if len(legends) != 1 or len(champs) != 1:
        return None, "Légende ou Champion manquant"
    main = zone("Mainboard")
    champion = next(iter(champs))
    for n, k in champs.items():  # le Champion choisi fait partie des 40 cartes
        main[n] = main.get(n, 0) + k
    runes, bfs = zone("Runes"), zone("Battlefields")

    if sum(main.values()) != MAIN_SIZE:
        return None, f"deck principal ≠ {MAIN_SIZE} cartes"
    if any(k > MAX_COPIES for k in main.values()):
        return None, f"plus de {MAX_COPIES} exemplaires"
    if sum(runes.values()) != RUNES:
        return None, f"runes ≠ {RUNES}"
    if len(bfs) != BATTLEFIELDS:
        return None, f"champs de bataille ≠ {BATTLEFIELDS}"

    deck = {
        "legend": next(iter(legends)),
        "champion": champion,
        "main": dict(sorted(main.items(), key=lambda kv: (-kv[1], kv[0]))),
        "runes": dict(sorted(runes.items())),
        "battlefields": sorted(bfs),
    }
    if unknown:
        deck["unknown_cards"] = sorted(unknown)
    return deck, ""


def write(path: Path, decks: list[dict]) -> None:
    # Un deck par ligne : fichier compact et diffs lisibles.
    path.write_text("[\n" + ",\n".join(json.dumps(d, ensure_ascii=False) for d in decks) + "\n]\n",
                    encoding="utf-8")


def main(days: int, reread: bool = False) -> None:
    book = load_book()
    ids: dict = json.loads(IDS.read_text(encoding="utf-8")) if IDS.exists() else {}
    tournaments = query(days)
    today = date.today()
    refused: Counter = Counter()
    unknown_all: Counter = Counter()
    n_files = n_decks = n_skip = 0

    for t in tournaments:
        if t.get("isTeamEvent") or t.get("isLeague"):
            continue
        d = datetime.fromtimestamp(t.get("startDate", 0), tz=timezone.utc).date()
        path = DECKS_DIR / f"topdeck_{d.isoformat()}_{t['TID']}.json"
        if path.exists() and (today - d).days > REFRESH_DAYS and not reread:
            n_skip += 1
            continue
        standings = t.get("standings") or []
        decks = []
        for rank, s in enumerate(standings, 1):
            if not s.get("deckObj"):
                continue
            deck, why = convert(s["deckObj"], book, ids)
            if deck is None:
                refused[why] += 1
                continue
            unknown_all.update(deck.get("unknown_cards", []))
            decks.append({
                "date": d.isoformat(),
                "event": t.get("tournamentName", ""),
                "placement": rank,
                **deck,
                "source": "topdeck.gg",
                "tid": t["TID"],
                "players": len(standings),
                "top_cut": t.get("topCut", 0) or 0,
                "wins": s.get("wins"), "losses": s.get("losses"), "draws": s.get("draws"),
                "win_rate": s.get("winRate"),
            })
        if decks:
            write(path, decks)
            n_files += 1
            n_decks += len(decks)

    IDS.write_text(json.dumps(dict(sorted(ids.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(tournaments)} tournoi(s) sur {days} jours → {n_decks} deck(s) dans {n_files} fichier(s)"
          f" ({n_skip} tournoi(s) déjà enregistrés, non relus)")
    if refused:
        print("Decks écartés :", dict(refused))
    if unknown_all:
        print(f"{len(unknown_all)} carte(s) absente(s) de cards.json, ex. :", [n for n, _ in unknown_all.most_common(8)])
    print("Données fournies par TopDeck.gg — https://topdeck.gg")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(int(args[0]) if args else REFRESH_DAYS, reread="--relire" in sys.argv)
