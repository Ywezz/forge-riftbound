from build_meta import synergies

decks = [
    {"legend": "L", "main": {"A": 3, "B": 3, "S": 3}},
    {"legend": "L", "main": {"A": 2, "B": 1, "S": 3}},
    {"legend": "L", "main": {"C": 3, "S": 3}},
    {"legend": "L", "main": {"C": 3, "D": 2, "S": 3}},
]
r = synergies(decks, min_support=2)
print(r)
assert r["L"]["A"] == [["B", 2.0]]
assert r["L"]["B"] == [["A", 2.0]]
assert r["L"]["S"] == []          # S est partout : pas de synergie
print("Tous les tests passent")
