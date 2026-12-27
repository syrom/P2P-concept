"""Collects every text the interface can show, from the JavaScript and Python sources, for the check of the French catalogue.

A value inside a text becomes {}. Run it to list the texts that prototype/static/fr.json does not cover."""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC, APP = ROOT / "prototype" / "static", ROOT / "prototype" / "app"
FR = STATIC / "fr.json"
MODULES = (
    "engine",
    "buying",
    "contracts",
    "costs",
    "early_end",
    "follow_up",
    "substitutes",
    "paper",
    "pdfread",
    "hrtb",
    "einvoice",
    "ai",
    "main",
    "flow",
)
SHOWN = re.compile(r"[A-Z][a-z]")  # interface texts start with a capital letter; class names, keys and SQL do not
LETTERS = re.compile(r"[A-Za-z]{2,}")
EDGE = re.compile(r"^[\s,.:;×/]+|[\s,.:;×/]+$")
MARKUP = re.compile(r"[a-z][A-Z]")  # names in invoice files such as TaxAmount
NOT_SHOWN = re.compile(
    r"^(NaN|Bearer|Idempotency-Key|Set FLOWABLE_PASSWORD|Authorization|Content-Type|Extract a purchase|Invoice data|Extension|To \{\} \{\}|Date \{\}|Net \{\} Tax|Not stated|Peppol BIS|Accounts receivable"
    r"|Intra-Community|Export outside|Exempt from tax|Lille|Sevilla|Montréal|Dallas|Singapore|London|Allowance|Charge$|Refusée|Flowable$|Word$|Entry \{\}, |English$|Français$|\{\} x \{\} \{\})"
)


def clean(text):
    return EDGE.sub("", re.sub(r"\s+", " ", text))


def javascript(src):
    """Walks through strings and nested templates. Returns the texts of html templates, plain templates and strings."""
    out = []

    def string(i, quote):
        j = i + 1
        while src[j] != quote:
            j += 2 if src[j] == "\\" else 1
        return src[i + 1 : j].replace("\\" + quote, quote), j + 1

    def template(i, is_html):
        parts, buf, j = [], "", i + 1
        while src[j] != "`":
            if src.startswith("${", j):
                parts.append(buf)
                buf, j = "", code(j + 2, "}")
            else:
                buf, j = buf + src[j], j + 1
        parts.append(buf)
        if is_html:
            whole = "\0".join(parts)
            out.extend(re.findall(r'\s(?:label|title|text|hint|empty|placeholder|aria-label)="([^"\0]*)"', whole))
            out.extend(t for chunk in re.sub(r"<[^>]*>", "\1", whole).split("\1") for t in chunk.split("\0") if LETTERS.search(t))
        elif SHOWN.match(EDGE.sub("", "{}".join(parts)).lstrip("{} ,")) or " " in "".join(parts).strip():
            out.append("{}".join(parts))
        return j + 1

    def code(i, end):
        depth, last = 0, ""
        while i < len(src):
            c = src[i]
            if src.startswith("//", i) and last != ":" and not end:
                i = src.index("\n", i)
            elif src.startswith("/*", i):
                i = src.index("*/", i) + 2
            elif c == "/" and last in "(,=:?&|" and last:  # regular expression
                while True:
                    i += 1
                    if src[i] == "[":
                        i = src.index("]", i)
                    elif src[i] == "\\":
                        i += 1
                    elif src[i] == "/":
                        break
                i += 1
            elif c == '"':
                text, i = string(i, c)
                if SHOWN.match(text.lstrip(" ,.")):
                    out.append(text)
            elif c == "`":
                i = template(i, src[i - 4 : i] == "html")
            elif c == end and not depth:
                return i + 1
            else:
                depth += (c == "{") - (c == "}")
                i += 1
            if not c.isspace():
                last = c
        return i

    code(0, "")
    return out


def python(path):
    """Texts of messages, findings, log entries, step labels and reasons."""
    tree, out = ast.parse(path.read_text(encoding="utf-8")), []
    doc = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Module | ast.FunctionDef | ast.ClassDef) and n.body and isinstance(n.body[0], ast.Expr)
    }
    inner = {
        id(v)
        for n in ast.walk(tree)
        if isinstance(n, ast.JoinedStr)
        for v in ast.walk(n)
        if v is not n and isinstance(v, ast.Constant | ast.JoinedStr)
    }
    for n in ast.walk(tree):
        if id(n) in doc or id(n) in inner:
            continue
        if isinstance(n, ast.JoinedStr):
            text = "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            text = n.value
        else:
            continue
        if (
            SHOWN.match(text.lstrip("{} ,(':"))
            and (" " in text or text.isalpha())
            or isinstance(n, ast.JoinedStr)
            and re.search(r" [a-z]{2,} ", text)
            and not re.search(r"\b(SELECT|WHERE|FROM|AND|ORDER BY)\b", text)
        ):
            out.append(text)
    return out


def texts():
    found = {}
    for f in sorted(STATIC.glob("*.js")):
        for t in javascript(f.read_text(encoding="utf-8")):
            found.setdefault(clean(t), f.name)
    for name in MODULES:
        for t in python(APP / f"{name}.py"):
            found.setdefault(clean(t), name + ".py")
    sys.path[:0] = [str(ROOT / "processes"), str(ROOT / "prototype")]
    import build_processes
    from app import scenarios

    for pid, p in build_processes.PROCESSES.items():
        for t in [
            p["name"],
            *p["lanes"],
            *(n[1] for n in p["nodes"].values()),
            *(f[2] for f in p["flows"] if len(f) > 2),
            *build_processes.MARKS.values(),
        ]:
            found.setdefault(clean(t or ""), pid)
    for s in scenarios.SCENARIOS.values():
        for t in [s["name"], *s["shows"]]:
            found.setdefault(clean(t), "scenarios.py")
    return {k: v for k, v in found.items() if LETTERS.search(k) and not MARKUP.search(k) and not NOT_SHOWN.search(k)}


if __name__ == "__main__":
    known = json.loads(FR.read_text(encoding="utf-8")) if FR.exists() else {}
    for text, where in texts().items():
        if text not in known:
            print(f"{where}\t{text}")
