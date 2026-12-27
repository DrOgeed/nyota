"""The nyota command."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import CannotReach, Settings, __version__, check, report
from .checks import RULES
from .gateway import STYLES, is_local, load

EPILOG = """\
examples:
  nyota http://localhost:5000/ussd
  nyota myapp.ussd:handle --html report.html
  nyota http://localhost:5000/ussd --answer "meter number=01234567"
  nyota text "Karibu! Chagua huduma"
  nyota rules
"""


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser("nyota", description="Dial a USSD service, try every choice, and report what is wrong.", epilog=EPILOG,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("target", help="web address of the service, or module:function")
    p.add_argument("--version", action="version", version=f"nyota {__version__}")
    how = p.add_argument_group("how to call it")
    how.add_argument("--style", choices=sorted(STYLES), help="the gateway to imitate (default: africastalking)")
    how.add_argument("--code", help="the service code to send (default: *384#)")
    how.add_argument("--phone", help="always call from this number instead of a new one each time")
    how.add_argument("--header", action="append", default=[], metavar="NAME:VALUE", help="extra HTTP header")
    how.add_argument("--timeout", type=float, help="seconds to wait for a reply (default: 15)")
    how.add_argument("--answer", action="append", default=[], metavar="WORDS=VALUE", help="what to type on screens that contain these words")
    how.add_argument("--remote", action="store_true", help="allow an address on the internet; only for a service you run or may test")
    how.add_argument("--everything", action="store_true", help="with --remote: also try choices such as Pay, Send and Confirm")
    what = p.add_argument_group("what to look for")
    what.add_argument("--limit", type=int, help="most characters your gateway accepts (default: 182)")
    what.add_argument("--session", type=float, help="seconds a call may last (default: 180)")
    what.add_argument("--slow", type=float, help="seconds after which a reply counts as slow (default: 3)")
    what.add_argument("--ignore", action="append", default=[], metavar="RULE", help="leave out a rule, see 'nyota rules'")
    what.add_argument("--variants", type=int, help="how often to explore screens that look the same (default: 4)")
    what.add_argument("--max-requests", type=int, help="stop after this many (default: 5000)")
    out = p.add_argument_group("what to write")
    out.add_argument("--html", metavar="FILE", help="a page with the problems and a phone to click through")
    out.add_argument("--json", metavar="FILE", help="everything, for other programs")
    out.add_argument("--mermaid", metavar="FILE", help="a flow chart that GitHub can show")
    out.add_argument("--markdown", metavar="FILE", help="a table for a pull request")
    out.add_argument("--all", action="store_true", help="list every place, not the first three of each kind")
    out.add_argument("--strict", action="store_true", help="fail on warnings too")
    p.add_argument("--config", metavar="FILE", help="settings as JSON (default: nyota.json, if there is one)")
    return p


def configured(args) -> dict:
    """The settings from the file, with the command line on top."""
    path = Path(args.config or "nyota.json")
    settings = json.loads(path.read_text(encoding="utf-8")) if args.config or path.exists() else {}
    allowed = {"style", "code", "phone", "timeout", "limit", "session", "slow", "variants", "max_requests", "answers", "ignore", "headers"}
    if not isinstance(settings, dict) or set(settings) - allowed:
        raise ValueError(f"{path}: expected an object with some of {', '.join(sorted(allowed))}")
    for name in allowed - {"answers", "ignore", "headers"}:
        if getattr(args, name) is not None:
            settings[name] = getattr(args, name)
    answers = dict(settings.get("answers", {}))
    for pair in args.answer:
        words, eq, value = pair.rpartition("=")
        if not eq:
            raise ValueError(f"--answer {pair!r} should look like WORDS=VALUE")
        answers[words] = value
    headers = dict(settings.get("headers", {}))
    for pair in args.header:
        name, colon, value = pair.partition(":")
        if not colon:
            raise ValueError(f"--header {pair!r} should look like NAME:VALUE")
        headers[name.strip()] = value.strip()
    ignore = tuple(settings.get("ignore", ())) + tuple(args.ignore)
    if set(ignore) - set(RULES):
        raise ValueError(f"unknown rule {', '.join(sorted(set(ignore) - set(RULES)))}, see 'nyota rules'")
    return {**settings, "answers": answers, "ignore": ignore, "headers": headers}


def run(args) -> int:
    settings = configured(args)
    style, code, timeout, headers = settings.pop("style", "africastalking"), settings.pop("code", "*384#"), settings.pop("timeout", 15), settings.pop("headers")
    web = args.target.startswith(("http://", "https://"))
    if web and not is_local(args.target):
        if not args.remote:
            print("nyota: this address is on the internet. Nyota sends thousands of requests and tries every choice, payments included, "
                  "so point it at a copy on your own computer with test keys.\nIf you run this service or may test it, add --remote.", file=sys.stderr)
            return 2
        settings["skip_risky"] = not args.everything
    gateway = load(args.target, style, code=code, timeout=timeout, headers=headers) if web else load(args.target)
    result = check(gateway, **vars(Settings(**settings)))
    result.target = args.target
    for name, make in (("html", report.page), ("mermaid", report.mermaid), ("markdown", report.markdown), ("json", lambda r: json.dumps(report.data(r), ensure_ascii=False, indent=1))):
        if getattr(args, name):
            Path(getattr(args, name)).write_text(make(result), encoding="utf-8")
    print(report.plain(result, args.all))
    return 1 if result.errors or (args.strict and result.warnings) else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["rules"]:
        for code, (level, meaning, fix) in RULES.items():
            print(f"{code} ({level})\n    {meaning}\n    {fix}")
        return 0
    if argv[:1] == ["text"] and len(argv) == 2:
        words = sys.stdin.read().rstrip("\n") if argv[1] == "-" else argv[1].replace("\\n", "\n")
        print(report.one_screen(words))
        return 0
    args = parser().parse_args(argv)
    try:
        return run(args)
    except (CannotReach, ValueError, OSError) as e:
        print(f"nyota: {e}", file=sys.stderr)
    except (ImportError, AttributeError) as e:
        print(f"nyota: cannot load {args.target} from {os.getcwd()}: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
