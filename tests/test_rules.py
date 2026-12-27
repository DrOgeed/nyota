"""Plants every mistake Nyota knows and checks that it is found."""
import itertools
import time

import pytest

from conftest import africastalking
from examples import soko
from nyota import RULES, check


def codes(result):
    return {f.code for f in result.findings}


def menu(first="Home\n1. News\n2. Help", **screens):
    """A tiny service: answers so far -> reply. Drops answers it refused."""
    def service(session, phone, text):
        at, shown, refused = "", "CON " + first, ""
        for answer in text.split("*") if text else []:
            refused = "" if at + "_" + answer in screens else "CON Not a choice.\n"
            if not refused:
                at += "_" + answer
                shown = screens[at]
        return refused + shown[4:] if refused else shown
    return service


# Each of these is planted in the example service, which is clean without it.
PLANTED = ["broken", "too-long", "dead-choice", "typo-breaks", "typo-traps", "back-traps", "left-open", "ends-early", "placeholder", "leaks-code", "shows-pin",
           "mixed-calls", "same-number", "accepts-nonsense", "typo-accepted", "typo-ends", "not-repeatable", "resumes", "nearly-full", "costly-character",
           "skipped-number", "untranslated"]
# A shared history also makes a repeated request count twice.
COMPANIONS = {"mixed-calls": {"not-repeatable"}, "resumes": {"not-repeatable"}}


def test_the_clean_service_is_clean():
    result = check(soko.good)
    assert result.findings == [] and not result.crawl.stopped and not any(p.skipped for p in result.places)


@pytest.mark.parametrize("bug", PLANTED)
def test_planted(bug):
    assert codes(check(soko.build(bug))) == {bug} | COMPANIONS.get(bug, set())


def test_unsteady():
    turn = itertools.count()
    result = check(lambda session, phone, text: f"CON Tip {'abcdefgh'[next(turn) % 8]}\n1. News\n2. Help" if not text else "END News")
    assert "unsteady" in codes(result)


def test_slow():
    def service(session, phone, text):
        time.sleep(0.02 if text == "1" else 0)
        return menu(_1="END News", _2="END Help")(session, phone, text)
    assert codes(check(service, slow=0.01)) == {"slow"}


def test_long_journey():
    assert codes(check(soko.good, session=20)) == {"long-journey"}


def test_no_way_back():
    assert codes(check(menu(_1="CON News\n1. Sport\n2. Farming", _1_1="CON Sport\n1. Today\n2. Tomorrow", _1_1_1="END a", _1_1_2="END b", _1_2="END c", _2="END d"))) >= {"no-way-back"}


def test_not_explored():
    strict = menu(_1="CON Enter voucher number:", _1_ZX81="END Thanks", _2="END Help")
    assert codes(check(strict)) == {"not-explored"}
    assert check(strict, answers={"voucher": "ZX81"}).findings == []


def test_every_rule_has_a_test():
    tested = set(PLANTED) | {"unsteady", "slow", "long-journey", "no-way-back", "not-explored"}
    assert tested == set(RULES)


def test_a_choice_that_was_forgotten():
    """The tutorial pattern: the last branch answers what nobody handled."""
    def service(session, phone, text):
        if text == "":
            return "CON What would you like to check?\n1. My account\n2. My phone number"
        if text == "1":
            return "CON Choose\n1. Account number\n2. Balance"
        return "END Invalid choice"
    found = [(f.path, f.detail[:12]) for f in check(service).findings if f.code == "dead-choice"]
    assert ((), "2. My phone ") in found and (("1",), "1. Account n") in found and (("1",), "2. Balance i") in found


def test_someone_elses_number():
    """A reply kept in a shared variable reaches the next caller."""
    kept = {}

    def service(session, phone, text):
        if text == "":
            return "CON Home\n1. My number\n2. Send me a message"
        if text == "1":
            kept["reply"] = "END Your number is " + phone
        return kept.get("reply", "END Sent")
    assert "mixed-calls" in codes(check(service))


def test_two_callers_at_the_same_moment(serve):
    """Taking turns works here, and only two requests at once collide."""
    shared = {}

    def service(session, phone, text):
        shared["text"] = text
        time.sleep(0.01)
        return menu(_1="END News", _2="END Help")(session, phone, shared["text"])
    assert codes(check(serve(africastalking(service)))) == {"mixed-calls"}


def test_look_alikes_are_suggested():
    fix = check(soko.build("costly-character")).findings[0].fix
    assert "We'll" in fix


def test_rules_can_be_ignored():
    assert check(soko.build("too-long"), ignore=("too-long",)).findings == []


def test_smaller_limit():
    assert "too-long" in codes(check(soko.good, limit=40))
