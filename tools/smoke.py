"""Checks a running prototype from outside: waits for it, then plays one purchase from the requisition to the posting.
python3 tools/smoke.py http://localhost:8000 [built-in|flowable]"""

import json
import sys
import time
import urllib.error
import urllib.request

URL, ENGINE = sys.argv[1].rstrip("/"), sys.argv[2] if len(sys.argv) > 2 else None


def call(path, method="GET"):
    try:
        with urllib.request.urlopen(
            urllib.request.Request(
                URL + path,
                method=method,
                data=b"{}" if method == "POST" else None,
                headers={"Content-Type": "application/json", "X-Persona": "camille"},
            ),
            timeout=60,
        ) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as x:
        return x.code, json.load(x)


end = time.monotonic() + 300
while True:
    try:
        code, health = call("/health")
        break
    except OSError as x:
        if time.monotonic() > end:
            sys.exit(f"No answer from {URL}: {x}")
        time.sleep(2)
assert code == 200 and health["ok"], health
assert not ENGINE or health["process_engine"] == ENGINE, health
code, new = call("/api/scenarios/S01/start", "POST")
assert code == 200, new
steps = []
while (r := call(f"/api/txns/{new['txn_id']}/advance", "POST"))[0] == 200:
    steps.append(r[1]["action"])
    assert len(steps) < 40, steps
assert r[0] == 422, r  # "no further step"
code, t = call(f"/api/txns/{new['txn_id']}")
assert t["invoices"] and all(i["status"] == "POSTED" for i in t["invoices"]), t["invoices"]
print(f"{health['process_engine']}: {new['txn_id']} posted after {', '.join(steps)}")
