"""Dials a service again and again until every choice has been tried."""
from __future__ import annotations

import re
from collections import Counter, deque
from dataclasses import dataclass, field

from .gateway import Gateway, Reply, Session
from .screen import ANSWERS, Screen, read, shown_again

# How services say no to something typed.
REFUSED = re.compile(
    r"\b(invalid|not (a )?valid|wrong|incorrect|try again|not (recogni[sz]ed|found|allowed)|unknown|must be|numbers only|digits only|"
    r"si sahihi|sio sahihi|siyo sahihi|batili|jaribu tena|haipatikani|haipo|kosa|invalide|incorrecte?|r[ée]essayez|erreur|inv[áa]lid[oa]|tente novamente|error)\b", re.I)
RISKY = re.compile(
    r"\b(pay|send|transfer|withdraw|buy|purchase|confirm|accept|agree|yes|proceed|submit|delete|remove|unsubscribe|subscribe|borrow|"
    r"lipa|tuma|toa|nunua|thibitisha|kubali|ndiyo|ndio|futa|kopa|payer|envoyer|acheter|confirmer|oui|pagar|enviar|comprar|confirmar|sim)\b", re.I)


@dataclass
class Exit:
    """What one answer did at one screen."""
    answer: str
    label: str
    reply: Reply
    to: int | None = None  # the place it led to, None when it led nowhere
    kind: str = "choice"  # choice, typed
    back: bool = False  # led to a screen already passed on the way


@dataclass
class Place:
    """One screen, as reached by one sequence of answers."""
    id: int
    root: int
    path: tuple[str, ...]
    reply: Reply
    screen: Screen
    parent: int | None = None
    exits: list[Exit] = field(default_factory=list)
    typed: dict[int, str] = field(default_factory=dict)  # position in path -> what was asked there
    skipped: str = ""  # why it was not explored further

    @property
    def signature(self) -> str:
        return self.screen.signature


@dataclass
class Root:
    """A first screen, and what the caller did in earlier calls to get it."""
    first: int
    earlier: tuple[str, ...] | None = None


class OutOfBudget(Exception):
    pass


@dataclass
class Settings:
    answers: dict = field(default_factory=dict)  # "what the screen says" or a kind -> what to type
    phone: str = ""  # one fixed caller; a new one for every call when empty
    max_requests: int = 5000
    max_depth: int = 12
    variants: int = 4  # how often to explore screens that look the same
    skip_risky: bool = False
    limit: int = 182
    slow: float = 3.0
    session: float = 180.0
    ignore: tuple[str, ...] = ()


class Crawl:
    def __init__(self, gateway: Gateway, settings: Settings | None = None):
        self.gateway, self.settings = gateway, settings or Settings()
        self.places: list[Place] = []
        self.roots: list[Root] = []
        self.requests = self.callers = 0
        self.slowest: list[tuple[float, tuple[str, ...]]] = []
        self.unsteady: list[tuple[int, tuple[str, ...], Reply]] = []  # same answers, another screen
        self.leaks: list[tuple[tuple[str, ...], Reply]] = []  # someone else's number shown
        self.unanswered: list[int] = []
        self.stopped = ""

    # Calling

    def caller(self) -> str:
        """A number of the usual length that belongs to nobody."""
        self.callers += 1
        return self.settings.phone or f"+2540{self.callers:08d}"

    def count(self, reply: Reply, session: Session) -> Reply:
        self.requests += 1
        if reply.seconds > self.settings.slow:
            self.slowest.append((reply.seconds, tuple(session.sent)))
        # Every caller has a number of their own, so any other one is a leak.
        if any(number != session.phone.lstrip("+") for number in re.findall(r"2540\d{8}", reply.text)):
            self.leaks.append((tuple(session.sent), reply))
        return reply

    def step(self, session: Session, answer: str | None) -> Reply:
        if self.requests >= self.settings.max_requests:
            raise OutOfBudget
        return self.count(session.dial() if answer is None else session.send(answer), session)

    def call(self, root: Root | None, path: tuple[str, ...], phone: str = "") -> tuple[Session, list[Reply]]:
        """Dial and give the answers one by one, stopping when the call ends."""
        phone = phone or self.caller()
        if root and root.earlier is not None:
            self.call(None, root.earlier, phone)
        session = self.gateway.session(phone)
        replies = [self.step(session, None)]
        for answer in path:
            if not replies[-1].more:
                break
            replies.append(self.step(session, answer))
        return session, replies

    def ask(self, place: Place, *answers: str) -> Reply | None:
        """What the service says to some answers given at a place."""
        for _ in range(2):
            _, replies = self.call(self.roots[place.root], place.path + answers)
            at = len(place.path)
            if len(replies) > at and read(replies[at].text).signature == place.signature:
                return replies[-1] if len(replies) == at + len(answers) + 1 else None
        if len(self.unsteady) < 20 and all(p != place.id for p, _, _ in self.unsteady):
            self.unsteady.append((place.id, place.path, replies[-1]))
        return None

    # Exploring

    def run(self) -> Crawl:
        try:
            self.explore(None)
            self.redial()
        except OutOfBudget:
            self.stopped = f"stopped after {self.requests} requests"
        return self

    def redial(self):
        """Callers who finished something may be greeted differently next time."""
        if self.settings.phone:
            return
        first = self.places[self.roots[0].first]
        known = {first.signature}
        for place in [p for p in self.places if not p.reply.more and not p.reply.error and p.path][:60]:
            phone = self.caller()
            self.call(None, place.path, phone)
            _, (reply,) = self.call(None, (), phone)
            signature = read(reply.text).signature
            if signature not in known and len(self.roots) < 4:
                known.add(signature)
                self.explore(place.path)

    def explore(self, earlier: tuple[str, ...] | None):
        root = Root(len(self.places), earlier)
        self.roots.append(root)
        _, (reply,) = self.call(root, ())
        queue = deque([self.add(None, (), reply)])
        seen: Counter = Counter()
        while queue:
            place = queue.popleft()
            if not place.reply.more:
                continue
            seen[place.signature] += 1
            if seen[place.signature] > self.settings.variants:
                place.skipped = "looks like screens already explored"
            elif len(place.path) >= self.settings.max_depth:
                place.skipped = "too deep"
            else:
                queue.extend(self.expand(place))

    def add(self, parent: Place | None, path: tuple[str, ...], reply: Reply, asked: str = "") -> Place:
        typed = dict(parent.typed) if parent else {}
        if asked:
            typed[len(path) - 1] = asked
        place = Place(len(self.places), len(self.roots) - 1, path, reply, read(reply.text), parent.id if parent else None, typed=typed)
        self.places.append(place)
        return place

    def ancestors(self, place: Place):
        while place is not None:
            yield place
            place = self.places[place.parent] if place.parent is not None else None

    def expand(self, place: Place) -> list[Place]:
        found = []
        for option in place.screen.options:
            if self.settings.skip_risky and RISKY.search(option.label):
                place.skipped = "some choices could move money or change data"
                continue
            reply = self.ask(place, option.key)
            if reply:
                self.follow(place, Exit(option.key, option.label, reply), found)
        if place.screen.question or not any(not o.goes_back and not o.leaves for o in place.screen.options):
            self.answer(place, found)
        return found

    def follow(self, place: Place, exit: Exit, found: list[Place], asked: str = ""):
        place.exits.append(exit)
        old = self.passed(place, exit.reply)
        if old:
            exit.to, exit.back = old.id, old is not place
            return
        new = self.add(place, place.path + (exit.answer,), exit.reply, asked)
        exit.to = new.id
        found.append(new)

    def passed(self, place: Place, reply: Reply) -> Place | None:
        """The screen on the way here that a reply shows again, if any."""
        screen = read(reply.text)
        if not reply.more:
            return None
        return next((old for old in self.ancestors(place) if old.signature == screen.signature or shown_again(old.screen, screen)), None)

    def candidates(self, place: Place) -> list[str]:
        said, kind = place.screen.text.lower(), place.screen.asks
        own = [v for k, v in self.settings.answers.items() if k.lower() == kind or (k and k.lower() in said)]
        return [str(x) for v in own for x in (v if isinstance(v, list) else [v])] + ANSWERS[kind] + ANSWERS[""]

    def answer(self, place: Place, found: list[Place]):
        """Type believable things until one is taken.

        A screen that does not look like a question gets the same treatment,
        but there an answer must do better than gibberish does."""
        taken = [o.key for o in place.screen.options]
        failed, returned, sure = None, None, place.screen.question
        gibberish = None if sure else self.ask(place, "xq")
        if not sure and gibberish is None:
            return
        for text in list(dict.fromkeys(self.candidates(place))):
            if text in taken:
                continue
            reply = self.ask(place, text)
            if reply is None:
                continue
            exit = Exit(text, f"types {text}", reply, kind="typed")
            if reply.error:
                failed = failed or exit
            elif self.passed(place, reply):
                returned = returned or (exit if not self.turned_down(reply) and self.passed(place, reply) is not place else None)
            elif not self.turned_down(reply) and (sure or read(reply.text).signature != read(gibberish.text).signature):
                place.screen.question = True
                self.follow(place, exit, found, place.screen.asks or "text")
                return
        if not sure:
            return
        if failed or returned:
            self.follow(place, failed or returned, found, place.screen.asks or "text")
        else:
            self.unanswered.append(place.id)

    @staticmethod
    def turned_down(reply: Reply) -> bool:
        return bool(REFUSED.search(read(reply.text).body))


