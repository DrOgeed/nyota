"""What can be wrong with a USSD service, and how to notice."""
from __future__ import annotations

import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import text
from .crawl import Crawl, Exit, OutOfBudget, Place
from .gateway import Reply
from .screen import CHOOSE, NONSENSE, PROMPT, read, shown_again

# code: (level, what it means, what to do about it)
RULES = {
    "broken": ("error", "An answer the screen asks for gets no usable reply: a server error, silence, or a reply the gateway cannot read.", "Look for that input in the server log and answer every path with a valid reply."),
    "too-long": ("error", "The screen does not fit in one USSD message, so callers may not see all of it.", "Shorten it or split it over two screens."),
    "dead-choice": ("error", "A listed choice does nothing, or is treated like a mistyped number.", "Handle the choice or take it off the screen."),
    "typo-breaks": ("error", "A mistyped choice crashes the service.", "Give every menu a reply for input it does not expect."),
    "typo-traps": ("error", "After a mistyped choice the right one no longer works. This happens when the code matches the whole history of answers, which now holds the mistake.", "Drop refused answers from the history before matching it."),
    "back-traps": ("error", "After going back, the choices on that screen no longer work.", "Resolve \"back\" steps in the history of answers before matching it."),
    "left-open": ("error", "The screen asks for nothing, yet the call stays open and waits.", "End the call here, or offer a choice such as 0. Back."),
    "ends-early": ("error", "The screen asks for an answer, but the call has already ended.", "Keep the call open here."),
    "placeholder": ("error", "A value is missing and the caller sees the code's stand-in for it.", "Check the value before it goes into the text."),
    "leaks-code": ("error", "The caller sees an error trace or markup meant for developers.", "Log the details and show a plain sentence."),
    "shows-pin": ("error", "A PIN or password the caller typed is shown on a later screen.", "Never repeat it. Show stars if something must be shown."),
    "mixed-calls": ("error", "Two calls at the same time disturb each other.", "Keep state per session ID, not in shared variables."),
    "same-number": ("error", "Two choices on one screen share a number.", "Number each choice once."),
    "accepts-nonsense": ("warning", "Something that cannot be right is accepted like a good answer.", "Check the answer and ask again when it cannot be right."),
    "typo-accepted": ("warning", "A number that is not on the menu leads somewhere anyway.", "Refuse numbers that are not listed."),
    "typo-ends": ("warning", "A mistyped choice ends the call, and the caller has to dial again.", "Show the menu again with a short note."),
    "not-repeatable": ("warning", "When the gateway sends the same request twice, the second reply is different. A retry could then skip a step or act twice.", "Work out the screen from the request, or remember the last request and its reply."),
    "resumes": ("warning", "Someone who hangs up halfway and dials again lands in the middle of the old call.", "Start afresh for a new session ID, or offer the caller the choice."),
    "unsteady": ("warning", "The same answers lead to different screens on different calls.", "Look for state shared between callers, or for content that changes at random."),
    "nearly-full": ("warning", "The screen is longer than 160 characters. The standard allows 182, but some gateways stop at 160.", "Keep to 160 if you do not know what your gateway allows."),
    "costly-character": ("warning", "One unusual character cuts the room on the screen from 182 characters to 80.", "Replace it with one from the basic alphabet."),
    "slow": ("warning", "A reply takes long. Waiting counts towards the time limit of the call.", "Move slow work out of the reply."),
    "skipped-number": ("warning", "The numbering of the choices has a gap.", "Check whether a choice went missing."),
    "untranslated": ("warning", "A screen in one language branch is word for word the same as in the other.", "Translate it."),
    "long-journey": ("note", "Getting to the end may take longer than the call is allowed to last. The time is an estimate.", "Ask for less, or let the caller continue later."),
    "no-way-back": ("note", "The screen offers no way back, so a wrong turn means dialling again.", "Add 0. Back."),
    "not-explored": ("note", "Nyota could not get past this screen.", "Tell Nyota what to type, see \"answers\" in the README."),
}
LEVELS = ("error", "warning", "note")

PLACEHOLDER = re.compile(r"\bundefined\b|\bnull\b|\bNone\b(?! of\b)|\bNaN\b|\[object \w+\]|\{\{?\s*[\w.]+\s*\}?\}|%[sd]\b|%\(\w+\)s|\$\{[^}]*\}|\$[a-z_]\w+|<%|%>|\blorem ipsum\b|\bTODO\b|(?<=[A-Za-z]) [.,](?=\s|$)")
LEAK = re.compile(r"Traceback \(|\b\w+(Error|Exception)\b: |SQLSTATE|\bORA-\d|ECONNREFUSED|Fatal error|Undefined (variable|index|array key|offset)|/var/www|node_modules|\bat \S+ \(.*:\d+\)|</?[a-z]\w*[^>\d]*>|&(amp|lt|gt|quot|nbsp|#\d+);", re.I)
LANGUAGE = re.compile(r"\b(english|kiswahili|swahili|fran[çc]ais|french|portugu[êe]s|luganda|kinyarwanda|hausa|yor[uù]b[áa]|igbo|twi|zulu|amharic|somali|af-?soomaali)\b", re.I)
PAGING = re.compile(r"\b(next|more|refresh|continue|zaidi|endelea|mbele|suivant|plus|mais|pr[óo]xim[oa])\b", re.I)


@dataclass
class Finding:
    code: str
    path: tuple[str, ...]  # the answers that lead there
    detail: str  # what happened in this case
    screen: str = ""  # the screen it happened on
    place: int | None = None
    more: list[tuple[str, ...]] = field(default_factory=list)  # other paths with the same problem
    fix: str = ""

    @property
    def level(self) -> str:
        return RULES[self.code][0]


def seconds(crawl: Crawl, place: Place) -> float:
    """Rough time a caller needs to get here: reading at 14 characters a
    second, a second and a half per key, and three seconds per round trip."""
    total = 3.0
    for at in range(len(place.path)):
        spot = next(p for p in crawl.ancestors(place) if len(p.path) == at)
        total += len(spot.screen.text) / 14 + len(place.path[at]) * 1.5 + 3 + min(spot.reply.seconds, 30)
    return total


class Checks:
    def __init__(self, crawl: Crawl):
        self.crawl, self.found = crawl, {}
        self.gateway, self.settings = crawl.gateway, crawl.settings

    def add(self, code: str, place: Place | None, detail: str, key: object = None, path: tuple[str, ...] | None = None, fix: str = ""):
        if code in self.settings.ignore:
            return
        path = path if path is not None else place.path if place else ()
        key = (code, key if key is not None else place.signature if place else detail)
        if key in self.found:
            if path not in self.found[key].more and path != self.found[key].path:
                self.found[key].more.append(path)
        else:
            self.found[key] = Finding(code, path, detail, place.screen.text if place else "", place.id if place else None, fix=fix or RULES[code][2])

    def run(self) -> list[Finding]:
        for place in self.crawl.places:
            self.look(place)
        self.languages()
        for place, _, reply in self.crawl.unsteady:
            self.add("unsteady", self.crawl.places[place], f"On another call the same answers led to {quote(reply)}.")
        for id in self.crawl.unanswered:
            self.add("not-explored", self.crawl.places[id], "None of the answers Nyota tried was accepted.")
        for took, path in sorted(self.crawl.slowest, reverse=True):
            self.add("slow", None, f"The reply took {took:.1f} seconds.", key="slow", path=path)
        try:
            for probe in (self.mistakes, self.after_back, self.nonsense, self.repeats, self.two_calls, self.hang_up):
                probe()
        except OutOfBudget:
            self.crawl.stopped = f"stopped after {self.crawl.requests} requests"
        order = {code: i for i, code in enumerate(RULES)}
        return sorted(self.found.values(), key=lambda f: (order[f.code], len(f.path), f.path))

    # What can be seen on a single screen

    def look(self, place: Place):
        reply, screen, body = place.reply, place.screen, place.screen.text
        if reply.error:
            self.add("broken", place, reply.error[0].upper() + reply.error[1:] + ".", key=(place.path[:-1] if len(place.path) < 2 else place.path[-2:], reply.error))
        if LEAK.search(reply.raw if reply.error.startswith(("the reply starts", "the reply is not")) else body):
            self.add("leaks-code", place, f"It says {LEAK.search(reply.raw)[0]!r}." if LEAK.search(reply.raw) else "")
        if reply.error or not body:
            if not reply.error:
                self.add("broken", place, "The reply has no text.")
            return

        size = text.measure(body, self.settings.limit)
        swap = text.simplify(body)
        if size.odd:
            names = ", ".join(text.name(c) for c in size.odd[:4])
            helps = not text.measure(swap).odd
            fix = f"Write it as: {swap}" if helps else "These characters have no look-alike in the basic alphabet, so keep the screen under 80 characters or spell the words without them."
            self.add("too-long" if not size.fits else "costly-character", place, f"{size.used} characters where {size.limit} fit, because of {names}.", fix=fix)
        elif not size.fits:
            self.add("too-long", place, f"{size.used} characters where {size.limit} fit.")
        elif size.used > 160 and size.limit > 160:
            self.add("nearly-full", place, f"{size.used} characters.")

        labels = {o.label for o in screen.options}
        stand_in = next((m[0].strip() for m in PLACEHOLDER.finditer(body) if m[0] not in labels), None)
        if stand_in:
            self.add("placeholder", place, f"It says {stand_in!r}." if stand_in not in ",." else f"A word is missing before {stand_in!r}.")
        for at, kind in place.typed.items():
            if kind in ("pin", "password") and place.path[at] in body:
                self.add("shows-pin", place, f"It repeats the {'PIN' if kind == 'pin' else 'password'} typed earlier.")

        forward = [o for o in screen.options if not o.goes_back and not o.leaves]
        if reply.more and not screen.options and not screen.question:
            self.add("left-open", place, "There is no choice and no question.")
        if not reply.more and ((forward and CHOOSE.search(screen.body)) or (not screen.options and PROMPT.search(body) and screen.asks)):
            self.add("ends-early", place, "It asks for an answer that can no longer be given.")

        keys = [o.key for o in screen.options]
        for key, times in Counter(keys).items():
            if times > 1:
                self.add("same-number", place, f"{key} stands for {' and '.join(repr(o.label) for o in screen.options if o.key == key)}.")
        numbers = [int(k) for k in keys if k.isdigit() and k not in ("0", "00", "000", "98", "99")]
        gap = next(((a, b) for a, b in zip(numbers, numbers[1:]) if b > a + 1), None)
        if gap:
            self.add("skipped-number", place, f"After {gap[0]} comes {gap[1]}.")
        if reply.more and (screen.options or screen.question) and len(place.path) > 1 and not any(o.goes_back for o in screen.options) and not {"0", "00", "#", "*"} & set(keys) and screen.asks not in ("pin", "password"):
            self.add("no-way-back", place, "", key="all")
        if not reply.more:
            need = seconds(self.crawl, place)
            if need > self.settings.session:
                self.add("long-journey", place, f"About {need:.0f} seconds, where {self.settings.session:.0f} are allowed.", key="all")

        for exit in place.exits:
            option = next((o for o in screen.options if o.key == exit.answer), None)
            if option and exit.to == place.id and not (PAGING.search(option.label) and exit.reply.text != body):
                self.add("dead-choice", place, f"{exit.answer}. {exit.label} only shows the same screen again.", key=(place.signature, exit.answer))

    def languages(self):
        """The same path in two languages should not read the same."""
        by_path = {(p.root, p.path): p for p in self.crawl.places}
        for place in self.crawl.places:
            speaking = [e for e in place.exits if e.kind == "choice" and LANGUAGE.search(e.label)]
            for other in speaking[1:]:
                at = len(place.path)
                for p in self.crawl.places:
                    if p.root == place.root and p.path[:at + 1] == place.path + (speaking[0].answer,):
                        twin = by_path.get((p.root, place.path + (other.answer,) + p.path[at + 1:]))
                        if twin and not twin.reply.error and twin.screen.text == p.screen.text and len(re.findall(r"[^\W\d]{2,}", p.screen.text)) > 1:
                            self.add("untranslated", twin, f"The {other.label} screen is the same as the {speaking[0].label} one.")

    # What takes another call to find out

    def menus(self):
        """Open menus with choices, each kind once."""
        seen = set()
        for place in self.crawl.places:
            if place.reply.more and place.exits and place.screen.options and not place.screen.question and place.signature not in seen:
                seen.add(place.signature)
                yield place

    @staticmethod
    def good(place: Place, avoid: str = "") -> list[Exit]:
        """Choices that lead somewhere else, the best witnesses first."""
        leaves = {o.key for o in place.screen.options if o.leaves}
        ways = [e for e in place.exits if e.kind == "choice" and not e.reply.error and not e.back and e.to != place.id]
        return sorted(ways, key=lambda e: (e.answer == avoid, e.answer in leaves))

    def mistakes(self):
        menus = [(p, next(k for k in ("77", "66", "55") if k not in {o.key for o in p.screen.options})) for p in self.menus()]
        replies = [self.crawl.ask(place, typo) for place, typo in menus]
        usual = Counter(r.text for r in replies if r)
        for (place, typo), first in zip(menus, replies):
            for wrong in (typo, "x"):
                reply = first if wrong == typo else self.crawl.ask(place, wrong)
                if reply is None:
                    continue
                if reply.error:
                    self.add("typo-breaks", place, f"For {wrong!r} {reply.error}.")
                    break
                same = [e for e in place.exits if e.kind == "choice" and e.to != place.id and e.reply.text == reply.text]
                if same:
                    # Either the choice is not handled or the wrong number is
                    # taken for it. A reply that other menus give too, or that
                    # complains, speaks for the first.
                    if self.crawl.turned_down(reply) or usual[reply.text] > 1:
                        for e in same:
                            self.add("dead-choice", place, f"{e.answer}. {e.label} is answered like a wrong number: {quote(reply)}.", key=(place.signature, e.answer))
                    else:
                        self.add("typo-accepted", place, f"{wrong!r} was taken like {same[0].answer}. {same[0].label}.")
                        break
                if not reply.more:
                    self.add("typo-ends", place, f"{wrong!r} got {quote(reply)}.")
                    break
                self.recovers(place, wrong, reply)

    def recovers(self, place: Place, wrong: str, reply: Reply):
        shown = read(reply.text)
        if shown.options and not shown_again(place.screen, shown):
            return  # another menu took over, for instance the first one
        for way in self.good(place)[:2]:
            then = self.crawl.ask(place, wrong, way.answer)
            if then is None or read(then.text).signature != read(way.reply.text).signature:
                got = "the call had ended" if then is None else quote(then)
                self.add("typo-traps", place, f"After {wrong!r}, {way.answer}. {way.label} no longer worked: {got}.")
                return

    def after_back(self):
        """Go back, then take a choice whose outcome is known."""
        done = set()
        for place in self.crawl.places:
            for exit in place.exits:
                if not exit.back or exit.to == place.id:
                    continue
                target = self.crawl.places[exit.to]
                came = place.path[len(target.path)] if len(place.path) > len(target.path) else ""
                ways = self.good(target, came)
                if not ways or (place.signature, target.id) in done:
                    continue
                done.add((place.signature, target.id))
                then = self.crawl.ask(place, exit.answer, ways[0].answer)
                if then is None or then.error or read(then.text).signature != read(ways[0].reply.text).signature:
                    self.add("back-traps", target, f"After going back from there, {ways[0].answer}. {ways[0].label} led to {quote(then)}.", path=place.path + (exit.answer, ways[0].answer))

    def nonsense(self):
        seen = set()
        for place in self.crawl.places:
            taken = next((e for e in place.exits if e.kind == "typed" and not e.reply.error and not e.back), None)
            if not taken or place.screen.asks not in NONSENSE or place.signature in seen:
                continue
            seen.add(place.signature)
            for wrong, what in NONSENSE[place.screen.asks]:
                reply = self.crawl.ask(place, wrong)
                if reply is None:
                    continue
                if reply.error:
                    self.add("broken", place, f"For {what} ({wrong}) {reply.error}.", key=(place.signature, "nonsense"))
                elif mask(reply.text, wrong) == mask(taken.reply.text, taken.answer):
                    self.add("accepts-nonsense", place, f"It took {what} ({wrong}).")
                    break

    def repeats(self):
        """Gateways repeat a request when the first reply got lost."""
        if not self.gateway.repeats_whole_history:
            return  # an answer sent twice cannot be told from a retry
        seen = set()
        for place in self.crawl.places:
            if place.reply.error or not place.path or place.signature in seen:
                continue
            seen.add(place.signature)
            session, replies = self.crawl.call(self.crawl.roots[place.root], place.path)
            if len(replies) != len(place.path) + 1 or replies[-1].text != place.reply.text and read(replies[-1].text).signature != place.signature:
                continue
            again = self.crawl.count(session.repeat(), session)
            if read(again.text).signature != place.signature or again.more != place.reply.more:
                self.add("not-repeatable", place, f"The second time it said {quote(again)}.", key="all")
                return

    def two_calls(self):
        """Two callers at the same menu, choosing different things."""
        if self.settings.phone:
            return
        menus = [p for p in self.menus() if len(self.good(p)) + sum(e.to == p.id for e in p.exits) > 1]
        for place in menus[:3]:
            ways = [e for e in place.exits if e.kind == "choice" and not e.reply.error]
            pairs = [(a, b) for a in ways for b in ways if a is not b][:20]
            for a, b in pairs:
                for together in (False, True) if self.gateway.name != "function" else (False,):
                    if self.disturbed(place, a, b, together):
                        return
        for path, reply in self.crawl.leaks[:1]:
            self.add("mixed-calls", None, f"It showed the number of another caller: {quote(reply)}.", key="all", path=path)

    def disturbed(self, place: Place, a: Exit, b: Exit, together: bool) -> bool:
        """Whether two calls get in each other's way, taking turns or at once."""
        root = self.crawl.roots[place.root]
        sessions = [self.crawl.call(root, ())[0] for _ in range(2)]
        for answer in place.path:
            for session in sessions:
                self.crawl.step(session, answer)
        answers = [a.answer, b.answer]
        if together:
            with ThreadPoolExecutor(2) as pool:
                replies = list(pool.map(self.crawl.step, sessions, answers))
        else:
            replies = [self.crawl.step(s, x) for s, x in zip(sessions, answers)]
        for way, reply in zip((a, b), replies):
            if read(reply.text).signature == read(way.reply.text).signature and not reply.error:
                continue
            if self.crawl.ask(place, way.answer) is None:
                continue  # the service itself is unsteady
            how = "While another caller was choosing something else at the same moment" if together else "After another caller had chosen something else"
            self.add("mixed-calls", place, f"{how}, {way.answer}. {way.label} led to {quote(reply)}.", key="all")
            return True
        return False

    def hang_up(self):
        place = next((p for p in self.crawl.places if p.root == 0 and p.path and p.reply.more and p.signature != self.crawl.places[0].signature), None)
        if not place or self.settings.phone:
            return
        phone = self.crawl.caller()
        self.crawl.call(None, place.path, phone)
        _, (again,) = self.crawl.call(None, (), phone)
        if read(again.text).signature != self.crawl.places[0].signature:
            self.add("resumes", place, f"Dialling again gave {quote(again)}.")


def mask(said: str, typed: str) -> str:
    """A reply without its numbers and without what was typed."""
    said = said if re.fullmatch(r"[\d+-]*", typed) else said.replace(typed, "#")
    return re.sub(r"\s+", " ", re.sub(r"[+-]?\d[\d,.:/-]*", "#", said)).strip().lower()


def quote(reply: Reply | None) -> str:
    if reply is None:
        return "a call that had already ended"
    if reply.error:
        return "an error (" + reply.error + ")"
    line = " ".join(reply.text.split())
    return repr(line if len(line) < 60 else line[:57] + "...")


