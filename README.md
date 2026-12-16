# Forge — deck builder Riftbound

Appli web installable (PWA) qui construit des decks Riftbound à partir de ta collection, d'un budget d'achat et des statistiques de tournoi. Elle explique aussi pourquoi chaque carte est dans le deck. Elle fonctionne sur téléphone et sur PC, et hors ligne une fois chargée.

## Ce qu'il y a dedans

```
index.html                 l'appli (un seul fichier : interface + logique)
manifest.webmanifest       pour l'installer sur l'écran d'accueil
sw.js                      fonctionnement hors ligne
icon.svg
data/cards.json            cartes (produit par le pipeline)
data/meta.json             statistiques de tournoi (produit par le pipeline)
data/decks/                decklists de tournoi en entrée du pipeline
pipeline/fetch_cards.py    ✅ télécharge les cartes (API Riftcodex)
pipeline/build_meta.py     🧠 version 0 + TODO : la partie data science
pipeline/add_deck.py       ✅ saisie manuelle de decklists (texte → JSON vérifié)
pipeline/modele_deck.txt   modèle de saisie à copier
pipeline/fetch_decks.py    ✅ decklists de tournoi via l'API TopDeck.gg (chaque jour)
pipeline/evaluate.py       ⏳ évaluation (« je cache une carte, est-ce qu'il la retrouve ? »)
.github/workflows/update-data.yml   mise à jour automatique chaque jour
```

## Mise en ligne (GitHub Pages)

1. Crée un dépôt GitHub et envoie-y tout le dossier.
2. Dans Settings → Pages, choisis « Deploy from a branch », branche `main`, dossier `/ (root)`.
3. Dans Actions, lance « Mise à jour des données » une première fois (bouton *Run workflow*). Ensuite, elle tourne chaque jour toute seule.
4. Ouvre l'adresse GitHub Pages sur ton téléphone, puis « Ajouter à l'écran d'accueil ».

En local : `python -m http.server` dans le dossier, puis ouvre http://localhost:8000.

## Decks de tournoi

**Automatique : TopDeck.gg.** Chaque jour, le robot récupère les decklists des tournois Riftbound terminés via l'API officielle de [TopDeck.gg](https://topdeck.gg) (`pipeline/fetch_decks.py`, un fichier `data/decks/topdeck_*.json` par tournoi). Conditions de leur API : clé gardée dans le secret GitHub `TOPDECK_API_KEY`, crédit « Data provided by TopDeck.gg » affiché dans l'appli, aucun usage commercial, et aucun pseudo de joueur enregistré. Pour un rattrapage sur une longue période : Actions → « Mise à jour des données » → *Run workflow*, avec par exemple 365 jours.

**À la main**, pour des decks absents de TopDeck :

1. Copie `pipeline/modele_deck.txt` et remplis-le (une carte par ligne, `3 Nom`). Plusieurs decks peuvent se suivre, séparés par `---`.
2. `python pipeline/add_deck.py mon_fichier.txt` : le script reconnaît les cartes (il propose le bon nom en cas de faute), vérifie les règles de construction et écrit un JSON par deck dans `data/decks/`. Avec `--essai`, il vérifie sans rien écrire.
3. `python pipeline/build_meta.py` pour recalculer `data/meta.json`.

`python pipeline/add_deck.py --verifier` revérifie tous les decks déjà enregistrés, par exemple après une mise à jour des cartes.

## Comment l'appli trouve ses cartes

Elle cherche dans cet ordre : `data/cards.json`, puis le cache du téléphone, puis directement l'API Riftcodex. Si rien n'est accessible, elle passe en **mode démo** avec des cartes et statistiques fictives, clairement signalées.

## Qui fait quoi

- **Fait (le squelette) :** collection, import/export, règles de construction Riftbound (40 cartes, 3 exemplaires max, domaines de la Légende, cartes Signature, 12 runes, 3 champs de bataille), modes « ma collection » et « sans contrainte », budget, verrouiller/bannir, explications des cartes, vue « Comprendre ».
- **À toi (le cerveau) :** dans `pipeline/build_meta.py`, chercher les `TODO (Flo)` :
  - pondération temporelle des decks (suivre le méta pendant une extension) ;
  - plusieurs archétypes par Légende (clustering) ;
  - synergies par co-occurrence (lift) ;
  - un vrai `score` par carte (l'appli l'utilise directement s'il est présent) ;
  - démarrage à froid des nouvelles cartes ;
  - rôles des cartes via un LLM (champ `roles`) ;
  - évaluation dans `pipeline/evaluate.py`.

Côté appli, la partie qui décide est isolée dans `index.html`, section `4. CERVEAU` (objet `Cerveau`). La version actuelle est volontairement simple.

## Limites connues

- Les cartes de la dernière extension peuvent manquer dans l'API Riftcodex : les decks TopDeck qui les jouent sont gardés, avec ces cartes listées dans `unknown_cards`.

- Les prix sont **estimés selon la rareté** tant que `meta.json` ne contient pas de vrais prix.
- Sans decklists de tournoi, l'appli construit par heuristique (synergies, rôles, coût), donc ses choix sont moins fiables.
- Decklists : TopDeck.gg (API officielle). RiftDecks.com refuse la récupération automatique. Pour toute autre source, vérifier les conditions d'utilisation des sites avant toute récupération automatique.
