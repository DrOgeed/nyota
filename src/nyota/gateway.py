"""Speaks to a USSD service the way a mobile network's gateway does."""
from __future__ import annotations

import http.client
import importlib
import ipaddress
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass


@dataclass
class Reply:
    text: str = ""
    more: bool = False  # the session stays open and waits for an answer
    error: str = ""  # what went wrong, in plain words
    seconds: float = 0.0
    raw: str = ""


class CannotReach(Exception):
    """The service is not there at all."""


class Session:
    """One call to the service, from dialling to hanging up."""

    def __init__(self, gateway: Gateway, phone: str):
        self.gateway, self.phone = gateway, phone
        self.id = "nyota" + uuid.uuid4().hex[:18]
        self.sent: list[str] = []
        self.state = ""  # carried between requests by some gateways

    def dial(self) -> Reply:
        return self._ask(None)

    def send(self, answer: str) -> Reply:
        self.sent.append(answer)
        return self._ask(answer)

    def repeat(self) -> Reply:
        """The same request again, as a gateway does after a network hiccup."""
        return self._ask(self.sent[-1] if self.sent else None)

    def _ask(self, answer: str | None) -> Reply:
        began = time.perf_counter()
        reply = self.gateway.ask(self, answer)
        reply.seconds = time.perf_counter() - began
        return reply


class Gateway:
    name = ""
    repeats_whole_history = False  # every request carries all answers so far

    def ask(self, session: Session, answer: str | None) -> Reply:
        raise NotImplementedError

    def session(self, phone: str) -> Session:
        return Session(self, phone)


class Http(Gateway):
    def __init__(self, url: str, code: str = "*384#", timeout: float = 15, headers: dict | None = None):
        self.url, self.code, self.timeout, self.headers = url, code, timeout, dict(headers or {})

    def post(self, body: bytes, kind: str) -> tuple[str, str]:
        """(body, error)"""
        req = urllib.request.Request(self.url, body, {**self.headers, "Content-Type": kind}, method="POST")
        late = f"no answer within {self.timeout:g} seconds"
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.read(1_000_000).decode("utf-8", "replace"), ""
        except urllib.error.HTTPError as e:
            return e.read(4000).decode("utf-8", "replace"), f"the server answered HTTP {e.code}"
        except (TimeoutError, socket.timeout):
            return "", late
        except urllib.error.URLError as e:
            if isinstance(e.reason, (TimeoutError, socket.timeout)):
                return "", late
            raise CannotReach(f"cannot reach {self.url}: {e.reason}") from None
        except (http.client.HTTPException, ConnectionError) as e:
            return "", f"the connection broke ({type(e).__name__})"


def read_con_end(raw: str, error: str = "") -> Reply:
    """Africa's Talking style: the first word says whether the session goes on."""
    if error:
        return Reply(error=error, raw=raw)
    if not raw.strip():
        return Reply(error="the reply is empty", raw=raw)
    word, rest = raw[:3], raw[3:]
    if word not in ("CON", "END") or rest[:1].isalnum():
        return Reply(raw.strip()[:500], error="the reply starts with neither CON nor END", raw=raw)
    return Reply(rest.strip(), more=word == "CON", raw=raw)


class AfricasTalking(Http):
    """Form fields sessionId, serviceCode, phoneNumber, networkCode and text,
    where text holds every answer so far, joined by ``*``."""

    name = "africastalking"
    repeats_whole_history = True

    def ask(self, session, answer):
        form = {"sessionId": session.id, "serviceCode": self.code, "phoneNumber": session.phone, "networkCode": "63902", "text": "*".join(session.sent)}
        return read_con_end(*self.post(urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"))


class Json(Http):
    def exchange(self, body: dict) -> tuple[dict, Reply | None]:
        raw, error = self.post(json.dumps(body).encode(), "application/json")
        if error:
            return {}, Reply(error=error, raw=raw)
        if not raw.strip():
            return {}, Reply(error="the reply is empty", raw=raw)
        try:
            out = json.loads(raw)
        except ValueError:
            out = None
        return (out, None) if isinstance(out, dict) else ({}, Reply(raw.strip()[:500], error="the reply is not a JSON object", raw=raw))


class Arkesel(Json):
    """JSON with the newest answer only; the reply says continueSession."""

    name = "arkesel"
    FIELDS = ("sessionID", "userID", "msisdn", "message", "continueSession")

    def ask(self, session, answer):
        out, bad = self.exchange({
            "sessionID": session.id, "userID": "NYOTA", "newSession": answer is None, "msisdn": session.phone.lstrip("+"),
            "userData": self.code if answer is None else answer, "network": "MTN"})
        if bad:
            return bad
        text, raw = str(out.get("message", "")).strip(), json.dumps(out)
        missing = [k for k in self.FIELDS if k not in out]
        if missing:
            return Reply(text, error="the reply lacks " + ", ".join(missing), raw=raw)
        if not isinstance(out["continueSession"], bool):
            return Reply(text, error="continueSession is not true or false", raw=raw)
        return Reply(text, more=out["continueSession"], raw=raw)


class Hubtel(Json):
    """JSON with Type, Message and a ClientState that is handed back once."""

    name = "hubtel"

    def ask(self, session, answer):
        out, bad = self.exchange({
            "Type": "Initiation" if answer is None else "Response", "Message": self.code if answer is None else answer,
            "ServiceCode": self.code.strip("*#"), "Operator": "mtn", "ClientState": session.state, "Mobile": session.phone.lstrip("+"),
            "SessionId": session.id, "Sequence": len(session.sent) + 1, "Platform": "USSD"})
        if bad:
            return bad
        text, raw, kind = str(out.get("Message") or "").strip(), json.dumps(out), str(out.get("Type", "")).lower()
        session.state = out.get("ClientState") or ""
        if kind not in ("response", "release"):
            return Reply(text, error="Type is neither response nor release", raw=raw)
        return Reply(text, more=kind == "response", raw=raw)


class Function(Gateway):
    """A Python function in this process: f(session_id, phone, text) -> "CON ..."."""

    name = "function"
    repeats_whole_history = True

    def __init__(self, function):
        self.function = function

    def ask(self, session, answer):
        try:
            out = self.function(session.id, session.phone, "*".join(session.sent))
        except Exception as e:
            return Reply(error=f"the function raised {type(e).__name__}: {e}"[:300])
        return read_con_end(out if isinstance(out, str) else "")


STYLES = {c.name: c for c in (AfricasTalking, Arkesel, Hubtel)}


def load(target: str, style: str = "africastalking", **options) -> Gateway:
    """A gateway for a web address, or for ``module:function``."""
    if target.startswith(("http://", "https://")):
        return STYLES[style](target, **options)
    module, _, function = target.partition(":")
    if not function:
        raise ValueError(f"{target!r} is neither a web address nor module:function")
    sys.path.insert(0, os.getcwd())
    found = importlib.import_module(module)
    for part in function.split("."):
        found = getattr(found, part)
    return Function(found)


def is_local(url: str) -> bool:
    """Whether an address can only be this computer or a private network."""
    host = urllib.parse.urlsplit(url).hostname or ""
    if host == "localhost" or host.endswith((".localhost", ".test", ".local")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return bool(host) and "." not in host  # a container or machine name such as "web"
    return ip.is_loopback or ip.is_private
