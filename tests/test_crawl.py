import pytest

from conftest import africastalking, arkesel, hubtel
from examples import soko
from nyota import CannotReach, check


@pytest.mark.parametrize("style, adapter", [("africastalking", africastalking), ("arkesel", arkesel), ("hubtel", hubtel)])
def test_all_gateways_see_the_same_service(serve, style, adapter):
    here, there = check(soko.good), check(serve(adapter(soko.good)), style)
    assert there.findings == []
    assert [(p.path, p.reply.text) for p in there.places] == [(p.path, p.reply.text) for p in here.places]


@pytest.mark.parametrize("style, reply, words", [
    ("africastalking", ("", 200), "The reply is empty"), ("africastalking", ("Hello", 200), "neither CON nor END"), ("africastalking", ("CON Hi", 500), "HTTP 500"),
    ("africastalking", ("CONTINUE?", 200), "neither CON nor END"), ("arkesel", ("CON Hi", 200), "not a JSON object"),
    ("arkesel", ('{"message": "Hi", "continueSession": true}', 200), "lacks sessionID, userID, msisdn"),
    ("arkesel", ('{"message": "Hi", "continueSession": "true", "sessionID": "", "userID": "", "msisdn": ""}', 200), "not true or false"),
    ("hubtel", ('{"Message": "Hi"}', 200), "neither response nor release"),
])
def test_replies_a_gateway_cannot_read(serve, style, reply, words):
    first = check(serve(lambda body, headers: reply), style).findings[0]
    assert first.code == "broken" and words in first.detail


def test_silence(serve):
    import time

    from nyota.gateway import load
    gateway = load(serve(lambda body, headers: time.sleep(0.3) or "CON Hi"), timeout=0.05)
    assert "No answer within 0.05 seconds" in check(gateway).findings[0].detail


def test_nobody_there():
    with pytest.raises(CannotReach):
        check("http://127.0.0.1:9/ussd")


def registration():
    members = {}

    def service(session, phone, text):
        given = text.split("*") if text else []
        if phone in members and session != members[phone]:
            if not given:
                return "CON Welcome back\n1. Balance\n2. Loans"
            return {"1": "END Your balance is KES 20", "2": "END None of your loans are due undefined"}.get(given[-1], "CON Try again\n1. Balance\n2. Loans")
        if not given:
            return "CON Join us. Enter your name"
        if len(given) == 1:
            return "CON Set a 4 digit PIN"
        if not (given[-1].isdigit() and len(given[-1]) == 4):
            return "CON Numbers only. Set a 4 digit PIN"
        members[phone] = session
        return f"END Thank you {given[0]}, you are a member."
    return service


def test_returning_callers_get_explored():
    result = check(registration())
    assert len(result.crawl.roots) == 2
    assert ("Your balance is KES 20" in [p.screen.text for p in result.places])
    assert [f.code for f in result.errors] == ["placeholder"]


def test_similar_screens_are_not_opened_forever():
    def service(session, phone, text):
        depth = len(text.split("*")) if text else 0
        return f"CON Level {'abcdefghijklmnopqrst'[depth]}\n" + "\n".join(f"{i}. Item" for i in range(1, 9)) if depth < 6 else "END Done"
    result = check(service, variants=2)
    assert not result.crawl.stopped and any(p.skipped for p in result.places)
    assert "--variants" in str(result)


def test_budget():
    result = check(soko.good, max_requests=50)
    assert result.crawl.requests == 50 and "stopped after 50 requests" in str(result)


def test_loops_end():
    result = check(lambda session, phone, text: "CON Home\n1. Home again\n2. Shop" if text.split("*")[-1] != "2" else "CON Shop\n1. Buy\n0. Back")
    assert len(result.places) < 10


def test_risky_choices_are_left_alone():
    touched = []

    def service(session, phone, text):
        touched.append(text)
        return "CON Home\n1. Balance\n2. Send money\n3. Lipa bili" if not text else "END Done"
    check(service, skip_risky=True)
    assert "1" in touched and "2" not in touched and "3" not in touched


def test_callers_do_not_exist():
    """Kenyan numbers never start with a zero after 254."""
    phones = set()
    check(lambda session, phone, text: phones.add(phone) or "END Hi")
    assert phones and all(p.startswith("+2540") and len(p) == 13 for p in phones)


def test_fixed_caller():
    phones = set()
    check(lambda session, phone, text: phones.add(phone) or "END Hi", phone="+254711000000")
    assert phones == {"+254711000000"}
