"""Every text of the interface has a French translation. Names, titles and typed texts stay as they are."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import ui_texts  # noqa: E402

FRENCH = json.loads((ROOT / "prototype" / "static" / "fr.json").read_text(encoding="utf-8"))
NAMES = {"Psft", "Kyriba", "Insee", "Cxml"}


def nice(code):
    """The same rule as in lib.js."""
    text = code.replace("_", " ").lower()
    return text[:1].upper() + text[1:]


def test_every_text_is_translated():
    assert not sorted(t for t in ui_texts.texts() if t not in FRENCH)


def test_translations_keep_every_value():
    wrong = [k for k, v in FRENCH.items() if len(re.findall(r"\{\}", k)) != len(re.findall(r"\{\d?\}", v)) or not v.strip()]
    assert not wrong


def test_codes_and_log_entries_are_translated(full):
    db, seen = full.db, set()
    for c in db.q(
        "SELECT table_name t, column_name c FROM information_schema.columns WHERE table_schema = 'main' AND data_type = 'VARCHAR'"
    ):
        if c["c"].endswith("_code"):
            continue
        for r in db.q(f'SELECT DISTINCT "{c["c"]}" v FROM "{c["t"]}" WHERE "{c["c"]}" IS NOT NULL'):
            if re.fullmatch(r"[A-Z]{4,}|[A-Z]+(_[A-Z]+)+", r["v"]):
                seen.add(nice(r["v"]))
    for r in db.q("SELECT action, detail FROM event_log"):
        seen |= {r["action"], *(nice(k) for k in json.loads(r["detail"]))}
    known = {k.lower() for k in FRENCH}
    assert not sorted(s for s in seen - NAMES if s.lower() not in known)


def test_a_new_text_is_found(tmp_path):
    """The search notices texts on a page and in a message, so that a missing translation cannot stay unseen."""
    page, program = tmp_path / "page.js", tmp_path / "program.py"
    page.write_text(
        'export const Page = () => html`<h2>Brand new heading</h2><button title="Brand new hint">x</button>`;', encoding="utf-8"
    )
    program.write_text('raise Invalid(f"Brand new message for {name}")', encoding="utf-8")
    assert {"Brand new heading", "Brand new hint"} <= {ui_texts.clean(t) for t in ui_texts.javascript(page.read_text(encoding="utf-8"))}
    assert "Brand new message for {}" in ui_texts.python(program)
