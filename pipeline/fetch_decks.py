"""Récupération des decklists de tournoi → data/decks/*.json

À FAIRE. Pistes de sources (vérifier d'abord leurs conditions d'utilisation
et préférer une API ou un export officiel au scraping) :
  - sites communautaires de decklists Riftbound (résultats de Regionals, etc.) ;
  - saisie manuelle de decks vus en tournoi local (même format JSON).

En attendant : saisie manuelle avec pipeline/add_deck.py.
RiftDecks.com : récupération interdite aux services concurrents et aux robots IA
(robots.txt), donc pas de récupération automatique sans leur accord écrit.

Chaque deck doit suivre le format décrit en haut de build_meta.py.
Un exemple est dans pipeline/exemple_deck.json.
"""

if __name__ == "__main__":
    raise SystemExit("Source de decklists à choisir — voir la docstring.")
