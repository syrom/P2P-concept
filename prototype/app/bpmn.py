"""Reads the BPMN files in /processes, so that the order of steps exists in one place only.

The built-in mode follows these files directly. With Flowable the engine runs the same files.
"""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

DIR = Path(__file__).resolve().parents[2] / "processes"
NS = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
FL = "{http://flowable.org/bpmn}"
KINDS = dict(
    startEvent="start",
    endEvent="end",
    exclusiveGateway="gateway",
    intermediateCatchEvent="timer",
    receiveTask="receive",
    serviceTask="service",
    callActivity="call",
    userTask="user",
)

NODES: dict[str, dict[str, str]] = {}  # process -> node -> kind
CALLS: dict[tuple[str, str], str] = {}  # (process, node) -> called process
FLOWS: dict[tuple[str, str], list] = {}  # (process, node) -> [(condition or None, next node)]
START: dict[str, str] = {}

for _f in sorted(DIR.glob("*.bpmn")):
    _p = ET.parse(_f).getroot().find(NS + "process")  # noqa: S314  own files, part of the program
    if _p is None:
        raise RuntimeError(f"{_f.name} contains no process")
    _pid = _p.attrib["id"]
    NODES[_pid] = {}
    for _x in _p:
        _tag, _id = _x.tag.removeprefix(NS), _x.get("id", "")
        if _tag in KINDS:
            NODES[_pid][_id] = KINDS[_tag]
            if _tag == "startEvent":
                START[_pid] = _id
            if _tag == "callActivity":
                CALLS[_pid, _id] = _x.attrib["calledElement"]
        elif _tag == "sequenceFlow":
            _c = _x.find(NS + "conditionExpression")
            FLOWS.setdefault((_pid, _x.attrib["sourceRef"]), []).append((None if _c is None else _c.text, _x.attrib["targetRef"]))


def holds(condition, v):
    """Evaluates the small expression language used in the files: name == value, != , && and ||."""

    def one(t):
        m = re.fullmatch(r"\s*(\w+)\s*(==|!=)\s*(true|false|'[^']*')\s*", t)
        if not m:
            raise ValueError(f"Unknown condition {t!r}")
        want = {"true": True, "false": False}.get(m[3], m[3].strip("'"))
        return (v[m[1]] == want) == (m[2] == "==")  # a missing result is an error, as in Flowable

    return condition is None or any(all(one(t) for t in part.split("&&")) for part in condition.strip()[2:-1].split("||"))


def follow(process, node, v):
    for condition, target in FLOWS[process, node]:
        if holds(condition, v):
            return target
    raise ValueError(f"No way out of {process}.{node} with {v}")
