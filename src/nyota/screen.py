"""Makes sense of one screen: its choices, or the question it asks."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MARK = re.compile(r"(?:(?<=\s)|^)(\d{1,3}|[#*])\s*(?:[.):\]]|-(?=\s))(?:\s+(?=\S)|(?=[^\W\d]))")
PLAIN = re.compile(r"^\s*(\d{1,2})\s+(?=[^\W\d])", re.M)

EXTRA = {"0", "00", "000", "98", "99", "#", "*"}  # keys that menus use outside the count

BACK = re.compile(r"\b(back|previous|return|main menu|home|start over|rudi|nyuma|mwanzo|menyu kuu|retour|pr[ée]c[ée]dent|accueil|voltar|in[ií]cio)\b", re.I)
LEAVE = re.compile(r"\b(exit|quit|cancel|close|toka|ondoka|ghairi|funga|quitter|annuler|sair|cancelar)\b", re.I)

# Words that ask the caller to type something.
PROMPT = re.compile(r"\b(enter|type|input|provide|key in|write|reply with|weka|ingiza|andika|jaza|entrez|saisissez|tapez|digite|insira|introduza|dd.?mm.?yy(yy)?)\b|[:?]\s*$", re.I)
CHOOSE = re.compile(r"\b(select|choose|pick|press|reply|enter|chagua|bonyeza|choisissez|tapez|escolha|digite)\b", re.I)

# What a question asks for, by the words in it. The first match wins.
ASKS = [(kind, re.compile(r"\b(" + words + r")\b", re.I)) for kind, words in (
    ("pin", r"pins?|nywila|neno la siri|namba ya siri|nambari ya siri|code secret|code pin"),
    ("password", r"password|passcode|mot de passe|senha"),
    ("amount", r"amounts?|how much|kiasi|shilingi ngapi|pesa ngapi|montant|combien|valor|quantia|deposit|price|bei"),
    ("phone", r"phone|mobile|msisdn|recipient|simu|t[ée]l[ée]phone|telefone|telem[oó]vel"),
    ("date", r"dates?|dob|birth|dd.?mm|tarehe|kuzaliwa|naissance"),
    ("age", r"age|how old|umri|[âa]ge|idade"),
    ("identity", r"id|passport|kitambulisho|account|akaunti|meter|mita|member|reference|identit[ée]|compte|conta"),
    ("count", r"how many|quantity|number of|kilos?|kgs?|bags?|acres?|ngapi|idadi|gunia|quantit[ée]|quantos"),
    ("name", r"names?|jina|majina|nom|nome|village|town|location|kijiji|mji|mahali|county|kaunti"),
)]

# A believable answer for each, chosen to be easy to recognise later.
ANSWERS = {
    "pin": ["4827"], "password": ["Kahawa4827", "4827"], "amount": ["150", "1000", "20"], "phone": ["0700000000", "254700000000"],
    "date": ["15/08/1994", "15081994", "1994-08-15", "15-08-1994"], "age": ["34"], "identity": ["23456789", "12345678"],
    "count": ["3"], "name": ["Amina Otieno"], "": ["1", "150", "Amina Otieno", "4827", "0700000000"],
}
# Answers that should be turned down, with what is wrong with them.
NONSENSE = {
    "pin": [("abcd", "letters")],
    "amount": [("abc", "letters"), ("0", "zero"), ("-50", "a negative number")],
    "phone": [("abc", "letters"), ("12", "two digits")],
    "date": [("99/99/9999", "a date that does not exist")],
    "age": [("abc", "letters"), ("999", "999 years")],
    "count": [("abc", "letters"), ("0", "zero"), ("-5", "a negative number")],
}


@dataclass
class Option:
    key: str
    label: str

    @property
    def goes_back(self) -> bool:
        return bool(BACK.search(self.label))

    @property
    def leaves(self) -> bool:
        return bool(LEAVE.search(self.label))


@dataclass
class Screen:
    text: str
    options: list[Option] = field(default_factory=list)
    question: bool = False  # waits for something typed, not for a choice
    asks: str = ""  # pin, amount, phone, ... going by the words

    @property
    def body(self) -> str:
        """The text without the choices."""
        return "\n".join(line for line in self.text.split("\n") if not find_options(line)).strip() if self.options else self.text

    @property
    def signature(self) -> str:
        """Equal for two screens that differ only in numbers and spacing."""
        body = re.sub(r"[+-]?\d[\d,.:/-]*", "#", self.text)
        return re.sub(r"\s+", " ", body).strip().lower() + "|" + ",".join(o.key for o in self.options)


def shown_again(old: Screen, new: Screen) -> bool:
    """Whether a screen is an earlier one, perhaps under a line of complaint."""
    flat = lambda text: re.sub(r"\s+", " ", text).strip().lower()
    return new.options == old.options and flat(old.body) in flat(new.body)


def find_options(text: str) -> list[Option]:
    marks, last = [], None
    for m in MARK.finditer(text):
        at_line_start = not text[:m.start()].rpartition("\n")[2].strip()
        # "1. Yes 2. No" is a list even on one line; "you owe 300. Pay:" is not.
        follows = m[1] in EXTRA or (last is not None and m[1].isdigit() and int(m[1]) == last + 1)
        if at_line_start or (follows if marks else m[1] == "1"):
            marks.append(m)
            last = int(m[1]) if m[1].isdigit() else last
    if not marks:
        # "1 Balance / 2 Airtime" counts as a menu, "3 bags left" does not.
        plain = list(PLAIN.finditer(text))
        keys = [int(m[1]) for m in plain]
        if len(plain) > 1 and all(b == a + 1 or str(b) in EXTRA for a, b in zip(keys, keys[1:])):
            marks = plain
    options = []
    for m, after in zip(marks, marks[1:] + [None]):
        # A label ends with its line, unless the next choice follows on the same one.
        label = text[m.end():after.start() if after else len(text)].strip().split("\n")[0].strip()
        if label:
            options.append(Option(m[1], label))
    return options


def read(text: str) -> Screen:
    options = find_options(text)
    if any(not o.goes_back and not o.leaves for o in options):
        return Screen(text, options)
    # What is left may be a question that also offers "0. Back".
    body = Screen(text, options).body.strip()
    kind = subject(body)
    question = bool(PROMPT.search(body)) or bool(kind and not options and len(body.split()) <= 4 and not re.search(r"\d", body))
    return Screen(text, options, question, kind)


def subject(body: str) -> str:
    """What a text asks for. The sentence that does the asking counts most."""
    sentences = [s for s in re.split(r"(?<=[.!?:])\s|\n", body) if s.strip()][::-1]
    for sentence in sorted(sentences, key=lambda s: not PROMPT.search(s)):
        for kind, words in ASKS:
            if words.search(sentence):
                return kind
    return ""
