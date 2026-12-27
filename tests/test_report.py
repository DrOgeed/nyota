import json
import re
from pathlib import Path

import pytest

from conftest import africastalking
from examples import soko
from nyota import RULES, check, report
from nyota.cli import main
from nyota.gateway import is_local


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_exit_codes(folder, capsys):
    assert main(["examples.soko:good"]) == 0
    assert "Nothing wrong found" in capsys.readouterr().out
    assert main(["examples.soko:bad"]) == 1
    assert main(["examples.soko:nothing"]) == 2
    assert main(["http://127.0.0.1:9/"]) == 2
    assert main(["whatever"]) == 2


def test_warnings_fail_only_when_strict(folder, monkeypatch):
    monkeypatch.setattr(soko, "warned", soko.build("typo-ends"), raising=False)
    assert main(["examples.soko:warned"]) == 0
    assert main(["examples.soko:warned", "--strict"]) == 1
    assert main(["examples.soko:warned", "--strict", "--ignore", "typo-ends"]) == 0


def test_addresses_on_the_internet_need_permission(folder, capsys):
    assert main(["https://ussd.example.com/"]) == 2
    assert "--remote" in capsys.readouterr().err


@pytest.mark.parametrize("url, local", [
    ("http://localhost:5000/ussd", True), ("http://127.0.0.1/", True), ("http://[::1]:80/", True), ("http://192.168.1.4/", True), ("http://web:8000/", True), ("http://soko.test/", True),
    ("https://soko.co.ke/ussd", False), ("https://localhost.example.com/", False), ("http://8.8.8.8/", False), ("https://abc.ngrok.io/", False),
])
def test_what_counts_as_local(url, local):
    assert is_local(url) is local


def test_files(folder):
    assert main(["examples.soko:bad", "--html", "r.html", "--json", "r.json", "--mermaid", "r.mmd", "--markdown", "r.md"]) == 1
    data = json.loads((folder / "r.json").read_text(encoding="utf-8"))
    assert {"broken", "typo-traps", "back-traps"} <= {f["code"] for f in data["findings"]}
    assert all(data["places"][e["to"]] for p in data["places"] for e in p["exits"] if e["to"] is not None)
    page = (folder / "r.html").read_text(encoding="utf-8")
    assert json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', page, re.S)[1]) == data
    assert (folder / "r.mmd").read_text().startswith("flowchart TD")
    assert "| Error: broken |" in (folder / "r.md").read_text(encoding="utf-8")


def test_text_from_the_service_cannot_break_out():
    evil = '</script><script>alert(1)</script> "] | <b>'
    result = check(lambda session, phone, text: "CON " + evil + "\n1. " + evil + "\n2. B" if not text else "END " + evil)
    page = report.page(result)
    assert "<script>alert" not in page and page.count("</script>") == 2
    assert "<script>" not in report.markdown(result) and "<script>" not in report.mermaid(result)


def test_config_file(folder, serve, capsys):
    seen = {}

    def reply(body, headers):
        seen.update(headers=headers, body=body)
        return africastalking(soko.good)(body, headers)
    url = serve(reply)
    (folder / "nyota.json").write_text(json.dumps({"session": 20, "code": "*483*1#", "headers": {"X-Test": "yes"}, "ignore": ["no-way-back"]}))
    assert main([url]) == 0
    assert "long-journey" in capsys.readouterr().out
    assert seen["headers"]["X-Test"] == "yes" and "%2A483%2A1%23" in seen["body"]
    assert main([url, "--session", "500"]) == 0
    assert "long-journey" not in capsys.readouterr().out


@pytest.mark.parametrize("bad", [["--answer", "x"], ["--header", "x"], ["--ignore", "nope"], ["--config", "missing.json"]])
def test_bad_options(folder, bad):
    assert main(["examples.soko:good", *bad]) == 2


def test_one_screen(capsys):
    assert main(["text", "Karibu’s\\n1. Bei"]) == 0
    out = capsys.readouterr().out
    assert "of 80 characters (UCS-2)" in out and "Karibu's" in out and "1 Bei" in out


def test_rules_are_listed(capsys):
    assert main(["rules"]) == 0
    assert "typo-traps (error)" in capsys.readouterr().out


def test_the_readme_lists_every_rule():
    text = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    for code, (level, meaning, _) in RULES.items():
        assert f"| `{code}` | {level.capitalize()} | {meaning} |" in text
