# Forge — deck builder Riftbound

Appli web installable (PWA) qui construit des decks Riftbound à partir de ta collection, d'un budget d'achat et des statistiques de tournoi. Elle explique aussi pourquoi chaque carte est dans le deck. Elle fonctionne sur téléphone et sur PC, et hors ligne une fois chargée.

## Ce qu'il y a dedans

```
index.html                 l'appli (un seul fichier : interface + logique)
manifest.webmanifest       pour l'installer sur l'écran d'accueil
sw.js                      fonctionnement hors ligne
icon.svg
data/cards.json            cartes (produit par le pipeline)
data/meta.json             statistiques de tournoi (privé, absent du dépôt public)
data/decks/                decklists de tournoi (privé, absent du dépôt public)
pipeline/fetch_cards.py    ✅ télécharge les cartes (API Riftcodex)
pipeline/build_meta.py     🧠 version 0 + TODO : la partie data science
pipeline/infer_cards.py    ✅ cartes provisoires déduites des decks (extension absente de Riftcodex)
pipeline/add_deck.py       ✅ saisie manuelle de decklists (texte → JSON vérifié)
pipeline/modele_deck.txt   modèle de saisie à copier
pipeline/fetch_decks.py    ✅ decklists de tournoi via l'API TopDeck.gg (lancé par le dépôt privé)
pipeline/evaluate.py       ⏳ évaluation (« je cache une carte, est-ce qu'il la retrouve ? »)
.github/workflows/update-data.yml   mise à jour automatique des cartes chaque jour
```

## Mise en ligne (GitHub Pages)

1. Crée un dépôt GitHub et envoie-y tout le dossier.
2. Dans Settings → Pages, choisis « Deploy from a branch », branche `main`, dossier `/ (root)`.
3. Dans Actions, lance « Mise à jour des cartes » une première fois (bouton *Run workflow*). Ensuite, elle tourne chaque jour toute seule.
4. Ouvre l'adresse GitHub Pages sur ton téléphone, puis « Ajouter à l'écran d'accueil ».

En local : `python -m http.server` dans le dossier, puis ouvre http://localhost:8000.

## Données et conformité

**Le code est public, les données de tournoi sont privées.** Les decklists (`data/decks/`) et les statistiques (`data/meta.json`) ne sont jamais publiées dans ce dépôt ni sur GitHub Pages : elles vivent dans un dépôt privé, `forge-data`. L'appli en ligne fonctionne donc sans statistiques de tournoi (par heuristique) ; la version complète tourne en local.

Pourquoi :
- **Politique de Riot.** La [politique Riftbound pour les développeurs](https://developer.riotgames.com/policies/riftbound) refuse les applis qui « publient ou conservent des données qui définissent le métagame » (taux de jeu ou de victoire des decks et des cartes). Garder ces statistiques privées, pour un usage personnel, est le choix le plus prudent pour un projet perso.
- **Source des decklists : [TopDeck.gg](https://topdeck.gg)**, via leur API officielle et gratuite. Leurs conditions sont respectées : clé gardée dans un secret GitHub, crédit « Data provided by TopDeck.gg » affiché dans l'appli dès que leurs données apparaissent, aucun usage commercial, et **aucun pseudo ni identifiant de joueur enregistré** (seulement le classement et le deck).
- **RiftDecks.com n'est pas utilisé** : son robots.txt refuse la récupération automatique par les services concurrents et bloque les robots d'IA.
- **Données des cartes** : API communautaire [Riftcodex](https://riftcodex.com), projet de fans non affilié à Riot.

Forge was created under Riot Games' "Legal Jibber Jabber" policy using assets owned by Riot Games. Riot Games does not endorse or sponsor this project.

### Le dépôt privé `forge-data`

Il contient la clé TopDeck (secret `TOPDECK_API_KEY`), les decks et `meta.json`. Son robot quotidien récupère le code public, lance `fetch_decks.py`, `infer_cards.py` puis `build_meta.py`, et enregistre le résultat en privé (decks, `meta.json`, cartes provisoires).

Pour utiliser l'appli avec les vraies données, sur ton ordinateur :

```
git clone https://github.com/Ywezz/forge-riftbound.git
git clone https://github.com/Ywezz/forge-data.git
cp -r forge-data/data/. forge-riftbound/data/      # ignoré par git dans le dépôt public
cd forge-riftbound && python -m http.server 8000   # puis http://localhost:8000
```

### Ajouter des decks à la main

Pour des decks absents de TopDeck, dans ta copie locale (après la copie ci-dessus) :

1. Copie `pipeline/modele_deck.txt` et remplis-le (une carte par ligne, `3 Nom`). Plusieurs decks peuvent se suivre, séparés par `---`.
2. `python pipeline/add_deck.py mon_fichier.txt` : le script reconnaît les cartes (il propose le bon nom en cas de faute), vérifie les règles de construction et écrit un JSON par deck dans `data/decks/`. Avec `--essai`, il vérifie sans rien écrire.
3. Recopie les nouveaux fichiers de `data/decks/` dans `forge-data/data/decks/` et pousse-les dans le dépôt privé.

`python pipeline/add_deck.py --verifier` revérifie tous les decks enregistrés.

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

- Les cartes de la dernière extension peuvent manquer dans l'API Riftcodex (Radiance, en décembre 2026). En attendant, `infer_cards.py` les déduit des decks de tournoi (`data/cards_extra.json`, privé) : type d'après la zone où elles sont jouées, domaines d'après les Légendes qui les jouent. Leur coût, texte et image restent inconnus ; l'appli les marque « provisoire ». L'API officielle de Riot (`riftbound-content-v1`) n'est pas accessible avec une clé de développement (403).
- Les prix sont **estimés selon la rareté** tant que `meta.json` ne contient pas de vrais prix.
- La version en ligne n'a pas les statistiques de tournoi (elles sont privées) : elle construit par heuristique (synergies, rôles, coût), donc ses choix sont moins fiables que la version locale.
