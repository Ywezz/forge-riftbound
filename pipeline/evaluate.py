"""Évaluation du cerveau : est-ce qu'il retrouve ce que jouent les bons joueurs ?

Méthode (choix de Flo) — option A, méta propre après le ban du 23/11/2026 :
  - entraînement : decks du 23/11 (ban) au 30/11 inclus ; test : decks à partir du 01/12.
  - pour chaque deck de test, on reconstruit 40 cartes à partir de sa Légende et de son Champion,
    avec un glouton : score = inclusion + λ × bonus de synergie avec les cartes déjà choisies.
  - mesure : recouvrement = Σ min(exemplaires construits, exemplaires réels) / 40.
  - méta et synergies calculées sur l'entraînement SEULEMENT (pas de fuite).

Usage :  python pipeline/evaluate.py
"""
from collections import defaultdict
from build_meta import load_decks, card_stats, synergies


def separer_par_date(decks, debut, coupure):
    """Entraînement : decks de debut (inclus) à coupure (exclue). Test : decks à partir de coupure.
    Dates en texte "AAAA-MM-JJ" : l'ordre alphabétique est l'ordre chronologique."""
    train = [d for d in decks if debut <= d["date"] < coupure]
    test = [d for d in decks if d["date"] >= coupure]
    return train, test


def construire_deck(stats, syn, lam, champion=None, taille=40):
    """Construit un deck glouton : à chaque étape, la carte qui maximise
    score + lam * bonus de synergie avec les cartes déjà choisies.
    stats : card_stats() des decks d'une Légende ; syn : synergies(...)[Légende] ;
    champion : nom du Champion (texte)."""
    score = {c["name"]: c["inclusion"] for c in stats}
    copies = {c["name"]: min(3, max(1, round(c["avg_copies"]))) for c in stats}
    deck = {}                                   # carte → nombre d'exemplaires

    # 1. Le champion d'abord. champion est un NOM : ses exemplaires se lisent dans copies.
    #    S'il n'apparaît pas dans l'entraînement, on en met 1.
    if champion:
        deck[champion] = copies.get(champion, 1)
    while sum(deck.values()) < taille:
        meilleure, meilleur_total = None, float("-inf")
        for c in score:
            if c in deck:
                continue
            bonus = 0
            for partenaire, lift in syn.get(c, []):
                if partenaire in deck:
                    bonus += (lift - 1) * deck[partenaire]  # lift - 1 fois le nombre d'exemplaires du partenaire
            total = score[c] + lam * bonus
            if total > meilleur_total:
                meilleure = c
                meilleur_total = total
        if meilleure is None:
            break                               # plus de candidates
        deck[meilleure] = min(copies[meilleure], taille - sum(deck.values()))
    return deck


def recouvrement(construit, vrai):
    """Part du vrai deck retrouvée : somme des min(exemplaires) / 40."""
    return sum(min(nombre, vrai.get(carte, 0)) for carte, nombre in construit.items()) / 40


def evaluer(decks, debut, coupure, lams=(0, 0.1, 0.3, 1.0), min_train=20,
            min_support=0.2, min_count=5):
    train, test = separer_par_date(decks, debut, coupure)
    syn = synergies(train, min_support=min_support, min_count=min_count)   # ⚠️ train SEULEMENT
    par_legende = defaultdict(list)
    for d in train:
        par_legende[d["legend"]].append(d)

    print(f"Entraînement {debut} → {coupure} : {len(train)} decks ; test : {len(test)} decks")
    print(f"Seuil des synergies : max({min_count}, {min_support} × N)")
    resultats = defaultdict(list)               # lam → liste des recouvrements
    for d in test:
        ds = par_legende.get(d["legend"], [])
        if len(ds) < min_train:                 # trop peu de decks d'entraînement pour cette Légende
            continue
        stats = card_stats(ds)
        for lam in lams:
            deck = construire_deck(stats, syn.get(d["legend"], {}), lam, champion=d.get("champion"))
            resultats[lam].append(recouvrement(deck, d["main"]))

    for lam, r in resultats.items():
        print(f"lambda={lam}: recouvrement moyen {sum(r)/len(r):.3f} sur {len(r)} decks de test")


if __name__ == "__main__":
    evaluer(load_decks(), debut="2026-11-23", coupure="2026-12-01")
