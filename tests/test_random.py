"""Many made-up services. Nyota must stay silent on those without mistakes,
and find a single mistake planted anywhere in the others."""
import random

import pytest

from nyota import check

WORDS = ("Balance Loans Savings Weather Prices Seeds Fertiliser Clinics Schools Buses Tickets Jobs News Sports Members Farms Dairy Tea Coffee Rice "
         "Salio Mikopo Akiba Hali Bei Mbegu Mbolea Hospitali Shule Mabasi Tiketi Kazi Habari Michezo Wanachama Shamba Maziwa Chai Kahawa Mchele").split()
QUESTIONS = [
    ("Enter amount in KES", lambda a: a.isdigit() and 10 <= int(a) <= 70000), ("Weka PIN yako", lambda a: a.isdigit() and len(a) == 4),
    ("Enter your full name", lambda a: a.replace(" ", "").isalpha() and " " in a), ("How many bags?", lambda a: a.isdigit() and 0 < int(a) < 100),
    ("Weka namba ya simu", lambda a: a.isdigit() and len(a) in (10, 12)), ("Date of birth (DD/MM/YYYY)", lambda a: len(a) == 10 and a[2] == a[5] == "/" and int(a[:2]) < 32),
    ("Umri wako ni miaka mingapi?", lambda a: a.isdigit() and 0 < int(a) < 120),
]
REFUSALS = ["Invalid choice.", "Sorry, that did not work.", "Chaguo si sahihi.", "Try again.", "Pole, jaribu tena."]


def tree(rnd, depth, names):
    """("menu", title, children, paging) | ("ask", question, valid, next) | ("end", text)"""
    kind = rnd.random()
    title = " ".join(next(names) for _ in range(2))
    if depth == 0 or (depth < 3 and kind < 0.25):
        return ("end", f"{title}: {rnd.randint(1, 9999)} units.")
    if kind < 0.55 and depth < 4:
        words, valid = rnd.choice(QUESTIONS)
        return ("ask", f"{title}. {words}", valid, tree(rnd, depth - 1, names))
    return ("menu", title, [(next(names), tree(rnd, depth - 1, names)) for _ in range(rnd.randint(2, 4))])


def all_nodes(node):
    yield node
    for child in [c for _, c in node[2]] if node[0] == "menu" else [node[3]] if node[0] == "ask" else []:
        yield from all_nodes(child)


def service(seed, plant=""):
    rnd = random.Random(seed)

    def endless():
        n = 0
        while True:
            for w in rnd.sample(WORDS, len(WORDS)):
                yield w + (" " + "abcdefghijklmnopqrstuvwxyz"[n % 26] * (1 + n // 26) if n else "")
            n += 1
    root = tree(rnd, 4, endless())
    while root[0] != "menu":
        root = tree(rnd, 4, endless())
    refusal, mark, back, home = rnd.choice(REFUSALS), rnd.choice([". ", ") ", ": "]), rnd.choice(["Back", "Rudi", "Go back"]), rnd.random() < 0.5
    dropping = rnd.random() < 0.3  # after a mistake: back to the first screen
    # The one screen that gets the mistake.
    menus = [n for n in all_nodes(root) if n[0] == "menu"]
    spot = rnd.choice({"dead-choice": menus, "typo-breaks": menus, "typo-ends": menus, "left-open": [n for n in all_nodes(root) if n[0] == "end"],
                       "accepts-nonsense": [n for n in all_nodes(root) if n[0] == "ask" and "name" not in n[1]] or [None]}.get(plant, list(all_nodes(root))))

    def show(node, deep):
        if node[0] == "end":
            return ("CON " if plant == "left-open" and node is spot else "END ") + node[1] + ("x" * 170 if plant == "too-long" and node is spot else "")
        lines = [node[1]] + ([f"{i}{mark}{label}" for i, (label, _) in enumerate(node[2], 1)] if node[0] == "menu" else [])
        return "CON " + "\n".join(lines + ([f"0{mark}{back}"] if deep else []) + (["00" + mark + "Main menu"] if deep and home else [])
                                 + (["x" * 180] if plant == "too-long" and node is spot else []) + (["Hi null"] if plant == "placeholder" and node is spot else []))

    def handle(session, phone, text):
        stack, note = [root], ""
        for a in text.split("*") if text else []:
            node, note = stack[-1], ""
            if len(stack) > 1 and a == "0":
                stack.pop()
            elif len(stack) > 1 and a == "00" and home:
                stack = [root]
            elif node is spot and plant == "dead-choice" and a == "2":
                note = refusal + "\n"
                stack = [root] if dropping else stack
            elif node[0] == "menu" and a.isdigit() and 1 <= int(a) <= len(node[2]) and a == str(int(a)):
                stack.append(node[2][int(a) - 1][1])
            elif node[0] == "ask" and (node[2](a) or (node is spot and plant == "accepts-nonsense")):
                stack.append(node[3])
            elif node is spot and plant == "typo-breaks":
                raise ValueError(a)
            elif node is spot and plant == "typo-ends":
                return "END " + refusal
            else:
                note = refusal + "\n"
                stack = [root] if dropping else stack
        shown = show(stack[-1], len(stack) > 1)
        return shown[:4] + note + shown[4:]
    handle.planted = spot is not None
    return handle


@pytest.mark.parametrize("seed", range(40))
def test_no_false_alarms(seed):
    result = check(service(seed), max_requests=20000)
    assert [(f.code, f.path, f.detail) for f in result.findings] == []


@pytest.mark.parametrize("plant", ["dead-choice", "typo-breaks", "typo-ends", "accepts-nonsense", "left-open", "too-long"])
@pytest.mark.parametrize("seed", range(15))
def test_one_mistake_is_found(seed, plant):
    handle = service(seed, plant)
    if handle.planted:
        assert plant in {f.code for f in check(handle, max_requests=20000).findings}
