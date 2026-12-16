"""Évaluation du cerveau : est-ce qu'il retrouve ce que jouent les bons joueurs ?

Idée (à coder, partie de Flo) — test « je cache une carte » :
  1. Séparer les decks par date : les plus anciens pour construire meta.json,
     les plus récents pour tester (jamais l'inverse, sinon on triche).
  2. Pour chaque deck de test, retirer une carte (ou 5) et demander au modèle
     de compléter le deck.
  3. Mesurer : la carte retirée est-elle dans le top 1 / top 5 des propositions ?
     (hit@1, hit@5), et quelle part des 40 cartes est retrouvée en reconstruisant
     tout le deck depuis la seule Légende ?
  4. Comparer à des références simples : « les cartes les plus jouées toutes
     Légendes confondues », et le modèle de la version 0.

Usage :  python pipeline/evaluate.py
"""

if __name__ == "__main__":
    raise SystemExit("À implémenter — voir la docstring pour la méthode.")
