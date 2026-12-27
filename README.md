# Nyota

Nyota tests USSD services, the `*384#` kind. It dials the service, tries every choice on every menu, and reports what is wrong: choices that do nothing, menus that stop working after a typo, screens that are too long, callers who get each other's replies.

*Nyota* is Swahili for star.

```sh
pip install git+https://github.com/DrOgeed/nyota
nyota http://localhost:5000/ussd
```

It needs Python 3.9 or newer and nothing else. The service can be written in any language, because Nyota talks to it over HTTP as a gateway would. No phone, no airtime and no test script are needed.

![The report: a phone to click through, next to the list of problems](docs/report.png)

## An example

[examples/soko.py](examples/soko.py) is a small market price service in English and Swahili, once as it should be and once with common mistakes. This is part of what Nyota says about the second one:

```
$ nyota examples.soko:bad
examples.soko:bad: 23 errors of 5 kinds, 9 warnings of 2 kinds. 48 different screens in 1618 requests.

Error: A listed choice does nothing, or is treated like a mistyped number. [dead-choice,
2 places]
    1: 4. Weather only shows the same screen again.
    2: 4. Weather only shows the same screen again.
    Fix: Handle the choice or take it off the screen.

Error: After a mistyped choice the right one no longer works. This happens when the code
matches the whole history of answers, which now holds the mistake. [typo-traps, 14
places]
    1: After '77', 1. Prices no longer worked: 'Unknown request.'.
    2: After '77', 1. Bei no longer worked: 'Unknown request.'.
    1*1: After '77', 1. Maize no longer worked: 'Unknown request.'.
    and 11 more like these
    Fix: Drop refused answers from the history before matching it.

Warning: One unusual character cuts the room on the screen from 182 characters to 80.
[costly-character, 3 places]
    1*2*1*3*150*1: 51 characters where 80 fit, because of ’ (right single quotation
      mark).
    Fix: Write it as: Your Maize is listed. We'll ask buyers to call you.
```

`1*2*1*3*150*1` is the list of answers that leads to the screen, in the form gateways send it.

## What it looks for

| Rule | Level | Meaning |
|---|---|---|
| `broken` | Error | An answer the screen asks for gets no usable reply: a server error, silence, or a reply the gateway cannot read. |
| `too-long` | Error | The screen does not fit in one USSD message, so callers may not see all of it. |
| `dead-choice` | Error | A listed choice does nothing, or is treated like a mistyped number. |
| `typo-breaks` | Error | A mistyped choice crashes the service. |
| `typo-traps` | Error | After a mistyped choice the right one no longer works. This happens when the code matches the whole history of answers, which now holds the mistake. |
| `back-traps` | Error | After going back, the choices on that screen no longer work. |
| `left-open` | Error | The screen asks for nothing, yet the call stays open and waits. |
| `ends-early` | Error | The screen asks for an answer, but the call has already ended. |
| `placeholder` | Error | A value is missing and the caller sees the code's stand-in for it. |
| `leaks-code` | Error | The caller sees an error trace or markup meant for developers. |
| `shows-pin` | Error | A PIN or password the caller typed is shown on a later screen. |
| `mixed-calls` | Error | Two calls at the same time disturb each other. |
| `same-number` | Error | Two choices on one screen share a number. |
| `accepts-nonsense` | Warning | Something that cannot be right is accepted like a good answer. |
| `typo-accepted` | Warning | A number that is not on the menu leads somewhere anyway. |
| `typo-ends` | Warning | A mistyped choice ends the call, and the caller has to dial again. |
| `not-repeatable` | Warning | When the gateway sends the same request twice, the second reply is different. A retry could then skip a step or act twice. |
| `resumes` | Warning | Someone who hangs up halfway and dials again lands in the middle of the old call. |
| `unsteady` | Warning | The same answers lead to different screens on different calls. |
| `nearly-full` | Warning | The screen is longer than 160 characters. The standard allows 182, but some gateways stop at 160. |
| `costly-character` | Warning | One unusual character cuts the room on the screen from 182 characters to 80. |
| `slow` | Warning | A reply takes long. Waiting counts towards the time limit of the call. |
| `skipped-number` | Warning | The numbering of the choices has a gap. |
| `untranslated` | Warning | A screen in one language branch is word for word the same as in the other. |
| `long-journey` | Note | Getting to the end may take longer than the call is allowed to last. The time is an estimate. |
| `no-way-back` | Note | The screen offers no way back, so a wrong turn means dialling again. |
| `not-explored` | Note | Nyota could not get past this screen. |

`nyota rules` prints the same list with a fix for each. Leave one out with `--ignore no-way-back`.

Nyota ends with exit code 0 when there are no errors, 1 when there are, and 2 when it could not run. With `--strict`, warnings count as errors.

## Point it at a test copy

Nyota sends thousands of requests and chooses everything, including "Send money" and "Confirm". Run it against a copy on your own computer, with sandbox keys for payments and messages.

- Addresses on the internet are refused unless you add `--remote`. Use that only for a service you run or may test.
- With `--remote`, choices that look like paying, sending, confirming or deleting are left alone, unless you also add `--everything`.
- Every call comes from a new number that starts with +2540. No such Kenyan mobile numbers exist. If your service only answers known callers, give it one with `--phone`.
- When asked for a phone number, Nyota types 0700000000. Change that with `--answer "phone=..."`.

## Answers

Nyota types something believable when a screen asks for an amount, a PIN, a phone number, a date, an age, an ID, a number of things or a name. It recognises these in English and Swahili, and the most common ones in French and Portuguese. When a service wants something it cannot guess, the report says so and you can tell it:

```sh
nyota http://localhost:5000/ussd --answer "meter number=01234567" --answer "pin=1234"
```

The part before `=` is some words from the screen, or one of the kinds `pin`, `password`, `amount`, `phone`, `date`, `age`, `identity`, `count`, `name`.

Settings can also live in a file called `nyota.json`:

```json
{
  "style": "arkesel",
  "answers": {"meter number": "01234567", "pin": "1234"},
  "limit": 160,
  "ignore": ["no-way-back"]
}
```

It takes `style`, `code`, `phone`, `timeout`, `headers`, `answers`, `limit`, `session`, `slow`, `variants`, `max_requests` and `ignore`. `nyota --help` explains them.

## Gateways

| `--style` | What Nyota sends | What it expects |
|---|---|---|
| `africastalking` (default) | Form fields `sessionId`, `serviceCode`, `phoneNumber`, `networkCode` and `text`, with all answers so far in `text` | Text that starts with `CON` or `END` |
| `arkesel` | JSON with `sessionID`, `userID`, `newSession`, `msisdn`, `userData`, `network` | JSON with `sessionID`, `userID`, `msisdn`, `message`, `continueSession` |
| `hubtel` | JSON with `Type`, `Message`, `ServiceCode`, `Operator`, `ClientState`, `Mobile`, `SessionId`, `Sequence`, `Platform` | JSON with `Type`, `Message` and, if you use it, `ClientState` |

These follow what the companies and their communities have published. Nyota has not been compared with live traffic from any of them. If yours sends something else, please open an issue with an example.

## Reports

```sh
nyota http://localhost:5000/ussd --html report.html
```

The page lists the problems and has a phone you can click through, so someone who does not write code can read every screen. It is one file and works offline. There are also `--json`, `--markdown` for a pull request, and `--mermaid` for a flow chart that GitHub shows.

To check a single text:

```
$ nyota text "Karibu! Tumepokea ombi lako – tutakupigia."
42 of 80 characters (UCS-2). It fits.
These characters cut the room to 80: – (en dash).
With look-alikes it uses 42 of 182:

Karibu! Tumepokea ombi lako - tutakupigia.
```

## In tests and in CI

In Python the service can be a function, and no server is needed:

```python
from nyota import check
from myapp import handle  # handle(session_id, phone, text) -> "CON ..." or "END ..."

def test_ussd():
    result = check(handle)
    assert not result.errors, result
```

On GitHub:

```yaml
- run: pip install git+https://github.com/DrOgeed/nyota
- run: |
    npm start &
    sleep 3
    nyota http://localhost:5000/ussd --markdown "$GITHUB_STEP_SUMMARY"
```

## How it works

1. Nyota dials, reads the choices on the screen, and dials again for each one. Every path is walked in a new call, so nothing depends on what an earlier call left behind.
2. A screen seen before on the way counts as going back, and is not explored again. Screens that differ only in their numbers count as the same kind, and each kind is explored up to four times (`--variants`).
3. It then calls again to do what callers do: mistype, go back and choose something else, type letters where a number belongs, hang up and redial, and call at the same moment as somebody else.
4. Most rules compare behaviour and not wording. A choice is dead when it gets the same reply as a number that is not on the menu, in whatever language.
5. Callers who complete something, such as signing up, are dialled for again. If they are greeted differently, that part is explored as well.

The report says so when something was left out.

## How it was tested

- 22 of the 27 rules have their mistake planted in the example service, one at a time, and the test checks that this rule speaks up and no other. Two of the mistakes also make repeated requests go wrong, and there the rule for that is expected too. The other five have small services of their own.
- [tests/test_random.py](tests/test_random.py) makes up services with random menus, questions, languages and ways of refusing. On 3,000 without mistakes Nyota reported nothing. In 3,000 others one mistake of six kinds was planted at a random screen, and Nyota found each one. The first round had found between 74% and 93% of them, depending on the kind, which showed what to repair.
- The documented example of a widely used Node library for USSD menus was run as a real service. Nyota found that when two callers choose at the same moment, one of them often gets no reply, because all callers share one object. A separate script confirmed it.

These services were made for testing. Real ones will have habits nobody thought of, so expect some false alarms and some misses, and please report them.

## Limits

- It sees what a gateway sees. It does not know whether a balance is right.
- Wrong grammar and unclear wording are for people to judge. The page made by `--html` helps with that.
- It makes one call after another. A service that takes half a second per reply will take many minutes to explore. Lower `--variants`, or test with a faster database.
- The time a journey takes is an estimate: 14 characters read per second, a second and a half per key, three seconds per round trip.
- A USSD message holds 182 characters of the basic alphabet, or 80 with any other character in it ([3GPP TS 23.038](https://www.etsi.org/deliver/etsi_ts/123000_123099/123038/)). Some gateways allow less. Set yours with `--limit`.

## Contributing

```sh
git clone https://github.com/DrOgeed/nyota && cd nyota
pip install -e ".[test]"
pytest
```

A new rule needs an entry in `RULES` in [checks.py](src/nyota/checks.py) and a planted mistake in [test_rules.py](tests/test_rules.py). A test fails until it has both.

## Licence

Free for personal, research, educational and other noncommercial use under the [PolyForm Noncommercial License](LICENSE.md). To use it in or for a business, open an issue to ask for a commercial licence.
