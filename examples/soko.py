"""Soko, a small market price service in English and Swahili.

Used as the example in the README and as the test bed for Nyota. ``good`` is
the service as it should be. ``bad`` has a handful of the mistakes real
services make. ``build("typo-traps")`` plants one mistake by name.

    nyota examples.soko:good
    nyota examples.soko:bad
"""
from __future__ import annotations

import threading

PRICES = {"1": ("Maize", "Mahindi", 3400), "2": ("Beans", "Maharagwe", 9800), "3": ("Potatoes", "Viazi", 2900)}
TOWNS = {"1": "Nairobi", "2": "Kisumu"}

EN = {
    "home": "Soko market prices\n1. Prices\n2. Sell produce\n3. My account\n0. Exit",
    "crop": "Choose a crop\n{crops}\n0. Back", "town": "Which market?\n{towns}\n0. Back",
    "price": "{crop} in {town}: KES {price} a bag.", "bags": "How many bags of {crop}?\n0. Back",
    "ask": "Lowest price per bag in KES, 100 or more\n0. Back",
    "sure": "Sell {bags} bags of {crop} at KES {ask}?\n1. Yes\n2. No\n0. Back",
    "sold": "Your {crop} is listed. Buyers will call you.", "unsold": "Nothing was listed.",
    "pin": "Enter your 4 digit PIN", "account": "You have {n} listings.\n1. Remove them\n0. Back", "removed": "Your listings are gone.",
    "bye": "Thank you for using Soko.", "typo": "Not a choice here.\n", "number": "Please use numbers only.\n", "badpin": "A PIN has 4 digits.\n",
}
SW = {
    "home": "Soko: bei za mazao\n1. Bei\n2. Uza mazao\n3. Akaunti yangu\n0. Toka",
    "crop": "Chagua zao\n{crops}\n0. Rudi", "town": "Soko gani?\n{towns}\n0. Rudi",
    "price": "{crop}, soko la {town}: KES {price} kwa gunia.", "bags": "Magunia mangapi ya {crop}? Weka idadi\n0. Rudi",
    "ask": "Weka bei ya chini kwa gunia, KES 100 au zaidi\n0. Rudi",
    "sure": "Uza magunia {bags} ya {crop} kwa KES {ask}?\n1. Ndiyo\n2. Hapana\n0. Rudi",
    "sold": "{crop} yako imewekwa. Wanunuzi watakupigia.", "unsold": "Hakuna kilichowekwa.",
    "pin": "Weka PIN yako ya tarakimu 4", "account": "Una matangazo {n}.\n1. Yaondoe\n0. Rudi", "removed": "Matangazo yako yameondolewa.",
    "bye": "Asante kwa kutumia Soko.", "typo": "Hakuna chaguo hilo.\n", "number": "Tafadhali tumia nambari tu.\n", "badpin": "PIN ina tarakimu 4.\n",
}


def build(*bugs: str):
    """The service, with mistakes planted by name."""
    bug = set(bugs).__contains__
    memory: dict = {}
    lock = threading.Lock()

    def after(state: list, key: str, words: dict) -> tuple[list, str, bool]:
        """(next state, refusal to show, call goes on)

        The state is the list of screens passed, each with what was chosen."""
        name = state[-1][0]
        back = state[:-1]
        listed = {"home": "123", "crop": "".join(PRICES), "town": "".join(TOWNS), "sure": "13" if bug("skipped-number") else "12", "account": "1"}
        go = lambda screen, **got: (state + [(screen, {**state[-1][1], **got})], "", True)
        end = lambda screen, **got: (state + [(screen, {**state[-1][1], **got})], "", False)
        if key == "0" and name == "home":
            return end("bye")
        if key == "0" and name != "pin":
            return back, "", True
        if name in listed and key not in listed[name]:
            if bug("typo-breaks"):
                raise KeyError(key)
            if bug("typo-ends"):
                return state + [("typo", {})], "", False
            if bug("typo-accepted") and key.isdigit():
                return after(state, "1", words)
            return state, words["typo"], True
        if name == "home":
            return go({"1": "crop", "2": "crop", "3": "pin"}[key], sell=key == "2")
        if name == "crop":
            return go("bags" if state[-1][1]["sell"] else "town", crop=key)
        if name == "town":
            return end("price", town=TOWNS[key])
        if name == "bags":
            if not (key.isdigit() and int(key)) and not bug("accepts-nonsense"):
                return state, words["number"], True
            return go("ask", bags=key)
        if name == "ask":
            return go("sure", ask=key) if key.isdigit() and int(key) >= 100 else (state, words["number"], True)
        if name == "sure":
            if key != "1" and bug("broken"):
                raise RuntimeError("no such table: listings")
            return end("sold" if key == "1" else "unsold")
        if name == "pin":
            return go("account", pin=key) if key.isdigit() and len(key) == 4 else (state, words["badpin"], True)
        return end("removed")

    def service(session: str, phone: str, text: str) -> str:
        given = text.split("*") if text else []
        if bug("mixed-calls"):
            # The classic: one shared variable for all callers.
            with lock:
                if not given:
                    memory["given"] = []
                elif given:
                    memory["given"].append(given[-1])
                given = list(memory["given"])
        if bug("not-repeatable") and given:
            seen = memory.setdefault(session, [])
            seen.append(given[-1])
            given = seen
        if bug("resumes"):
            old = memory.get(phone, [])
            given = memory[phone] = old + given[len(memory.get(session, [])):] if session not in memory else old + given[-1:]
            memory[session] = given
        if not given:
            return "CON Karibu Soko. Welcome.\n1. English\n2. Kiswahili"
        while given[0] not in ("1", "2"):
            given = given[1:]
            if not given:
                return "CON Choose 1 or 2.\n1. English\n2. Kiswahili"
        words = dict(EN if given[0] == "1" else SW)
        if given[0] == "2" and bug("untranslated"):
            words["unsold"] = EN["unsold"]
        if bug("dead-choice"):
            words["home"] = words["home"].replace("\n0.", "\n4. Weather\n0.")
        if bug("too-long"):
            words["sold"] += " " + "Our buyers are checked by Soko staff before they may call. " * 3
        if bug("nearly-full"):
            words["sold"] += " " + "Our buyers are checked by Soko staff before they may call you. " * 2
        if bug("skipped-number"):
            words["sure"] = words["sure"].replace("2. ", "3. ")
        if bug("costly-character"):
            words["sold"] = words["sold"].replace("Buyers will", "We’ll ask buyers to")
        if bug("placeholder"):
            words["account"] = words["account"].replace("{n}", "undefined")
        if bug("shows-pin"):
            words["account"] = "PIN {pin} accepted.\n" + words["account"]
        if bug("same-number"):
            words["home"] = words["home"].replace("3. ", "2. ")
        if bug("leaks-code"):
            words["price"] += "<br>"

        state, note, going = [("home", {})], "", True
        for at, key in enumerate(given[1:]):
            if not going:
                return "END " + words["bye"]
            if bug("typo-traps") and note:
                return "END Unknown request."
            if bug("back-traps") and at and given[at] == "0":
                note = words["typo"]  # matched "1*0*2" as a whole and did not find it
                continue
            state, note, going = after(state, key, words)
        name, got = state[-1]
        if name == "typo":
            return "END " + words["typo"]
        which = 0 if given[0] == "1" else 1
        crop = PRICES.get(got.get("crop"), ("", "", 0))
        shown = words[name].format(
            crops="\n".join(f"{k}. {v[which]}" for k, v in PRICES.items()), towns="\n".join(f"{k}. {v}" for k, v in TOWNS.items()),
            crop=crop[which], price=crop[2] + (200 if got.get("town") == "Nairobi" else 0), town=got.get("town"), bags=got.get("bags"),
            ask=got.get("ask"), n=2, pin=got.get("pin"))
        if name == "sold" and bug("left-open"):
            going = True
        if name == "sure" and bug("ends-early"):
            going = False
            shown = "Select an answer. " + shown
        return ("CON " if going else "END ") + note + shown

    return service


good = build()
bad = build("typo-traps", "back-traps", "dead-choice", "costly-character", "broken", "placeholder", "accepts-nonsense")
