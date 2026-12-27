"""Nyota dials a USSD service, tries every choice, and reports what is wrong."""
from __future__ import annotations

from dataclasses import dataclass

from .checks import LEVELS, RULES, Checks, Finding
from .crawl import Crawl, Place, Settings
from .gateway import CannotReach, Function, Gateway, load

__version__ = "0.1.0"


@dataclass
class Result:
    target: str
    crawl: Crawl
    findings: list[Finding]

    @property
    def places(self) -> list[Place]:
        return self.crawl.places

    def of(self, level: str) -> list[Finding]:
        return [f for f in self.findings if f.level == level]

    @property
    def errors(self) -> list[Finding]:
        return self.of("error")

    @property
    def warnings(self) -> list[Finding]:
        return self.of("warning")

    def __str__(self) -> str:
        from .report import plain
        return plain(self)


def check(target, style: str = "africastalking", **settings) -> Result:
    """Explore and check a service.

    target is a web address, "module:function", a Gateway, or a function that
    takes (session_id, phone, text) and returns "CON ..." or "END ...".
    """
    gateway = target if isinstance(target, Gateway) else Function(target) if callable(target) else load(target, style)
    crawl = Crawl(gateway, Settings(**settings)).run()
    return Result(target if isinstance(target, str) else getattr(target, "__name__", gateway.name), crawl, Checks(crawl).run())


__all__ = ["CannotReach", "Finding", "Gateway", "LEVELS", "Place", "RULES", "Result", "Settings", "check"]
