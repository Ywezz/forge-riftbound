"""Exploration de l'API TopDeck.gg pour Riftbound (lecture seule, rien n'est écrit).

But : voir à quoi ressemblent vraiment les decklists Riftbound renvoyées par
l'API avant d'écrire fetch_decks.py : combien de tournois, combien de decks
publics, texte ou lien, structure de deckObj, Légende (champ leader).

N'affiche AUCUNE donnée personnelle : ni pseudo, ni identifiant de joueur.
Seulement le nom du tournoi, les dates, les classements et le contenu des decks.

Clé API : variable d'environnement TOPDECK_API_KEY (secret GitHub du dépôt).
Usage :  TOPDECK_API_KEY=... python pipeline/explore_topdeck.py [jours]
Données fournies par TopDeck.gg — https://topdeck.gg
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlparse

API = "https://topdeck.gg/api/v2/tournaments"


def post(body: dict) -> list[dict]:
    key = os.environ.get("TOPDECK_API_KEY", "").strip()
    if not key:
        raise SystemExit("TOPDECK_API_KEY absente")
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": key, "Content-Type": "application/json",
                 "User-Agent": "forge-deckbuilder (projet perso)"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"HTTP {e.code} : {e.read()[:300].decode(errors='replace')}")


def kind(decklist) -> str:
    if not decklist:
        return "aucun"
    s = str(decklist).strip()
    if s.startswith("http"):
        return "lien " + urlparse(s).netloc
    return "texte"


def main(days: int) -> None:
    ts = post({"game": "Riftbound", "format": "Constructed", "last": days,
               "columns": ["decklist", "wins", "draws", "losses", "winRate"]})
    print(f"{len(ts)} tournoi(s) Riftbound Constructed sur les {days} derniers jours\n")
    kinds, objkeys, leaders, sizes = Counter(), Counter(), Counter(), []
    samples_txt, samples_obj = [], []
    for t in ts:
        st = t.get("standings") or []
        sizes.append(len(st))
        k = Counter(kind(s.get("decklist")) for s in st)
        kinds.update(k)
        for s in st:
            if s.get("leader"):
                leaders[s["leader"]] += 1
            if s.get("deckObj"):
                objkeys[tuple(sorted(s["deckObj"]))] += 1
                if len(samples_obj) < 2:
                    samples_obj.append((s.get("standing"), s["deckObj"]))
            if kind(s.get("decklist")) == "texte" and len(samples_txt) < 2:
                samples_txt.append((s.get("standing"), s["decklist"]))
        d = datetime.fromtimestamp(t.get("startDate", 0), tz=timezone.utc).date()
        print(f"  {d}  {t.get('tournamentName', '?')[:50]:50}  joueurs={len(st):4}  "
              f"topCut={t.get('topCut', '?')}  decks={dict(k)}")

    print("\nTailles des tournois :", sorted(sizes, reverse=True)[:30])
    print("Type de decklist :", dict(kinds))
    print("Clés de deckObj :", dict(objkeys))
    print("Champs d'une ligne de classement :",
          sorted({k for t in ts for s in (t.get('standings') or []) for k in s} - {"name", "id"}))
    print("Légendes les plus fréquentes :", leaders.most_common(15))
    for pos, txt in samples_txt:
        print(f"\n--- exemple de decklist texte (classement {pos}) ---\n{str(txt)[:1500]}")
    for pos, obj in samples_obj:
        print(f"\n--- exemple de deckObj (classement {pos}) ---\n{json.dumps(obj, ensure_ascii=False, indent=1)[:2500]}")
    print("\nDonnées fournies par TopDeck.gg — https://topdeck.gg")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 60)
