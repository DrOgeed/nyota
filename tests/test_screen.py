import pytest

from nyota.screen import read, shown_again
from nyota.text import measure, simplify


@pytest.mark.parametrize("text, choices", [
    ("Welcome\n1. Balance\n2. Send money\n0. Back", "1 2 0"),
    ("Choose: 1) Yes 2) No", "1 2"),
    ("1 Prices\n2 Weather\n3 Exit", "1 2 3"),
    ("Bei ya 1.5kg\n1.Mahindi\n2.Maharagwe\n#. Rudi", "1 2 #"),
    ("You owe 300. Pay:\n1. Now\n2. Later", "1 2"),
    ("1- Maize\n2- Beans\n00- Home", "1 2 00"),
    ("Total: 2. 50\n1. OK", "1"),
    ("Your balance is KES 1.50", ""),
    ("3 bags left. Enter quantity:", ""),
    ("Paid on 12. January", ""),
    ("1. 100MB @20\n2. 1GB @99\n98. More", "1 2 98"),
])
def test_choices(text, choices):
    assert " ".join(o.key for o in read(text).options) == choices


@pytest.mark.parametrize("text, kind", [
    ("Enter amount (min 10)", "amount"), ("Enter amount\n0. Back", "amount"), ("Weka PIN yako", "pin"), ("Enter ID number", "identity"),
    ("Kiasi", "amount"), ("Date of birth (dd/mm/yyyy):", "date"), ("Entrez votre nom", "name"), ("Weka namba ya simu", "phone"),
    ("What is wrong with the crop?", ""),
    ("Bei Shambani. Umri wako ni miaka mingapi?", "age"), ("Weka kiasi. Kisichozidi salio la akaunti yako", "amount"),
])
def test_questions(text, kind):
    screen = read(text)
    assert screen.question and screen.asks == kind


@pytest.mark.parametrize("text", ["Thank you for joining.", "Your account balance is 100\n0. Back", "Choose\n1. Yes\n2. No"])
def test_not_questions(text):
    assert not read(text).question


def test_the_same_screen_under_a_complaint():
    assert shown_again(read("Choose\n1. Yes\n2. No"), read("Invalid!\nChoose\n1. Yes\n2. No"))
    assert not shown_again(read("Choose\n1. Yes\n2. No"), read("Choose\n1. Yes\n2. Later"))


def test_size():
    assert measure("a" * 182).fits and not measure("a" * 183).fits
    assert measure("[a]").used == 5  # brackets take two places
    assert measure("a" * 80 + "’").fits is False
    assert (measure("Mũthuri").encoding, measure("Mũthuri").limit, measure("Mũthuri").odd) == ("UCS-2", 80, "ũ")
    assert measure("👍").used == 2
    assert measure(simplify("“Karibu” – it’s…")).encoding == "GSM-7"
    assert measure("a’", limit=160).limit == 70
