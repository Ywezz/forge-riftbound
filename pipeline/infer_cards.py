"""Cartes PROVISOIRES déduites des decklists → data/cards_extra.json

Pour les cartes jouées en tournoi mais absentes de data/cards.json (dernière
extension pas encore dans l'API Riftcodex). Elles disparaissent d'elles-mêmes
dès que Riftcodex les ajoute : seules les cartes inconnues de cards.json sont écrites.

Ce que les decks permettent de déduire :
  - le type, d'après la zone : Légende, Champion choisi, runes, champs de bataille ;
    une carte du deck principal dont le nom commence par le nom d'un champion
    ("Ekko, ...") est comptée comme unité Champion ; sinon le type reste inconnu ;
  - les domaines d'une Légende : ceux des runes jouées avec elle ;
  - les domaines d'une autre carte : l'intersection des domaines des Légendes qui la
    jouent (une carte doit être dans les domaines de sa Légende). Si elle n'est jouée
    qu'avec une seule paire de domaines, il en reste deux : la vraie carte n'en a
    peut-être qu'un, donc l'appli sera trop prudente avec elle, jamais trop permissive ;
  - l'extension et le numéro, d'après l'identifiant TopDeck (data/topdeck_cards.json).
Restent inconnus : coût, puissance, texte, rareté, image, statut Signature.

Format : celui de l'API Riftcodex (comme cards.json), avec metadata.provisional = true.
Ces données viennent des decklists (privées) : le fichier reste dans le dépôt privé.

Usage :  python pipeline/infer_cards.py
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

from add_deck import CARDS_EXTRA, ROOT, existing_decks, legend_tags, load_book, norm

IDS = ROOT / "data" / "topdeck_cards.json"


def main() -> None:
    book = load_book(extra=False)  # cartes officielles seulement
    decks = [d for _, d in existing_decks() if d.get("legend") and d.get("main")]
    ids: dict = json.loads(IDS.read_text(encoding="utf-8")) if IDS.exists() else {}

    unknown = lambda n: book.get(n) is None  # noqa: E731
    zones: dict[str, Counter] = defaultdict(Counter)  # carte inconnue → zones où elle est jouée
    legend_runes: dict[str, Counter] = defaultdict(Counter)

    for d in decks:
        L = d["legend"]
        for r, k in (d.get("runes") or {}).items():
            c = book.get(r)
            for dom in (c["domains"] if c else []):
                legend_runes[L][dom] += k
        if unknown(L):
            zones[L]["Legend"] += 1
        if d.get("champion") and unknown(d["champion"]):
            zones[d["champion"]]["Champion"] += 1
        for n in d["main"]:
            if unknown(n) and n != d.get("champion"):
                zones[n]["Mainboard"] += 1
        for n in d.get("battlefields") or []:
            if unknown(n):
                zones[n]["Battlefield"] += 1
        for n in d.get("runes") or {}:
            if unknown(n):
                zones[n]["Rune"] += 1

    # Domaines et tags des Légendes (officielles ou déduites)
    def legend_info(name: str) -> tuple[list[str], set[str]]:
        c = book.get(name)
        if c and c["type"].lower() == "legend":
            return c["domains"], legend_tags(c)
        doms = [dom for dom, _ in legend_runes[name].most_common(2)]
        return doms, {norm(re.split(r"[,\-–]", name)[0])}

    champion_names = {t for d in decks for t in legend_info(d["legend"])[1]}

    def card_domains(name: str) -> list[str]:
        sets = [set(legend_info(d["legend"])[0]) for d in decks
                if name in d["main"] or name == d.get("champion")]
        inter = set.intersection(*sets) if sets else set()
        return sorted(inter)

    out, stats = [], Counter()
    for name, z in sorted(zones.items()):
        if z["Legend"]:
            typ, sup = "Legend", None
            doms, tags = legend_info(name)
            tags = sorted({re.split(r"[,\-–]", name)[0].strip()})
        elif z["Battlefield"]:
            typ, sup, doms, tags = "Battlefield", None, ["Colorless"], []
        elif z["Rune"]:
            typ, sup, doms, tags = "Rune", "Basic", [w for w in name.split() if w != "Rune"][:1], []
        else:
            prefix = re.split(r"[,\-–]", name)[0].strip()
            is_champ = z["Champion"] > 0 or (("," in name or " - " in name) and norm(prefix) in champion_names)
            typ, sup = ("Unit", "Champion") if is_champ else ("", None)
            doms = card_domains(name)
            tags = [prefix] if is_champ else []
        stats[typ or "inconnu"] += 1
        tid = ids.get(name, "")
        set_id, num = (tid.split("-", 1) + [""])[:2] if tid else ("", "")
        out.append({
            "id": f"provisoire-{tid or norm(name).replace(' ', '-')}",
            "name": name,
            "riftbound_id": tid.lower() or None,
            "collector_number": int(num) if num.isdigit() else None,
            "attributes": {"energy": None, "might": None, "power": None},
            "classification": {"type": typ, "supertype": sup, "rarity": None, "domain": doms},
            "text": {"rich": "", "plain": "", "flavour": None},
            "set": {"set_id": set_id or None, "label": f"{set_id or 'Extension inconnue'} (provisoire)"},
            "media": {},
            "tags": tags,
            "metadata": {"provisional": True, "source": "déduit des decklists TopDeck.gg",
                         "decks": sum(z.values())},
            "new": True,
        })

    CARDS_EXTRA.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(out)} carte(s) provisoire(s) → {CARDS_EXTRA.relative_to(ROOT)} : {dict(stats)}")
    uncertain = sum(1 for c in out if c["classification"]["type"] not in ("Legend", "Battlefield", "Rune")
                    and len(c["classification"]["domain"]) > 1)
    if uncertain:
        print(f"  dont {uncertain} avec plusieurs domaines possibles (jouées avec une seule paire de domaines)")


if __name__ == "__main__":
    main()
