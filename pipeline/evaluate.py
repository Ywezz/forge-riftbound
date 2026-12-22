"""Évaluation du cerveau : est-ce qu'il retrouve ce que jouent les bons joueurs ?

Méthode (choix de Flo) — option A, méta propre après le ban du 23/11/2026 :
  - entraînement : decks du 23/11 (ban) au 30/11 inclus ; test : decks à partir du 01/12.
  - pour chaque deck de test, on reconstruit 40 cartes à partir de sa Légende et de son Champion,
    avec un glouton : score = inclusion + λ × bonus de synergie avec les cartes déjà choisies.
  - mesure : recouvrement = Σ min(exemplaires construits, exemplaires réels) / 40.
  - méta et synergies calculées sur l'entraînement SEULEMENT (pas de fuite).

Usage :  python pipeline/evaluate.py
"""
import random
from collections import defaultdict
from build_meta import load_decks, card_stats, synergies, stats_legende, BANNIS
from add_deck import load_book, est_legale
from analyse_ban import remplacantes_observees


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


def evaluer_complement(decks, debut, coupure, poids=(0, 0.1, 0.3, 1.0), min_recents=20,
                       debut_extension="2026-10-23", p_remplacement=0.1):
    """Decks de test des petites Légendes (< min_recents decks récents d'entraînement) :
    récents seuls (poids 0) ou complétés par les decks d'avant `debut` (poids p), contre la référence globale.
    Toutes les méthodes sont mesurées sur LES MÊMES decks de test."""
    tous_train = [d for d in decks if d["date"] < coupure]          # anciens + récents
    test = [d for d in decks if d["date"] >= coupure]
    par_legende = defaultdict(list)                                 # Légende → decks d'entraînement (anciens + récents)
    for d in tous_train:
        par_legende[d["legend"]].append(d)
    n_recents = {lg: sum(1 for d in ds if d["date"] >= debut) for lg, ds in par_legende.items()}

    # TODO 5 : petites Légendes seulement
    test = [d for d in test if n_recents.get(d["legend"], 0) < min_recents]

    # TODO 7 : référence globale = cartes les plus jouées toutes Légendes sur la fenêtre récente,
    # légales pour la Légende, sans cartes bannies (comme evaluer_reference)
    book = load_book()
    globales = [c for c in card_stats([d for d in tous_train if d["date"] >= debut]) if c["name"] not in BANNIS]
    ref_cache = {}
    def stats_reference(lg):
        if lg not in ref_cache:
            ref_cache[lg] = [c for c in globales if est_legale(c["name"], lg, book)]
        return ref_cache[lg]

    # Remplaçantes observées SANS regarder le test : la fenêtre « après » s'arrête à la coupure.
    remplacantes = remplacantes_observees(tous_train, (debut_extension, debut), (debut, coupure))
    nom_r = f"complément p={p_remplacement} + remplacement"

    resultats = defaultdict(list)                                   # méthode → recouvrements
    replis = defaultdict(int)                                       # méthode → nb de decks sans données
    touches = []                                                    # indices des decks où le remplacement change les stats
    for d in test:
        lg, champ = d["legend"], d.get("champion")
        legal = lambda nom, lg=lg: est_legale(nom, lg, book)
        stats_r = stats_legende(par_legende.get(lg, []), debut, min_recents, p_remplacement, remplacantes, legal)
        stats_0 = stats_legende(par_legende.get(lg, []), debut, min_recents, p_remplacement)
        if stats_r != stats_0:
            touches.append(len(resultats["référence globale"]))
        if not stats_r:
            stats_r = stats_reference(lg)
            replis[nom_r] += 1
        resultats[nom_r].append(recouvrement(construire_deck(stats_r, {}, 0, champion=champ), d["main"]))
        resultats["référence globale"].append(
            recouvrement(construire_deck(stats_reference(lg), {}, 0, champion=champ), d["main"]))
        for p in poids:
            nom = "récents seuls" if p == 0 else f"complément p={p}"
            stats = stats_legende(par_legende.get(lg, []), debut, min_recents, p)
            if not stats:                                           # aucun deck utilisable : repli sur la référence
                stats = stats_reference(lg)
                replis[nom] += 1
            resultats[nom].append(recouvrement(construire_deck(stats, {}, 0, champion=champ), d["main"]))

    print(f"\nPetites Légendes (< {min_recents} decks depuis le {debut}) : {len(test)} decks de test, "
          f"{len(set(d['legend'] for d in test))} Légendes")
    for nom in sorted(resultats, key=lambda n: n == nom_r):          # le remplacement en dernier
        r = resultats[nom]
        rep = f" (dont {replis[nom]} en repli sur la référence)" if replis[nom] else ""
        print(f"{nom:20} recouvrement moyen {sum(r)/len(r):.3f}  ({40*sum(r)/len(r):.1f} cartes / 40) "
              f"sur {len(r)} decks{rep}")
    print(f"Remplaçantes (calculées avant la coupure) : { {b: rs[:3] for b, rs in remplacantes.items()} }")
    if touches:
        print(f"Sur les {len(touches)} decks de test où le remplacement change les stats :")
        for nom in (f"complément p={p_remplacement}", nom_r):
            r = [resultats[nom][i] for i in touches]
            print(f"   {nom:34} {40*sum(r)/len(r):.1f} cartes / 40")


def evaluer_victoires(decks, debut, coupure, alphas=(0, 1, 2, 4), seuil_test=0.6, min_train=20):
    """Pondérer chaque deck d'entraînement par taux_lisse ** alpha aide-t-il ?
    Deux groupes de test : tous les decks, et ceux à seuil_test de victoires ou plus.
    Écart apparié avec alpha = 0 (même deck reconstruit deux fois) et compte +/−/=."""
    train, test = separer_par_date(decks, debut, coupure)
    par_legende = defaultdict(list)
    for d in train:
        par_legende[d["legend"]].append(d)
    test = [d for d in test if len(par_legende.get(d["legend"], [])) >= min_train]

    rec = defaultdict(list)                          # alpha → recouvrement de chaque deck de test (même ordre)
    cache = {}
    for d in test:
        for a in alphas:
            cle = (d["legend"], a)
            if cle not in cache:
                cache[cle] = card_stats(par_legende[d["legend"]], alpha=a)
            deck = construire_deck(cache[cle], {}, 0, champion=d.get("champion"))
            rec[a].append(recouvrement(deck, d["main"]))

    gagnants = [i for i, d in enumerate(test) if (d.get("win_rate") or 0) >= seuil_test]
    print(f"\nPondération par le taux de victoire lissé ** alpha ({len(test)} decks de test)")
    for titre, idx in (("tous les decks", list(range(len(test)))),
                       (f"decks à ≥ {seuil_test:.0%} de victoires", gagnants)):
        print(f"  {titre} ({len(idx)}) :")
        for a in alphas:
            r = [rec[a][i] for i in idx]
            e = [rec[a][i] - rec[0][i] for i in idx]
            plus = sum(1 for x in e if x > 1e-9); moins = sum(1 for x in e if x < -1e-9)
            print(f"    alpha={a:<3} {40 * sum(r) / len(r):5.2f} cartes / 40   "
                  f"écart {40 * sum(e) / len(e):+5.2f}   +/-/= {plus}/{moins}/{len(e) - plus - moins}")


def construire_collection(stats, collection, champion=None, taille=40, ordre="appli", rng=None):
    """Mode « Ma collection » de l'appli, budget 0 (Cerveau.construire dans index.html) :
      1. deck idéal (construire_deck, λ=0) ;
      2. on garde les exemplaires possédés de chaque carte idéale ;
      3. on comble les trous avec les autres cartes possédées :
         ordre="appli"  → cartes de tournoi d'abord, de la plus jouée à la moins jouée (comme l'appli) ;
         ordre="hasard" → dans un ordre aléatoire (référence).
    collection : carte → exemplaires possédés."""
    ideal = construire_deck(stats, {}, 0, champion=champion, taille=taille)
    deck = {}
    for c, k in ideal.items():
        own = min(collection.get(c, 0), k)
        if own > 0:
            deck[c] = own
    rang = {c["name"]: i for i, c in enumerate(stats)}           # ordre de meta.json
    autres = [c for c in collection if collection[c] > 0]
    if ordre == "appli":
        # cartes de tournoi d'abord (par inclusion), puis les autres (l'appli les classe par heuristique)
        autres.sort(key=lambda c: (c not in rang, rang.get(c, 0), c))
    else:
        autres.sort()
        (rng or random).shuffle(autres)
    for c in autres:
        n = sum(deck.values())
        if n >= taille:
            break
        have = deck.get(c, 0)
        can = min(collection[c] - have, 3 - have, taille - n)
        if can > 0:
            deck[c] = have + can
    return deck


def evaluer_collection(decks, debut, coupure, manquantes=(0, 5, 10), n_bruit=150, graine=0, min_train=20):
    """Le mode collection comble-t-il bien les trous ?
    Pour chaque deck de test : collection = vrai deck − k cartes retirées en entier (jamais le Champion)
    + n_bruit autres cartes légales (1 à 3 exemplaires), tirées au hasard. On compare :
      appli   : construire_collection(ordre="appli")
      hasard  : mêmes cartes gardées, trous comblés au hasard
      plafond : toutes les cartes du vrai deck encore possédées (meilleur score possible)
    Résumé : part des trous bien comblés = (appli − hasard) / (plafond − hasard)."""
    rng = random.Random(graine)                                   # graine fixée : résultats reproductibles
    train, test = separer_par_date(decks, debut, coupure)
    par_legende = defaultdict(list)
    for d in train:
        par_legende[d["legend"]].append(d)
    test = [d for d in test if len(par_legende.get(d["legend"], [])) >= min_train]

    book = load_book()
    vues = sorted({c for d in train for c in d["main"]} - BANNIS)  # cartes vues en tournoi (noms canoniques)
    legales, stats_cache = {}, {}
    print(f"\nMode collection ({len(test)} decks de test, bruit {n_bruit} cartes, graine {graine})")
    print(f"{'manquantes':>10} {'appli':>7} {'hasard':>7} {'plafond':>8} {'trous bien comblés':>19}")
    for k in manquantes:
        r = defaultdict(list)
        for d in test:
            lg, vrai, champ = d["legend"], d["main"], d.get("champion")
            if lg not in stats_cache:
                stats_cache[lg] = card_stats(par_legende[lg])
                legales[lg] = [c for c in vues if est_legale(c, lg, book)]
            retirables = sorted(c for c in vrai if c != champ)
            retirees = set(rng.sample(retirables, min(k, len(retirables))))
            collection = {c: n for c, n in vrai.items() if c not in retirees}
            bruit = [c for c in legales[lg] if c not in vrai]
            for c in rng.sample(bruit, min(n_bruit, len(bruit))):
                collection[c] = rng.randint(1, 3)
            r["appli"].append(recouvrement(construire_collection(stats_cache[lg], collection, champ), vrai))
            r["hasard"].append(recouvrement(
                construire_collection(stats_cache[lg], collection, champ, ordre="hasard", rng=rng), vrai))
            r["plafond"].append(sum(min(collection.get(c, 0), n) for c, n in vrai.items()) / 40)
        m = {nom: 40 * sum(v) / len(v) for nom, v in r.items()}
        part = (m["appli"] - m["hasard"]) / (m["plafond"] - m["hasard"]) if m["plafond"] > m["hasard"] else float("nan")
        print(f"{k:>10} {m['appli']:>7.1f} {m['hasard']:>7.1f} {m['plafond']:>8.1f} {part:>18.0%}")


if __name__ == "__main__":
    D = load_decks()
    A = dict(debut="2026-11-23", coupure="2026-12-01")
    evaluer_reference(D, **A)
    evaluer(D, **A, normaliser=False)                   # ancien bonus brut, pour comparer
    evaluer(D, **A, lams=(0, 0.1, 0.3, 0.5, 1.0, 2.0))  # bonus normalisé
    evaluer_par_legende(D, **A, lam=0.5)
    evaluer_par_legende(D, **A, lam=1.0)
    evaluer_complement(D, **A)
    evaluer_victoires(D, **A)
    evaluer_collection(D, **A)
    evaluer_collection(D, **A, graine=1)          # autre tirage : les résultats doivent être proches
