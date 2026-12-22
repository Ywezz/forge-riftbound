# Forge — deck builder Riftbound

Appli web (PWA) qui construit des decks du jeu de cartes Riftbound à partir de la collection de l'utilisateur, d'un budget d'achat et de statistiques de tournoi, et qui explique pourquoi chaque carte est dans le deck. Utilisée sur téléphone et sur PC, publiée sur GitHub Pages : https://ywezz.github.io/forge-riftbound/

Projet perso de Flo (data scientist junior), qui sert aussi de **projet de portfolio** pour sa recherche d'emploi. Il doit pouvoir expliquer et défendre chaque choix de data science en entretien.

## Répartition du travail — règle importante

- **La plomberie : tu peux la coder librement.** Interface (`index.html`), PWA (`sw.js`, manifest), récupération des cartes (`pipeline/fetch_cards.py`), workflow GitHub Actions, corrections de bugs, nouvelles fonctionnalités d'interface.
- **Le « cerveau » : c'est la partie de Flo.** Fichiers concernés : `pipeline/build_meta.py` (les fonctions marquées `TODO (Flo)`) et `pipeline/evaluate.py`, plus le choix des méthodes de recommandation et d'évaluation.
  - Là-dessus, **n'écris pas la solution à sa place**. Explique les concepts, propose des pistes, pose des questions, relis son code, signale les bugs et les biais (fuite de données dans l'évaluation, sur-apprentissage…), challenge-le comme le ferait un recruteur.
  - Écris du code dans ces fichiers seulement si Flo le demande explicitement pour un morceau précis, et explique-le ensuite.
  - La section `4. CERVEAU` de `index.html` (objet `Cerveau`) fait le lien côté appli : tu peux l'adapter pour qu'elle consomme ce que produit le pipeline, mais la logique de choix des cartes doit venir de Flo.

## Façon de travailler avec Flo

- Réponds en français.
- Il avance mieux avec des objectifs courts et concrets. Propose des étapes d'une séance (« aujourd'hui : les co-occurrences ») avec un résultat visible à la fin, plutôt que de grands chantiers ouverts.

## Architecture

```
index.html        appli entière en un seul fichier (HTML + CSS + JS, sans dépendance ni build)
sw.js             service worker (hors ligne). Changer CACHE ("forge-vN") quand index.html change beaucoup.
data/cards.json   cartes brutes de l'API Riftcodex (généré, ne pas éditer à la main)
data/meta.json    statistiques de tournoi (généré par build_meta.py) — PRIVÉ, ignoré par git ici
data/decks/       decklists de tournoi en entrée (format décrit en tête de build_meta.py) — PRIVÉ, ignoré par git ici
pipeline/fetch_decks.py  decklists via l'API TopDeck.gg (secret TOPDECK_API_KEY), un fichier data/decks/topdeck_<date>_<TID>.json par tournoi
pipeline/fetch_prices.py prix du marché TCGplayer via tcgcsv.com (1 synchro/jour max, User-Agent identifié, jamais depuis le navigateur), convertis en € → data/prices.json (privé). Cardmarket bloque les robots d'Anthropic : ne pas l'utiliser.
pipeline/infer_cards.py  cartes provisoires déduites des decks → data/cards_extra.json (privé) ; l'appli et add_deck.py les ajoutent à cards.json
pipeline/add_deck.py   saisie manuelle des decklists (texte → JSON vérifié, noms de cartes canoniques) ; --verifier revérifie data/decks/
pipeline/         scripts Python, bibliothèque standard uniquement pour l'instant
.github/workflows/update-data.yml   tourne chaque jour : fetch_cards.py, commit data/cards.json
Dépôt privé Ywezz/forge-data : secret TOPDECK_API_KEY, robot quotidien qui récupère ce code, lance fetch_decks.py, infer_cards.py puis build_meta.py, et commit decks + meta.json + cards_extra.json + topdeck_cards.json + prices.json en privé
```

Flux : API Riftcodex → `fetch_cards.py` → `data/cards.json` ; API TopDeck.gg → `fetch_decks.py` (+ saisie manuelle `add_deck.py`) → `data/decks/` → `build_meta.py` → `data/meta.json` ; l'appli lit les deux. Si un champ `score` existe pour une carte dans `meta.json`, l'appli l'utilise à la place du taux d'inclusion. Les synergies sont **par Légende** (choix de Flo) : `"synergies": {"Légende": {"Carte A": [["Carte B", lift], ...]}}`, listes triées par lift décroissant ; l'appli les lit avec `synergiesOf()`.

## Points d'attention

- **Code public, données privées — règle absolue.** Ne jamais committer `data/decks/*.json` ni `data/meta.json` (ni aucune statistique de méta : taux de jeu, taux de victoire) dans ce dépôt public, ni les publier sur GitHub Pages. Raison : la politique Riftbound de Riot refuse les applis qui publient ou conservent des « metagame-defining data ». Elles vivent dans le dépôt privé `forge-data`. Les résultats d'évaluation du modèle (hit@k…) peuvent être publics.
- L'appli doit afficher la mention Legal Jibber Jabber de Riot (déjà dans l'onglet collection, section « Données des cartes »).

- **Données des cartes (API Riftcodex)** : les impressions spéciales ont un suffixe dans le nom (« (Metal) », « (Alternate Art) »…) et certaines cartes existent sous deux noms (« Vi - Destructive » / « Vi, Destructive »). L'appli normalise les noms (`norm()`, `NameMap`) : toujours comparer les noms de cartes via ces outils, jamais avec `===`.
- `metadata.signature` dans l'API = carte **signée** (impression), pas carte **Signature** du jeu. Les cartes Signature se repèrent par `classification.supertype === "Signature"`.
- **Règles de construction** (règle 103 des règles officielles) : 1 Légende, deck principal de 40 cartes dont le Champion choisi (tag correspondant à la Légende), 3 exemplaires maximum par nom, cartes dans les domaines de la Légende, cartes Signature seulement avec leur Légende, 12 runes, 3 champs de bataille différents.
- Le texte des cartes est en anglais ; l'interface est en français.
- Le robot GitHub commit `data/` chaque jour : faire `git pull` avant de commencer et avant de pousser.
- **Source des decklists : TopDeck.gg** (API officielle gratuite). Leurs Developer Terms imposent : crédit « Data provided by TopDeck.gg » avec lien visible là où les données apparaissent (`TOPDECK_CREDIT` dans `index.html`), clé secrète (jamais dans le code ni l'appli), aucun usage commercial, minimum de données personnelles (**ne jamais enregistrer de pseudo ni d'identifiant de joueur**), 5 recherches de tournois par minute. L'API attend la clé seule dans `Authorization`, sans « Bearer ».
- RiftDecks.com refuse la récupération automatique par les services concurrents et bloque les robots IA (robots.txt) : ne pas l'utiliser.
- Les champs en plus des decks TopDeck (`players`, `top_cut`, `wins`, `win_rate`, `unknown_cards`…) sont décrits en tête de `fetch_decks.py`. Les cartes de la dernière extension peuvent manquer dans Riftcodex : `infer_cards.py` en fait des cartes provisoires (`metadata.provisional`, type et domaines déduits, coût et texte inconnus), remplacées dès que Riftcodex les a. L'API officielle Riot `riftbound-content-v1` refuse les clés de développement (403) : il faudrait une appli enregistrée et approuvée.
- Ne pas récupérer de decklists sur un site sans avoir vérifié ses conditions d'utilisation.

## Tester

```
python -m http.server 8000      # puis ouvrir http://localhost:8000
python pipeline/fetch_cards.py
python pipeline/add_deck.py --verifier
python pipeline/build_meta.py
```
Vérifier l'interface en largeur téléphone (~390 px) et PC (≥ 900 px) : la mise en page change à 900 px.
