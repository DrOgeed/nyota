"""Shows what was found: for the terminal, for GitHub, for a browser."""
from __future__ import annotations

import html
import json
import textwrap
from collections import Counter
from pathlib import Path

from .checks import LEVELS, RULES
from .screen import read
from .text import measure

NAMES = {"error": "Error", "warning": "Warning", "note": "Note"}


def dial(path) -> str:
    """A path as a gateway writes it, or in words for the first screen."""
    return "*".join(path) or "(first screen)"


def count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def tally(result) -> str:
    counts = []
    for level in LEVELS:
        kinds = len({f.code for f in result.of(level)})
        if kinds:
            counts.append(count(len(result.of(level)), level) + (f" of {kinds} kinds" if kinds > 1 else ""))
    screens = len({p.signature for p in result.places})
    return f"{', '.join(counts) or 'Nothing wrong found'}. {count(screens, 'different screen')} in {count(result.crawl.requests, 'request')}."


def cautions(result) -> list[str]:
    """What the crawl left out, so that silence is not taken for proof."""
    out, skipped = [], Counter(p.skipped for p in result.places if p.skipped)
    if result.crawl.stopped:
        out.append(f"Nyota {result.crawl.stopped}, so parts of the service were not seen. Raise --max-requests to go on.")
    for why, n in skipped.items():
        out.append({"looks like screens already explored": f"{count(n, 'screen')} looked like others already explored {result.crawl.settings.variants} times and were not opened. Raise --variants to open them.",
                    "too deep": f"{count(n, 'screen')} lay deeper than {result.crawl.settings.max_depth} answers and were not opened.",
                    "some choices could move money or change data": f"On {count(n, 'screen')} choices that could move money or change data were not tried. Use --everything on a test system."}[why])
    if len(result.crawl.roots) > 1:
        out.append("Returning callers see a different first screen. Nyota explored that one too.")
    return out


def grouped(result):
    """[(code, findings)] in order of importance"""
    codes: dict = {}
    for f in result.findings:
        codes.setdefault(f.code, []).append(f)
    return codes.items()


def plain(result, all_places: bool = False) -> str:
    lines = [f"{result.target}: {tally(result)}", ""]
    for code, found in grouped(result):
        level, meaning, _ = RULES[code]
        places = sum(1 + len(f.more) for f in found)
        lines += textwrap.wrap(f"{NAMES[level]}: {meaning} [{code}{f', {places} places' if places > 1 else ''}]", 88)
        shown = found if all_places else found[:3]
        for f in shown:
            lines += textwrap.wrap(f"{dial(f.path)}: {f.detail}" if f.detail else dial(f.path), 84, initial_indent="    ", subsequent_indent="      ", break_on_hyphens=False)
        if len(found) > len(shown):
            lines.append(f"    and {len(found) - len(shown)} more like these")
        fixes = list(dict.fromkeys(f.fix for f in found))
        lines += textwrap.wrap("Fix: " + fixes[0], 84, initial_indent="    ", subsequent_indent="      ", break_on_hyphens=False) + [""]
    for line in cautions(result):
        lines += textwrap.wrap(line, 88)
    return "\n".join(lines).rstrip()


def markdown(result) -> str:
    """For a pull request or a job summary."""
    cell = lambda s: html.escape(" ".join(str(s).split()), quote=False).replace("|", "\\|")
    lines = [f"### Nyota: {cell(result.target)}", "", tally(result), ""]
    if result.findings:
        lines += ["| | Where | What happened | What to do |", "|---|---|---|---|"]
        for code, found in grouped(result):
            for f in found[:5]:
                lines.append(f"| {NAMES[f.level]}: {code} | `{dial(f.path)}` | {cell(f.detail or RULES[code][1])} | {cell(f.fix)} |")
            if len(found) > 5:
                lines.append(f"| {code} | | and {len(found) - 5} more | |")
    return "\n".join(lines + [""] + cautions(result)).rstrip() + "\n"


def mermaid(result) -> str:
    """A flow chart with every different screen once."""
    ids: dict = {}
    clean = lambda s: html.escape(" ".join(s.split()), quote=True).replace("&", "#").replace("|", "#124;")
    lines, arrows = ["flowchart TD"], {}
    bad = {f.place for f in result.errors}
    for p in result.places:
        if p.signature not in ids:
            ids[p.signature] = f"s{len(ids)}"
            words = clean(textwrap.shorten(p.screen.body or p.reply.error or p.screen.text, 50, placeholder="..."))
            lines.append(f'    {ids[p.signature]}' + (f'(["{words}"])' if p.reply.more else f'["{words}"]'))
    for p in result.places:
        for e in p.exits:
            if e.to is not None:
                arrows.setdefault((ids[p.signature], ids[result.places[e.to].signature]), []).append(textwrap.shorten(e.label, 24, placeholder="..."))
    for (a, b), labels in arrows.items():
        labels = list(dict.fromkeys(labels))
        lines.append(f'    {a} -->|"{clean(", ".join(labels[:3]) + (" ..." if len(labels) > 3 else ""))}"| {b}')
    wrong = sorted({ids[p.signature] for p in result.places if p.id in bad}, key=lambda s: int(s[1:]))
    if wrong:
        lines += ["    classDef wrong stroke:#c0392b,stroke-width:3px", f"    class {','.join(wrong)} wrong"]
    return "\n".join(lines) + "\n"


def data(result) -> dict:
    """Everything, as plain values."""
    def place(p):
        size = measure(p.screen.text, result.crawl.settings.limit)
        return {"id": p.id, "path": list(p.path), "text": p.screen.text, "open": p.reply.more, "error": p.reply.error, "used": size.used, "limit": size.limit,
                "encoding": size.encoding, "seconds": round(p.reply.seconds, 3), "skipped": p.skipped, "parent": p.parent,
                "exits": [{"answer": e.answer, "label": e.label, "to": e.to, "typed": e.kind == "typed"} for e in p.exits]}
    return {
        "target": result.target, "summary": tally(result), "requests": result.crawl.requests, "cautions": cautions(result),
        "first": [{"place": r.first, "after": list(r.earlier) if r.earlier is not None else None} for r in result.crawl.roots],
        "findings": [{"code": f.code, "level": f.level, "path": list(f.path), "also": [list(m) for m in f.more], "place": f.place, "detail": f.detail,
                      "meaning": RULES[f.code][1], "fix": f.fix} for f in result.findings],
        "places": [place(p) for p in result.places],
    }


def page(result) -> str:
    """One HTML file: the problems, and a phone to walk through the service."""
    template = (Path(__file__).parent / "report.html").read_text(encoding="utf-8")
    values = json.dumps(data(result), ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return template.replace("__TITLE__", html.escape(result.target)).replace("__DATA__", values)


def one_screen(words: str, limit: int = 182) -> str:
    """For ``nyota text``: what a single screen uses."""
    from .checks import PLACEHOLDER
    from .text import name, simplify
    size, screen = measure(words, limit), read(words)
    lines = [f"{size.used} of {size.limit} characters ({size.encoding}). " + ("It fits." if size.fits else f"It is {size.used - size.limit} too long.")]
    if size.odd:
        lines.append("These characters cut the room to 80: " + ", ".join(name(c) for c in size.odd) + ".")
        better = simplify(words)
        if better != words:
            after = measure(better, limit)
            lines += [f"With look-alikes it uses {after.used} of {after.limit}:", "", better]
    if PLACEHOLDER.search(words):
        lines.append(f"It contains {PLACEHOLDER.search(words)[0].strip()!r}, which looks like a missing value.")
    if screen.options:
        lines.append("Choices: " + ", ".join(f"{o.key} {o.label}" for o in screen.options))
    return "\n".join(lines)
