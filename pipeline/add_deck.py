"""Saisie manuelle de decklists de tournoi → data/decks/*.json

Tu écris (ou colles) une decklist en texte, le script :
  - reconnaît chaque carte dans data/cards.json, même mal orthographiée à la
    casse, aux accents ou à la ponctuation près ("Vi, Destructive" = "Vi - Destructive"),
    et propose les noms proches en cas de faute de frappe ;
  - range chaque carte selon son type (Légende, deck principal, runes, champs de bataille) ;
  - vérifie les règles de construction (règle 103) ;
  - écrit le deck au format attendu par build_meta.py, avec les noms de cartes
    écrits d'une seule façon (celle de l'appli), pour que les comptages ne se
    dispersent pas entre plusieurs orthographes.

Format du texte : voir pipeline/modele_deck.txt. Plusieurs decks peuvent se
suivre dans un même fichier, séparés par une ligne "---".

Usage :
  python pipeline/add_deck.py mes_decks.txt            vérifie puis enregistre
  python pipeline/add_deck.py mes_decks.txt --essai    vérifie sans rien écrire
  python pipeline/add_deck.py mes_decks.txt --force    enregistre malgré les erreurs
  python pipeline/add_deck.py --verifier               revérifie tout data/decks/*.json

Bibliothèque standard uniquement.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CARDS = ROOT / "data" / "cards.json"
CARDS_EXTRA = ROOT / "data" / "cards_extra.json"  # cartes provisoires déduites des decks (infer_cards.py), privé
DECKS_DIR = ROOT / "data" / "decks"

MAIN_SIZE, RUNES, MAX_COPIES, BATTLEFIELDS = 40, 12, 3, 3

# Clés acceptées pour les infos du tournoi (en français ou en anglais).
KEYS = {
    "date": "date",
    "event": "event", "evenement": "event", "tournoi": "event",
    "placement": "placement", "place": "placement", "classement": "placement", "rang": "placement",
    "champion": "champion", "champion choisi": "champion", "chosen champion": "champion",
    "source": "source",
}
# Titres de section qu'on trouve dans les exports de decklists : ignorés
# (ou, s'ils sont suivis d'un nom, "Legend: Nom", la carte est lue).
HEADERS = {"main", "main deck", "deck", "deck principal", "legend", "legende", "runes", "rune deck",
           "battlefields", "battlefield", "champs de bataille", "champion", "champions", "chosen champion",
           "units", "unites", "spells", "sorts", "gear", "equipements", "signature", "sideboard"}


# ---------------------------------------------------------------- noms de cartes
def norm(s: str) -> str:
    """Même normalisation que norm() dans index.html."""
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


SUFFIX = re.compile(r"\s*\([^()]*\)\s*$")  # "(Metal)", "(Alternate Art)", "(Signature)"…


class CardBook:
    """Les cartes, une seule entrée par nom, choisie comme le fait l'appli (ingestCards)."""

    def __init__(self, raw: list[dict]):
        self.by_key: dict[str, dict] = {}
        for x in raw:
            cl, md = x.get("classification") or {}, x.get("metadata") or {}
            name = SUFFIX.sub("", x["name"])
            alt = bool(md.get("alternate_art") or md.get("overnumbered") or md.get("signature")) or name != x["name"]
            card = {
                "name": name, "alt": alt,
                "type": cl.get("type") or "", "supertype": cl.get("supertype") or "",
                "domains": cl.get("domain") or [], "tags": x.get("tags") or [],
            }
            k = norm(name)
            cur = self.by_key.get(k)
            if cur is None or (cur["alt"] and not alt):
                self.by_key[k] = card

    def add_missing(self, raw: list[dict]) -> int:
        """Ajoute des cartes (provisoires) seulement si leur nom n'existe pas déjà."""
        before = len(self.by_key)
        extra = CardBook(raw)
        for k, c in extra.by_key.items():
            self.by_key.setdefault(k, c)
        return len(self.by_key) - before

    def get(self, name: str) -> dict | None:
        return self.by_key.get(norm(SUFFIX.sub("", name)))

    def suggest(self, name: str) -> list[str]:
        keys = difflib.get_close_matches(norm(name), self.by_key.keys(), n=3, cutoff=0.6)
        return [self.by_key[k]["name"] for k in keys]


def load_book(extra: bool = True) -> CardBook:
    """Cartes de data/cards.json, plus (si extra) les cartes provisoires de data/cards_extra.json."""
    if not CARDS.exists():
        raise SystemExit("data/cards.json introuvable : lance d'abord python pipeline/fetch_cards.py")
    book = CardBook(json.loads(CARDS.read_text(encoding="utf-8")))
    if extra and CARDS_EXTRA.exists():
        book.add_missing(json.loads(CARDS_EXTRA.read_text(encoding="utf-8")))
    return book


# ---------------------------------------------------------------- lecture du texte
QTY_FIRST = re.compile(r"^(\d+)\s*[x×]?\s+(.+)$", re.I)   # "3 Nom", "3x Nom", "3 x Nom"
QTY_X_FIRST = re.compile(r"^[x×](\d+)\s+(.+)$", re.I)     # "x3 Nom"
QTY_LAST = re.compile(r"^(.+?)\s+[x×]\s*(\d+)$", re.I)     # "Nom x3"


def split_blocks(text: str) -> list[list[tuple[int, str]]]:
    """Découpe le texte en decks (séparateur : une ligne '---'). Garde les numéros de ligne."""
    blocks, cur = [], []
    for i, line in enumerate(text.splitlines(), 1):
        if re.fullmatch(r"\s*-{3,}\s*", line):
            blocks.append(cur)
            cur = []
        else:
            cur.append((i, line))
    blocks.append(cur)
    return [b for b in blocks if any(l.strip() and not l.strip().startswith("#") for _, l in b)]


def parse_block(lines: list[tuple[int, str]], book: CardBook) -> tuple[dict, list[str], list[str]]:
    """Texte d'un deck → (deck au format build_meta, erreurs, avertissements)."""
    errors: list[str] = []
    info: dict = {}
    entries: list[tuple[int, dict, int]] = []  # (ligne, carte, quantité)

    for no, raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Infos du tournoi : "clé: valeur"
        m = re.match(r"^([^:]+):\s*(.*)$", line)
        if m and norm(m.group(1)) in KEYS and m.group(2).strip():
            info[KEYS[norm(m.group(1))]] = m.group(2).strip()
            continue
        if m and norm(re.sub(r"\(\d+\)", "", m.group(1))) in HEADERS:
            line = m.group(2).strip()          # "Legend: Nom" → "Nom" ; "Runes:" → rien
            if not line:
                continue
        elif norm(re.sub(r"\(\d+\)", "", line)) in HEADERS:
            continue                           # "Main Deck", "Runes (12)"
        # Carte : "3 Nom", "3x Nom", "x3 Nom", "Nom x3", ou "Nom" seul (= 1)
        m = QTY_FIRST.match(line) or QTY_X_FIRST.match(line)
        if m:
            qty, name = int(m.group(1)), m.group(2)
        elif (m := QTY_LAST.match(line)):
            name, qty = m.group(1), int(m.group(2))
        else:
            qty, name = 1, line
        card = book.get(name)
        if card is None:
            sug = book.suggest(name)
            errors.append(f"ligne {no} : carte inconnue « {name} »"
                          + (f" — voulais-tu dire : {' / '.join(sug)} ?" if sug else ""))
            continue
        if qty <= 0:
            errors.append(f"ligne {no} : quantité invalide pour « {card['name']} »")
            continue
        entries.append((no, card, qty))

    deck = {}
    # date
    d = info.get("date", "")
    try:
        deck["date"] = date.fromisoformat(d).isoformat()
    except ValueError:
        errors.append(f"date manquante ou invalide (« {d} ») : écrire par ex. date: 2026-11-30")
    if info.get("event"):
        deck["event"] = info["event"]
    if info.get("placement"):
        if info["placement"].isdigit() and int(info["placement"]) > 0:
            deck["placement"] = int(info["placement"])
        else:
            errors.append(f"placement invalide (« {info['placement']} ») : un nombre entier, 1 = vainqueur")
    if info.get("source"):
        deck["source"] = info["source"]

    # Rangement par type
    legends, main, runes, bfs = [], {}, {}, []
    for no, c, q in entries:
        t = c["type"].lower()
        if c["supertype"].lower() == "token":
            errors.append(f"ligne {no} : « {c['name']} » est un jeton, il ne se met pas dans un deck")
        elif t == "legend":
            legends.append(c)
        elif t == "rune":
            runes[c["name"]] = runes.get(c["name"], 0) + q
        elif t == "battlefield":
            bfs.extend([c["name"]] * q)
        else:
            main[c["name"]] = main.get(c["name"], 0) + q

    legend = None
    if len({c["name"] for c in legends}) == 1:
        legend = legends[0]
        deck["legend"] = legend["name"]
    elif not legends:
        errors.append("aucune Légende dans la liste")
    else:
        errors.append("plusieurs Légendes : " + ", ".join(sorted({c["name"] for c in legends})))

    # Champion choisi
    champion = None
    if info.get("champion"):
        champion = book.get(info["champion"])
        if champion is None:
            sug = book.suggest(info["champion"])
            errors.append(f"champion inconnu « {info['champion']} »" + (f" — voulais-tu dire : {' / '.join(sug)} ?" if sug else ""))
    elif legend:
        cands = [n for n in main if is_champion_for(book.get(n), legend)]
        if len(cands) == 1:
            champion = book.get(cands[0])
        elif not cands:
            errors.append("aucun Champion de la Légende dans le deck principal")
        else:
            errors.append("plusieurs Champions possibles (" + ", ".join(cands) + ") : ajoute une ligne « champion: Nom »")
    if champion:
        deck["champion"] = champion["name"]

    deck["main"] = dict(sorted(main.items(), key=lambda kv: (-kv[1], kv[0])))
    deck["runes"] = dict(sorted(runes.items()))
    deck["battlefields"] = bfs

    e, w = check_deck(deck, book)
    # Pas de doublon avec les messages plus précis déjà donnés à la lecture.
    if "date" not in deck:
        e = [x for x in e if x != "date manquante ou invalide"]
    if "champion" not in deck and any("hampion" in x for x in errors):
        e = [x for x in e if x != "champion choisi manquant"]
    return deck, errors + e, w


# ---------------------------------------------------------------- règles (règle 103)
def legend_tags(legend: dict) -> set[str]:
    return {norm(t) for t in legend["tags"]} or {norm(re.split(r"[,\-–]", legend["name"])[0])}


def is_champion_for(card: dict | None, legend: dict) -> bool:
    return bool(card) and card["type"].lower() == "unit" and card["supertype"].lower() == "champion" \
        and bool({norm(t) for t in card["tags"]} & legend_tags(legend))


def in_domains(card: dict, legend: dict) -> bool:
    allowed = {norm(d) for d in legend["domains"]} | {"colorless"}
    return all(norm(d) in allowed for d in card["domains"])


def est_legale(nom, legende, book):
    """Vrai si la carte peut aller dans le deck principal de cette Légende (règle 103)."""
    c = book.get(nom)
    L = book.get(legende)
    if c is None or L is None:
        return True          # carte inconnue de la base : on la laisse (elle a été jouée en tournoi)
    if c["type"].lower() in ("legend", "rune", "battlefield") or c["supertype"].lower() == "token":
        return False         # pas une carte du deck principal
    if not in_domains(c, L):
        return False         # hors des domaines de la Légende (Colorless toujours accepté)
    if c["supertype"].lower() == "signature" and not ({norm(t) for t in c["tags"]} & legend_tags(L)):
        return False         # carte Signature d'une autre Légende
    return True


def check_deck(deck: dict, book: CardBook) -> tuple[list[str], list[str]]:
    """Vérifie un deck déjà au format JSON. Renvoie (erreurs, avertissements)."""
    errors, warns = [], []

    tolerated = set(deck.get("unknown_cards") or [])  # cartes pas encore dans cards.json (decks TopDeck)

    def card_of(name: str, zone: str) -> dict | None:
        c = book.get(name)
        if c is None:
            if name not in tolerated:
                errors.append(f"{zone} : carte inconnue « {name} »")
        elif c["name"] != name:
            errors.append(f"{zone} : écrire « {c['name']} » et non « {name} » (sinon les statistiques comptent deux cartes)")
        return c

    try:
        d = date.fromisoformat(deck.get("date", ""))
        if d > date.today():
            warns.append(f"date dans le futur ({d})")
    except (TypeError, ValueError):
        errors.append("date manquante ou invalide")
    if "placement" not in deck:
        warns.append("pas de placement (facultatif, mais utile pour pondérer les résultats)")

    legend = card_of(deck["legend"], "Légende") if deck.get("legend") else None
    if legend and legend["type"].lower() != "legend":
        errors.append(f"« {legend['name']} » n'est pas une Légende")
        legend = None

    main = deck.get("main") or {}
    total = sum(main.values())
    if total != MAIN_SIZE:
        errors.append(f"deck principal : {total} cartes au lieu de {MAIN_SIZE}")
    for name, q in main.items():
        c = card_of(name, "deck principal")
        if q > MAX_COPIES:
            errors.append(f"« {name} » : {q} exemplaires (maximum {MAX_COPIES})")
        if not c or not legend:
            continue
        if c["type"].lower() in ("legend", "rune", "battlefield") or c["supertype"].lower() == "token":
            errors.append(f"« {name} » ({c['type']}) n'a pas sa place dans le deck principal")
        elif not in_domains(c, legend):
            errors.append(f"« {name} » ({'/'.join(c['domains'])}) hors des domaines de la Légende ({'/'.join(legend['domains'])})")
        if c["supertype"].lower() == "signature" and not ({norm(t) for t in c["tags"]} & legend_tags(legend)):
            errors.append(f"« {name} » est une carte Signature d'une autre Légende")

    champ = deck.get("champion")
    if not champ:
        errors.append("champion choisi manquant")
    else:
        c = card_of(champ, "champion")
        if c and champ not in main:
            errors.append(f"le champion « {champ} » doit faire partie du deck principal")
        if c and legend and not is_champion_for(c, legend):
            errors.append(f"« {champ} » n'est pas un Champion de la Légende {legend['name']}")

    runes = deck.get("runes") or {}
    if sum(runes.values()) != RUNES:
        errors.append(f"runes : {sum(runes.values())} au lieu de {RUNES}")
    for name in runes:
        c = card_of(name, "runes")
        if c and c["type"].lower() != "rune":
            errors.append(f"« {name} » n'est pas une rune")
        elif c and legend and not in_domains(c, legend):
            errors.append(f"rune « {name} » hors des domaines de la Légende")

    bfs = deck.get("battlefields") or []
    if len(bfs) != BATTLEFIELDS or len(set(bfs)) != len(bfs):
        errors.append(f"champs de bataille : il en faut {BATTLEFIELDS} différents (reçu : {', '.join(bfs) or 'aucun'})")
    for name in set(bfs):
        c = card_of(name, "champs de bataille")
        if c and c["type"].lower() != "battlefield":
            errors.append(f"« {name} » n'est pas un champ de bataille")
    return errors, warns


# ---------------------------------------------------------------- enregistrement
def slug(s: str) -> str:
    return norm(s).replace(" ", "-")[:40] or "x"


def fingerprint(deck: dict) -> tuple:
    return (deck.get("date"), deck.get("event"), deck.get("placement"), deck.get("legend"),
            tuple(sorted((deck.get("main") or {}).items())))


def existing_decks() -> list[tuple[Path, dict]]:
    out = []
    for f in sorted(DECKS_DIR.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        out.extend((f, d) for d in (data if isinstance(data, list) else [data]))
    return out


def save(deck: dict) -> Path | None:
    for f, d in existing_decks():
        if fingerprint(d) == fingerprint(deck):
            print(f"  déjà enregistré dans {f.relative_to(ROOT)} : ignoré")
            return None
    parts = [deck.get("date", "sans-date"), slug(deck.get("event", "")), slug(deck.get("legend", ""))]
    if "placement" in deck:
        parts.append(f"p{deck['placement']}")
    base = "_".join(parts)
    path, i = DECKS_DIR / f"{base}.json", 2
    while path.exists():
        path, i = DECKS_DIR / f"{base}-{i}.json", i + 1
    DECKS_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(deck, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def report(title: str, errors: list[str], warns: list[str]) -> None:
    mark = "✗" if errors else "✓"
    print(f"{mark} {title}")
    for e in errors:
        print(f"    erreur : {e}")
    for w in warns:
        print(f"    attention : {w}")


# ---------------------------------------------------------------- main
def cmd_add(files: list[str], dry: bool, force: bool) -> int:
    book = load_book()
    n_ok = n_bad = 0
    for fname in files:
        text = Path(fname).read_text(encoding="utf-8")
        for block in split_blocks(text):
            deck, errors, warns = parse_block(block, book)
            title = f"{fname} (ligne {block[0][0]}) : {deck.get('legend', '?')} — {deck.get('event', 'tournoi ?')}"
            report(title, errors, warns)
            if errors and not force:
                n_bad += 1
                continue
            if dry:
                n_ok += 1
                continue
            path = save(deck)
            if path:
                print(f"    → {path.relative_to(ROOT)}")
                n_ok += 1
    print(f"\n{n_ok} deck(s) {'valides' if dry else 'enregistrés'}, {n_bad} refusé(s)"
          + (" — corrige les erreurs puis relance (ou --force)" if n_bad else ""))
    return 1 if n_bad else 0


def cmd_check() -> int:
    book = load_book()
    seen: dict[tuple, Path] = {}
    n_bad = 0
    decks = existing_decks()
    for f, d in decks:
        errors, warns = check_deck(d, book)
        fp = fingerprint(d)
        if fp in seen:
            errors.append(f"doublon de {seen[fp].relative_to(ROOT)}")
        seen.setdefault(fp, f)
        if errors or warns:
            report(f"{f.relative_to(ROOT)} : {d.get('legend', '?')}", errors, warns)
        n_bad += bool(errors)
    print(f"\n{len(decks)} deck(s) vérifié(s), {n_bad} avec des erreurs")
    return 1 if n_bad else 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Saisie et vérification des decklists de tournoi.")
    p.add_argument("fichiers", nargs="*", help="fichiers texte de decklists (voir pipeline/modele_deck.txt)")
    p.add_argument("--essai", action="store_true", help="vérifie sans rien écrire")
    p.add_argument("--force", action="store_true", help="enregistre même s'il reste des erreurs")
    p.add_argument("--verifier", action="store_true", help="revérifie tous les decks de data/decks/")
    a = p.parse_args()
    if a.verifier:
        sys.exit(cmd_check())
    if not a.fichiers:
        p.error("donne un fichier texte de decklist, ou --verifier")
    sys.exit(cmd_add(a.fichiers, a.essai, a.force))
