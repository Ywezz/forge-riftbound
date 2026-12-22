"""Prix des cartes Riftbound (prix du marché TCGplayer, via tcgcsv.com) → data/prices.json.

Source : https://tcgcsv.com, une copie quotidienne et publique de l'API TCGplayer (catégorie 89 = Riftbound).
Ses règles d'usage (https://tcgcsv.com/docs) imposent, et ce script respecte :
  - une synchronisation par jour au plus : on lit d'abord last-updated.txt, et on ne télécharge rien
    si les prix enregistrés sont déjà ceux du dernier export ;
  - un User-Agent qui identifie l'application, et une pause entre deux requêtes ;
  - jamais de requête depuis l'appli dans le navigateur : l'appli lit le fichier enregistré.
Une synchronisation complète, c'est environ 30 requêtes (2 par extension).

Ce qu'on garde, pour chaque carte (nom sans suffixe, comme dans l'appli) : le prix de son impression
la moins chère, toutes versions confondues (normale, foil, art alternatif…), car c'est celle qu'on achète
pour jouer. Prix utilisé : marketPrice (prix des ventes récentes), sinon midPrice, sinon lowPrice.

Conversion en euros : taux de référence du jour de la Banque centrale européenne, sinon TAUX_SECOURS.
Attention : ce sont des prix du marché américain convertis, un ordre de grandeur, pas le prix Cardmarket.

data/prices.json reste PRIVÉ (dépôt forge-data), comme meta.json : ce sont des données de TCGplayer, et
on ne les republie pas sur la page publique sans avoir vérifié leurs conditions.

Format :
  {"generated": "...", "source": "TCGplayer (marketPrice) via tcgcsv.com", "source_updated": "...",
   "devise": "EUR", "taux_usd_eur": 0.95, "taux_source": "BCE 2026-12-21",
   "prices": {"Nom de carte": 0.42, ...}}
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from add_deck import SUFFIX, norm  # même nettoyage des noms que l'appli

ROOT = Path(__file__).resolve().parent.parent
CARDS = ROOT / "data" / "cards.json"
CARDS_EXTRA = ROOT / "data" / "cards_extra.json"
OUT = ROOT / "data" / "prices.json"

BASE = "https://tcgcsv.com"
CATEGORIE = 89  # Riftbound League of Legends Trading Card Game
USER_AGENT = "forge-riftbound/1.0 (+https://github.com/Ywezz/forge-riftbound)"
PAUSE = 0.25  # secondes entre deux requêtes (tcgcsv demande au moins 100 ms)
BCE = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
TAUX_SECOURS = 0.95  # € pour 1 $, utilisé seulement si la BCE ne répond pas : à mettre à jour de temps en temps


def get(url: str, retries: int = 3) -> bytes:
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception as e:  # réseau capricieux : on réessaie un peu plus tard
            if i == retries - 1:
                raise
            print(f"  {url} : {e}, nouvel essai")
            time.sleep(2 * (i + 1))
    raise RuntimeError("inatteignable")


def get_json(url: str) -> list[dict]:
    time.sleep(PAUSE)
    return json.loads(get(url))["results"]


def taux_usd_eur() -> tuple[float, str]:
    """La BCE publie combien de dollars vaut 1 € : on prend l'inverse."""
    try:
        xml = get(BCE).decode("utf-8", "ignore")
        usd = float(re.search(r"currency=['\"]USD['\"]\s+rate=['\"]([\d.]+)", xml).group(1))
        jour = re.search(r"time=['\"]([\d-]+)", xml)
        return round(1 / usd, 4), "BCE " + (jour.group(1) if jour else "")
    except Exception as e:
        print(f"Taux BCE indisponible ({e}) : taux de secours {TAUX_SECOURS}")
        return TAUX_SECOURS, "taux de secours fixe"


def prix_produit(p: dict) -> float | None:
    for champ in ("marketPrice", "midPrice", "lowPrice"):
        v = p.get(champ)
        if isinstance(v, (int, float)) and v > 0:
            return float(v)
    return None


def main() -> int:
    if not CARDS.exists():
        raise SystemExit("data/cards.json introuvable : lance d'abord python pipeline/fetch_cards.py")
    derniere = get(f"{BASE}/last-updated.txt").decode().strip()
    if OUT.exists():
        ancien = json.loads(OUT.read_text(encoding="utf-8"))
        if ancien.get("source_updated") == derniere:
            print(f"Prix déjà à jour (export tcgcsv du {derniere}) : rien à télécharger.")
            return 0

    # Identifiant TCGplayer → nom de carte de l'appli (sans suffixe « (Alternate Art) »…).
    cartes = json.loads(CARDS.read_text(encoding="utf-8"))
    nom_par_id = {str(c["tcgplayer_id"]): SUFFIX.sub("", c["name"]) for c in cartes if c.get("tcgplayer_id")}
    # Nom normalisé → nom de l'appli, pour les cartes sans identifiant (ex. cartes provisoires de la
    # dernière extension, pas encore dans Riftcodex).
    nom_par_cle = {norm(SUFFIX.sub("", c["name"])): SUFFIX.sub("", c["name"]) for c in cartes}
    if CARDS_EXTRA.exists():
        for c in json.loads(CARDS_EXTRA.read_text(encoding="utf-8")):
            nom_par_cle.setdefault(norm(SUFFIX.sub("", c["name"])), SUFFIX.sub("", c["name"]))

    # 1) On regroupe les impressions par nom TCGplayer sans suffixe (« Kennen, Heart of the Tempest »,
    #    « … (Overnumbered) », « … (Signature) » forment un groupe) et on garde le prix minimum du groupe.
    # 2) Chaque groupe est relié aux noms de l'appli : par l'identifiant TCGplayer donné par Riftcodex, et par
    #    le nom (cartes provisoires sans identifiant). Riftcodex écrit parfois la même carte autrement
    #    (« Yordle, Kennen - Heart of the Tempest ») : relier tout le groupe évite qu'un nom ne reçoive que
    #    le prix d'une impression rare (819 $ pour la Signature, contre 0,10 $ pour la normale).
    groupe_min: dict[str, float] = {}          # nom TCGplayer normalisé → prix minimum en $
    liens: dict[str, set[str]] = {}            # nom TCGplayer normalisé → noms de l'appli
    par_id = par_nom = 0
    for g in get_json(f"{BASE}/tcgplayer/{CATEGORIE}/groups"):
        gid = g["groupId"]
        produits = {str(p["productId"]): p for p in get_json(f"{BASE}/tcgplayer/{CATEGORIE}/{gid}/products")}
        n = 0
        for pr in get_json(f"{BASE}/tcgplayer/{CATEGORIE}/{gid}/prices"):
            v = prix_produit(pr)
            pid = str(pr["productId"])
            p = produits.get(pid) or {}
            # Seulement les cartes (elles ont un numéro de collection), pas les boosters ni les boîtes.
            if v is None or not any(e.get("name") == "Number" for e in p.get("extendedData") or []):
                continue
            gk = norm(SUFFIX.sub("", p.get("name", "")))
            if not gk:
                continue
            groupe_min[gk] = min(v, groupe_min.get(gk, v))
            noms = liens.setdefault(gk, set())
            if pid in nom_par_id:
                noms.add(nom_par_id[pid]); par_id += 1
            if gk in nom_par_cle:
                noms.add(nom_par_cle[gk]); par_nom += 1
            n += 1
        print(f"  {g['name']} : {n} prix")

    # Un nom de l'appli relié à plusieurs groupes prend le moins cher. Les deux orthographes d'une même
    # carte (« Vi - Destructive » / « Vi, Destructive ») ont le même nom normalisé : on les fusionne aussi.
    prix: dict[str, tuple[str, float]] = {}    # nom normalisé → (nom affiché, prix en $)
    for gk, noms in liens.items():
        for nom in noms:
            k = norm(nom)
            if k not in prix or groupe_min[gk] < prix[k][1]:
                prix[k] = (nom_par_cle.get(k, nom), groupe_min[gk])

    taux, source_taux = taux_usd_eur()
    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "TCGplayer (marketPrice) via tcgcsv.com",
        "source_updated": derniere,
        "devise": "EUR",
        "taux_usd_eur": taux,
        "taux_source": source_taux,
        "prices": dict(sorted((nom, round(v * taux, 2)) for nom, v in prix.values())),
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(prix)} cartes avec un prix ({par_id} impressions reliées par identifiant, {par_nom} par nom), "
          f"1 $ = {taux} € ({source_taux}) → {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
