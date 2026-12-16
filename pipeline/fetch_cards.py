"""Télécharge toutes les cartes Riftbound depuis l'API ouverte Riftcodex
et les enregistre dans data/cards.json (format brut de l'API).

Usage :  python pipeline/fetch_cards.py
Aucune dépendance externe (bibliothèque standard uniquement).
"""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

API = "https://api.riftcodex.com/cards"
OUT = Path(__file__).resolve().parent.parent / "data" / "cards.json"
PAGE_SIZE = 100  # maximum autorisé par l'API


def get(url: str, retries: int = 3) -> dict:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "forge-deckbuilder (projet perso)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as exc:  # réseau capricieux : on réessaie
            if attempt == retries - 1:
                raise
            print(f"  erreur ({exc}), nouvel essai…")
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("inaccessible")


def fetch_all() -> list[dict]:
    cards, page, pages = [], 1, 1
    while page <= pages:
        data = get(f"{API}?size={PAGE_SIZE}&page={page}")
        cards.extend(data.get("items", []))
        pages = data.get("pages", 1)
        print(f"page {page}/{pages} — {len(cards)} cartes")
        page += 1
        time.sleep(0.3)  # rester poli avec une API gratuite
    return cards


if __name__ == "__main__":
    cards = fetch_all()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(cards, ensure_ascii=False), encoding="utf-8")
    print(f"{len(cards)} cartes enregistrées dans {OUT}")
