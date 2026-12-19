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
from add_deck import load_book, in_domains, legend_tags, norm


def separer_par_date(decks, debut, coupure):
    """Entraînement : decks de debut (inclus) à coupure (exclue). Test : decks à partir de coupure.
    Dates en texte "AAAA-MM-JJ" : l'ordre alphabétique est l'ordre chronologique."""
    train = [d for d in decks if debut <= d["date"] < coupure]
    test = [d for d in decks if d["date"] >= coupure]
    return train, test


def construire_deck(stats, syn, lam, champion=None, taille=40, normaliser=True):
    """Construit un deck glouton : à chaque étape, la carte qui maximise
    score + lam * bonus de synergie avec les cartes déjà choisies.
    stats : card_stats() des decks d'une Légende ; syn : synergies(...)[Légende] ;
    champion : nom du Champion (texte).
    normaliser=True (option B) : bonus = part du « poids de synergie » de la carte déjà présente dans le deck,
      Σ(lift − 1) des partenaires présents / Σ(lift − 1) de tous ses partenaires → entre 0 et 1,
      à la même échelle que l'inclusion. λ=1 : autant de poids aux synergies qu'à la fréquence de jeu.
    normaliser=False : ancien bonus brut Σ(lift − 1) × exemplaires du partenaire (non borné)."""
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
            partenaires = syn.get(c, [])
            if normaliser:
                present = sum(lift - 1 for partenaire, lift in partenaires if partenaire in deck)
                possible = sum(lift - 1 for partenaire, lift in partenaires)
                bonus = present / possible if possible > 0 else 0
            else:
                bonus = 0
                for partenaire, lift in partenaires:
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
            min_support=0.2, min_count=5, normaliser=True):
    train, test = separer_par_date(decks, debut, coupure)
    syn = synergies(train, min_support=min_support, min_count=min_count)   # ⚠️ train SEULEMENT
    par_legende = defaultdict(list)
    for d in train:
        par_legende[d["legend"]].append(d)

    print(f"Entraînement {debut} → {coupure} : {len(train)} decks ; test : {len(test)} decks")
    print(f"Seuil des synergies : max({min_count}, {min_support} × N) ; bonus {'normalisé' if normaliser else 'brut'}")
    resultats = defaultdict(list)               # lam → liste des recouvrements
    for d in test:
        ds = par_legende.get(d["legend"], [])
        if len(ds) < min_train:                 # trop peu de decks d'entraînement pour cette Légende
            continue
        stats = card_stats(ds)
        for lam in lams:
            deck = construire_deck(stats, syn.get(d["legend"], {}), lam, champion=d.get("champion"),
                                   normaliser=normaliser)
            resultats[lam].append(recouvrement(deck, d["main"]))

    for lam, r in resultats.items():
        print(f"lambda={lam}: recouvrement moyen {sum(r)/len(r):.3f} sur {len(r)} decks de test")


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


def evaluer_reference(decks, debut, coupure, min_train=20):
    """Référence : les cartes les plus jouées TOUTES Légendes confondues, restreintes aux cartes
    légales pour la Légende, puis le même glouton sans synergie (lam=0)."""
    train, test = separer_par_date(decks, debut, coupure)
    book = load_book()
    stats_globales = card_stats(train)       # toutes les Légendes mélangées
    par_legende = defaultdict(list)
    for d in train:
        par_legende[d["legend"]].append(d)

    legales = {}                             # Légende → stats filtrées (calculées une fois par Légende)
    r = []
    for d in test:
        if len(par_legende.get(d["legend"], [])) < min_train:
            continue        # mêmes decks de test que evaluer(), sinon la comparaison est faussée
        lg = d["legend"]
        if lg not in legales:
            legales[lg] = [c for c in stats_globales if est_legale(c["name"], lg, book)]
        deck = construire_deck(legales[lg], {}, 0, champion=d.get("champion"))
        r.append(recouvrement(deck, d["main"]))
    print(f"référence (cartes les plus jouées, toutes Légendes) : recouvrement moyen {sum(r)/len(r):.3f} sur {len(r)} decks de test")


def part_variantes(stats, bas=0.3, haut=0.7):
    """Mesure « cette Légende a-t-elle des variantes ? », calculée sur l'ENTRAÎNEMENT.
    Parmi les cartes jouées dans au moins `bas` des decks, part de celles jouées dans moins de `haut`.
    Une liste unique a ses cartes à ~0 % ou ~100 % (part proche de 0) ; des variantes donnent
    beaucoup de cartes entre les deux (part élevée)."""
    jouees = [c for c in stats if c["inclusion"] >= bas]          # on ignore les cartes marginales
    if not jouees:
        return 0.0
    return sum(1 for c in jouees if c["inclusion"] < haut) / len(jouees)


def evaluer_par_legende(decks, debut, coupure, lam=0.1, min_train=20,
                        min_support=0.2, min_count=5, normaliser=True):
    """Pour chaque deck de test : recouvrement(lam) − recouvrement(0), regroupé par Légende."""
    train, test = separer_par_date(decks, debut, coupure)
    syn = synergies(train, min_support=min_support, min_count=min_count)
    par_legende = defaultdict(list)
    for d in train:
        par_legende[d["legend"]].append(d)

    ecarts = defaultdict(list)        # Légende → liste de (recouvrement(lam) − recouvrement(0))
    variantes = {}                    # Légende → part_variantes
    stats_cache = {}                  # Légende → card_stats (calculé une fois par Légende)
    for d in test:
        lg = d["legend"]
        ds = par_legende.get(lg, [])
        if len(ds) < min_train:
            continue
        if lg not in stats_cache:
            stats_cache[lg] = card_stats(ds)
            variantes[lg] = part_variantes(stats_cache[lg])
        stats = stats_cache[lg]
        syn_lg = syn.get(lg, {})
        sans = construire_deck(stats, syn_lg, 0, champion=d.get("champion"))
        avec = construire_deck(stats, syn_lg, lam, champion=d.get("champion"), normaliser=normaliser)
        ecarts[lg].append(recouvrement(avec, d["main"]) - recouvrement(sans, d["main"]))

    print(f"\nλ={lam} contre λ=0, par Légende (écart en cartes sur 40, bonus {'normalisé' if normaliser else 'brut'})")
    print(f"{'Légende':34} {'n':>3} {'train':>5} {'écart moy':>9} {'+/-/=':>8} {'variantes':>9}")
    for lg in sorted(ecarts, key=lambda l: -variantes[l]):
        e = ecarts[lg]
        plus = sum(1 for x in e if x > 1e-9)
        moins = sum(1 for x in e if x < -1e-9)
        egal = len(e) - plus - moins
        print(f"{lg[:34]:34} {len(e):>3} {len(par_legende[lg]):>5} {40 * sum(e) / len(e):>+9.2f} "
              f"{f'{plus}/{moins}/{egal}':>8} {variantes[lg]:>9.2f}")


if __name__ == "__main__":
    D = load_decks()
    A = dict(debut="2026-11-23", coupure="2026-12-01")
    evaluer_reference(D, **A)
    evaluer(D, **A, normaliser=False)                   # ancien bonus brut, pour comparer
    evaluer(D, **A, lams=(0, 0.1, 0.3, 0.5, 1.0, 2.0))  # bonus normalisé
    evaluer_par_legende(D, **A, lam=0.5)
    evaluer_par_legende(D, **A, lam=1.0)
