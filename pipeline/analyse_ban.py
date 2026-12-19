"""Analyse avant / après le ban du 23/11/2026 : qu'ont mis les joueurs à la place des cartes bannies ?

Méthode (choix de Flo) :
  - avant = depuis la sortie de Radiance (23/10) jusqu'au ban ; après = du ban au 30/11.
    Les deux fenêtres sont dans la même extension : le ban est le changement principal
    (mais il reste un mois d'évolution « normale » du méta entre les deux).
  - Légendes retenues : au moins `min_decks` decks de chaque côté, et au moins `min_part_bannie`
    de leurs decks d'avant qui jouaient une carte bannie (celles que le ban a vraiment touchées).
  - pour chaque carte : Δ = inclusion après − inclusion avant, test z de deux proportions,
    puis correction de Benjamini-Hochberg (q-valeur) car on fait des centaines de tests.
  - cartes qui montent = remplaçantes observées ; qui baissent (hors bannies) = cartes qui allaient
    avec une carte bannie. « Associé à », pas « causé par ».

⚠️ RÉSULTATS PRIVÉS : ce sont des statistiques de méta (politique Riot). Le script est public,
   ses sorties ne doivent jamais être commitées ici ni publiées.

Usage :  python pipeline/analyse_ban.py
"""
import json
import math
from collections import defaultdict

from build_meta import load_decks, card_stats, BANNIS, ROOT

from build_meta import DEBUT_EXTENSION, DEBUT_META

AVANT = (DEBUT_EXTENSION, DEBUT_META)      # [début, fin) : de la sortie de Radiance au ban
APRES = (DEBUT_META, "2026-12-01")         # du ban à la coupure de l'évaluation


def dans(d, fenetre):
    return fenetre[0] <= d["date"] < fenetre[1]


def test_deux_proportions(k1, n1, k2, n2):
    """p-valeur bilatérale : la proportion k1/n1 est-elle différente de k2/n2 ?"""
    p = (k1 + k2) / (n1 + n2)                       # proportion commune si rien n'a changé
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:                                     # carte à 0 % ou 100 % des deux côtés
        return 1.0
    z = (k2 / n2 - k1 / n1) / se
    return 1 - math.erf(abs(z) / math.sqrt(2))      # = 2 × P(Z > |z|)


def benjamini_hochberg(pvals):
    """q-valeurs : contrôle la part de fausses découvertes parmi les résultats retenus."""
    m = len(pvals)
    ordre = sorted(range(m), key=lambda i: pvals[i])
    q = [0.0] * m
    mini = 1.0
    for rang in range(m, 0, -1):                    # du plus grand p au plus petit
        i = ordre[rang - 1]
        mini = min(mini, pvals[i] * m / rang)
        q[i] = mini
    return q


def cartes_radiance():
    """Noms des cartes provisoires (dernière extension, déduites des decks) : data/cards_extra.json."""
    f = ROOT / "data" / "cards_extra.json"
    if not f.exists():
        return set()
    return {c.get("name") for c in json.loads(f.read_text(encoding="utf-8"))}


def calculer(decks, avant=AVANT, apres=APRES, min_decks=15, min_part_bannie=0.2):
    """Renvoie (retenues, lignes) :
      retenues : [(Légende, n avant, n après, part des decks d'avant avec une carte bannie)]
      lignes   : [Légende, carte, inclusion avant, inclusion après, Δ, p-valeur, q-valeur]"""
    par_legende = defaultdict(lambda: ([], []))          # Légende → (decks avant, decks après)
    for d in decks:
        if dans(d, avant):
            par_legende[d["legend"]][0].append(d)
        elif dans(d, apres):
            par_legende[d["legend"]][1].append(d)

    lignes = []
    retenues = []
    for legende, (av, ap) in sorted(par_legende.items()):
        if len(av) < min_decks or len(ap) < min_decks:
            continue
        part_bannie = sum(1 for d in av if BANNIS & set(d["main"])) / len(av)
        if part_bannie < min_part_bannie:
            continue
        retenues.append((legende, len(av), len(ap), part_bannie))
        inc_av = {c["name"]: c["inclusion"] for c in card_stats(av)}
        inc_ap = {c["name"]: c["inclusion"] for c in card_stats(ap)}
        for carte in set(inc_av) | set(inc_ap):
            a, b = inc_av.get(carte, 0.0), inc_ap.get(carte, 0.0)
            k1, k2 = round(a * len(av)), round(b * len(ap))
            lignes.append([legende, carte, a, b, b - a, test_deux_proportions(k1, len(av), k2, len(ap))])

    q = benjamini_hochberg([l[5] for l in lignes]) if lignes else []
    for l, qi in zip(lignes, q):
        l.append(qi)
    return retenues, lignes


def remplacantes_observees(decks, avant=AVANT, apres=APRES, seuil_q=0.1, min_legendes=2,
                           min_inclusion_bannie=0.2):
    """Carte bannie → remplaçantes : cartes qui montent significativement (q < seuil_q) dans au moins
    `min_legendes` Légendes qui jouaient la carte bannie (inclusion avant ≥ min_inclusion_bannie).
    Triées par nombre de Légendes puis hausse moyenne.
    ⚠️ En évaluation, `apres` doit s'arrêter à la coupure (sinon fuite de données)."""
    _, lignes = calculer(decks, avant, apres)
    par_legende = defaultdict(list)
    for l in lignes:
        par_legende[l[0]].append(l)
    out = {}
    for b in sorted(BANNIS):
        legendes = [lg for lg, ls in par_legende.items()
                    if any(l[1] == b and l[2] >= min_inclusion_bannie for l in ls)]
        hausses = defaultdict(list)                      # remplaçante → hausses (une par Légende)
        for lg in legendes:
            for l in par_legende[lg]:
                if l[1] not in BANNIS and l[4] > 0 and l[6] < seuil_q:
                    hausses[l[1]].append(l[4])
        cand = [(c, len(h), sum(h) / len(h)) for c, h in hausses.items() if len(h) >= min_legendes]
        cand.sort(key=lambda x: (-x[1], -x[2]))
        if cand:
            out[b] = [c for c, _, _ in cand]
    return out


def analyser(decks, min_decks=15, min_part_bannie=0.2, top=5, seuil_q=0.1):
    retenues, lignes = calculer(decks, AVANT, APRES, min_decks, min_part_bannie)
    rad = cartes_radiance()
    print(f"Avant {AVANT[0]} → {AVANT[1]} ; après {APRES[0]} → {APRES[1]}")
    print(f"{len(retenues)} Légendes touchées par le ban ; {len(lignes)} tests ; "
          f"q-valeur < {seuil_q} = significatif après correction (marqué *)\n")
    for legende, n_av, n_ap, part in retenues:
        ls = [l for l in lignes if l[0] == legende and l[1] not in BANNIS]
        print(f"== {legende}  ({n_av} decks avant, {n_ap} après ; {part:.0%} jouaient une carte bannie)")
        bannies = sorted((l for l in lignes if l[0] == legende and l[1] in BANNIS), key=lambda l: l[4])
        for l in bannies:
            print(f"   bannie   {l[1][:34]:34} {l[2]:5.0%} → {l[3]:5.0%}")
        for titre, sel in (("monte", sorted(ls, key=lambda l: -l[4])[:top]),
                           ("baisse", sorted(ls, key=lambda l: l[4])[:top])):
            for l in sel:
                if (titre == "monte" and l[4] <= 0) or (titre == "baisse" and l[4] >= 0):
                    continue
                marque = "*" if l[6] < seuil_q else " "
                note = "  [Radiance]" if l[1] in rad else ""
                print(f"   {titre:7}{marque} {l[1][:34]:34} {l[2]:5.0%} → {l[3]:5.0%}  "
                      f"Δ {100 * l[4]:+5.0f} pts  p={l[5]:.3f} q={l[6]:.3f}{note}")
        print()
    print("Remplaçantes observées (dans au moins 2 Légendes) :")
    for b, rs in remplacantes_observees(decks).items():
        print(f"   {b:24} → {', '.join(rs)}")


if __name__ == "__main__":
    analyser(load_decks())
