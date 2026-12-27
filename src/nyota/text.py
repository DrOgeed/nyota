"""How much of a USSD message a screen uses.

A USSD message carries 160 octets (3GPP TS 23.038). In the GSM 7-bit alphabet
that is 182 characters. One character outside that alphabet switches the whole
message to UCS-2, where only 80 fit.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

GSM = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
EXTENDED = set("^{}\\[~]|€\f")  # an escape plus the character: two places each

# Look-alikes that fit, for the characters editors and phones like to insert.
SWAPS = {
    "’": "'", "‘": "'", "ʼ": "'", "`": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", "…": "...", "•": "*", "·": ".", "×": "x",
    "→": ">", "←": "<", "ç": "Ç", "\t": " ", "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u200b": "", "\ufeff": "", "\u200e": "", "\u200f": "",
}


@dataclass(frozen=True)
class Size:
    encoding: str  # "GSM-7" or "UCS-2"
    used: int
    limit: int
    odd: str  # the characters that forced UCS-2

    @property
    def fits(self) -> bool:
        return self.used <= self.limit


def measure(text: str, limit: int = 182) -> Size:
    odd = "".join(dict.fromkeys(c for c in text if c not in GSM and c not in EXTENDED))
    if odd:
        # Characters beyond the basic plane, emoji for instance, take two places.
        return Size("UCS-2", len(text.encode("utf-16-be")) // 2, limit * 80 // 182, odd)
    return Size("GSM-7", sum(2 if c in EXTENDED else 1 for c in text), limit, "")


def simplify(text: str) -> str:
    """The same text with look-alikes swapped in, where one exists."""
    return "".join(SWAPS.get(c, c) for c in text)


def name(c: str) -> str:
    called = unicodedata.name(c, "U+%04X" % ord(c)).lower()
    return f"{c} ({called})" if c.isprintable() and not c.isspace() else called
