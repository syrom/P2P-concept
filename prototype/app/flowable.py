"""Connects the business rules to a Flowable server over its REST interface.

Nothing is sent while a database transaction is open. Persons' decisions are queued in process_command together
with the business change; pump() sends them and carries out the automatic steps Flowable asks for. After a crash
everything is repeated safely: found targets and finished jobs are stored before the engine is told.
"""

import base64
import hashlib
import http.client
import io
import json
import logging
import threading
import time
import zipfile
from urllib.parse import quote, urlsplit

from .bpmn import DIR
from .flow import KEYS, BuiltIn

log = logging.getLogger("p2p.flowable")
WORKER, RECEIVE, TIMERS = "p2p-service", ("submit_bid", "deliver", "await_invoice"), "wait_due"
LOST_AFTER, SETTLE_LIMIT, JOB_LOCK, CATCH_UP = 60, 10, 60, 1  # seconds
IN_MOTION = """SELECT txn_id FROM requisition WHERE status IN ('SUBMITTED', 'AWARDED', 'ORDERING') UNION SELECT txn_id FROM invoice WHERE status IN ('RECEIVED', 'RELEASED')
               UNION SELECT txn_id FROM invoice i WHERE status = 'POSTED' AND NOT EXISTS (SELECT 1 FROM psft_voucher p WHERE p.invoice_id = i.invoice_id)
                     AND NOT EXISTS (SELECT 1 FROM outbound_message m WHERE m.ref_id = i.invoice_id AND m.message_type = 'VOUCHER' AND m.status = 'FAILED')
               UNION SELECT reading_id FROM invoice_reading WHERE status = 'RECEIVED'
               UNION SELECT txn_id FROM requisition JOIN rfq USING (pr_id) WHERE rfq.status = 'PREPARED'
               UNION SELECT delegation_id FROM delegation WHERE status = 'ACCEPTED'"""


class Rest:
    """Small JSON client with one open connection per thread."""

    def __init__(self, url, user, password):
        u = urlsplit(url)
        self.kind = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        self.host, self.base, self.local = u.netloc, u.path.rstrip("/"), threading.local()
        self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

    def __call__(self, method, path, body=None, raw=None, ctype="application/json"):
        """Returns the answer, or None when the object does not exist (any more)."""
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        con = getattr(self.local, "con", None)
        if con is None:
            con = self.local.con = self.kind(self.host, timeout=20)
        try:
            con.request(method, self.base + path, data, {"Authorization": self.auth, "Content-Type": ctype, "Accept": "application/json"})
            r = con.getresponse()
            text = r.read()
        except (OSError, http.client.HTTPException) as x:
            con.close()
            self.local.con = None
            raise ConnectionError(f"Flowable does not answer: {x}") from x
        if r.status == 404:
            return None
        if r.status >= 400:
            raise RuntimeError(f"Flowable refused {method} {path}: {r.status} {text[:300].decode(errors='replace')}")
        return json.loads(text) if text else {}


def pack(v):
    return [dict(name=k, value=x, **(dict(type="json") if isinstance(x, (list, dict)) else {})) for k, x in v.items() if x is not None]


def unpack(variables):
    return {x["name"]: x["value"] for x in variables or []}


class Flowable(BuiltIn):
    def __init__(self, engine, rest):
        super().__init__(engine)
        self.rest, self.lock, self.missing, self.dirty, self.controls = rest, threading.RLock(), {}, False, False

    # ---- called by the business rules, inside their transaction ---------------
    def queue(self, action, process, node, v, assignee=None):
        db = self.e.db
        db.ins(
            "process_command",
            seq=(db.val("SELECT MAX(seq) FROM process_command") or 0) + 1,
            business_key=v.get("txnId") or v.get("alertId") or v.get("delegationId") or v.get("readingId") or process,
            action=action,
            process_id=process,
            node_id=node,
            assignee_id=assignee,
            variables=json.dumps(v),
            target_id=None,
            status="QUEUED",
            created_at=self.e.now,
        )
        self.dirty = True
        self.controls = self.controls or process in ("supervision", "log_seal", "early_end")

    def start(self, process, **v):
        self.queue("START", process, None, v)

    def complete(self, process, node, more=False, actor=None, **v):
        self.queue("COMPLETE", process, node, v, actor)

    def assign(self, process, node, person, **v):
        self.queue("ASSIGN", process, node, v, person)

    def signal(self, process, node, **v):
        self.queue("SIGNAL", process, node, v)

    def cancel(self, process, **v):
        self.queue("CANCEL", process, None, v)

    def repeat(self, seq):
        self.missing.pop(seq, None)
        self.dirty = True

    # ---- sending --------------------------------------------------------------
    def settle(self, txn=None):
        """Works until nothing is queued and no automatic step is left, at most SETTLE_LIMIT seconds."""
        end = time.monotonic() + SETTLE_LIMIT
        while time.monotonic() < end:
            try:
                if self.pump():
                    continue
            except ConnectionError as x:  # the business change is stored, only the engine is late
                log.warning("%s", x)
                time.sleep(0.2)
                continue
            with self.e.db.lock:
                busy = self.e.db.one("SELECT 1 FROM process_command WHERE status = 'QUEUED'") or self.e.db.one(IN_MOTION)
            # Control runs and early endings show in no document until their automatic step is done.
            if (
                not busy
                and self.controls
                and any(
                    self.rest("GET", f"/service/runtime/process-instances?size=1&processDefinitionKey={k}")["total"]
                    for k in ("supervision", "log_seal", "early_end")
                )
            ):
                busy = True
            if not busy:
                self.dirty = self.controls = False
                return
            time.sleep(0.05)
        log.warning("Flowable is behind; the background worker continues")

    def pump(self):
        """One round: queued commands first, then open jobs. Returns how much was done."""
        with self.lock:
            return self.send() + self.work()

    def send(self):
        db, n, blocked = self.e.db, 0, set()
        with db.lock:
            todo = db.q("SELECT * FROM process_command WHERE status = 'QUEUED' ORDER BY seq")
        for c in todo:
            if c["business_key"] in blocked:
                continue
            try:
                sent = getattr(self, "do_" + c["action"].lower())(c, json.loads(c["variables"]))
            except RuntimeError as x:  # one refused command must not stop the other purchases
                log.warning("%s", x)
                sent = False
            if sent:
                self.mark(c, status="DONE")
                self.missing.pop(c["seq"], None)
                n += 1
            else:
                blocked.add(c["business_key"])
                if time.monotonic() - self.missing.setdefault(c["seq"], time.monotonic()) > LOST_AFTER:
                    with db.tx():
                        db.upd("process_command", dict(seq=c["seq"]), status="FAILED")
                        self.e.alert(
                            "Process out of step",
                            "HIGH",
                            c["business_key"] if c["business_key"].startswith("T-") else None,
                            f"Flowable does not wait at {c['process_id']}.{c['node_id']} (command {c['seq']})",
                        )
        return n

    def mark(self, c, **values):
        with self.e.db.tx() as db:
            db.upd("process_command", dict(seq=c["seq"]), **values)

    def do_start(self, c, v):
        if (
            c["target_id"]
            and self.rest(
                "POST",
                "/service/query/historic-process-instances",
                dict(
                    processDefinitionKey=c["process_id"],
                    variables=[dict(name="commandId", value=c["seq"], operation="equals", type="long")],
                ),
            )["data"]
        ):
            return True  # an earlier attempt reached the engine
        self.mark(c, target_id="SENT")
        self.rest(
            "POST",
            "/service/runtime/process-instances",
            dict(
                processDefinitionKey=c["process_id"],
                businessKey=c["business_key"],
                variables=pack(v) + [dict(name="commandId", value=c["seq"], type="long")],
            ),
        )
        return True

    def where(self, process, v):
        key = KEYS.get(process, "txnId")
        return dict(processDefinitionKey=process, processInstanceVariables=[dict(name=key, value=v[key], operation="equals")])

    def do_complete(self, c, v):
        target = c["target_id"]
        if not target:
            q = dict(
                self.where(c["process_id"], v),
                taskDefinitionKey=c["node_id"],
                **(dict(assignee=c["assignee_id"]) if c["assignee_id"] and c["node_id"].startswith("approve") else {}),
            )
            found = self.rest("POST", "/service/query/tasks", q)["data"]
            if not found:
                return False
            target = found[0]["id"]
            self.mark(c, target_id=target)
        self.rest("POST", f"/service/runtime/tasks/{target}", dict(action="complete", variables=pack(v)))  # None: already completed
        return True

    def do_assign(self, c, v):
        """The open task gets another person, the list of approvers changes for the tasks that follow. May be repeated safely."""
        found = self.rest("POST", "/service/query/tasks", dict(self.where(c["process_id"], v), taskDefinitionKey=c["node_id"]))["data"]
        if not found:
            return False
        self.rest(
            "PUT", f"/service/runtime/process-instances/{found[0]['processInstanceId']}/variables", pack(dict(approvers=v["approvers"]))
        )
        self.rest("PUT", f"/service/runtime/tasks/{found[0]['id']}", dict(assignee=c["assignee_id"]))
        return True

    def do_signal(self, c, v):
        """The receive step keeps its execution ID when the process moves on, so the step is part of the check."""
        place = self.waiting_place(c["process_id"], c["node_id"], v)
        if c["target_id"]:
            if place and place["id"] == c["target_id"]:
                self.trigger(place["id"], v)
            return True
        if not place:
            if c["node_id"] == "await_invoice":
                self.move_timer(c["process_id"], v)  # the invoice came before the due date
            return False
        self.mark(c, target_id=place["id"])
        self.trigger(place["id"], v)
        return True

    def do_cancel(self, c, v):
        """Deletes the process of the purchase. Processes it has called go with it."""
        if c["target_id"]:
            self.rest("DELETE", f"/service/runtime/process-instances/{c['target_id']}")  # None: already gone
            return True
        key = KEYS.get(c["process_id"], "txnId")
        found = self.rest(
            "POST",
            "/service/query/process-instances",
            dict(processDefinitionKey=c["process_id"], variables=[dict(name=key, value=v[key], operation="equals")]),
        )["data"]
        if not found:
            return False
        self.mark(c, target_id=found[0]["id"])
        self.rest("DELETE", f"/service/runtime/process-instances/{found[0]['id']}")
        return True

    def waiting_place(self, process, node, v):
        found = self.rest("POST", "/service/query/executions", dict(self.where(process, v), activityId=node))["data"]
        return found[0] if found else None

    def trigger(self, execution, v):
        self.rest("PUT", f"/service/runtime/executions/{execution}", dict(action="trigger", variables=pack(v)))

    def move_timer(self, process, v):
        key = KEYS.get(process, "txnId")
        for p in self.rest(
            "POST",
            "/service/query/process-instances",
            dict(processDefinitionKey=process, variables=[dict(name=key, value=v[key], operation="equals")]),
        )["data"]:
            for t in self.rest("GET", f"/service/management/timer-jobs?processInstanceId={p['id']}")["data"]:
                self.rest("POST", f"/service/management/timer-jobs/{t['id']}", dict(action="move"))

    # ---- automatic steps --------------------------------------------------------
    def work(self):
        topics = {
            j["processDefinitionId"].split(":")[0] + "." + j["elementId"]
            for j in self.rest("GET", "/external-job-api/jobs?size=100")["data"]
            if not j["lockOwner"] or j["lockOwner"] == WORKER
        }
        n = 0
        for topic in sorted(topics):
            for job in (
                self.rest(
                    "POST",
                    "/external-job-api/acquire/jobs",
                    dict(topic=topic, lockDuration=f"PT{JOB_LOCK}S", numberOfTasks=10, workerId=WORKER),
                )
                or []
            ):
                n += self.carry_out(job, *topic.split("."))
        return n

    def carry_out(self, job, process, node):
        db, v = self.e.db, unpack(job["variables"])
        if node == "run_controls":
            self.waiting = self.snapshot(CATCH_UP)
        try:
            with db.tx():
                saved = db.val("SELECT result FROM process_step WHERE job_id = ?", job["id"])
                if saved is None:
                    saved = json.dumps(self.e.step(process, node, v))
                    db.ins("process_step", job_id=job["id"], process_id=process, node_id=node, result=saved, created_at=self.e.now)
        except Exception as x:
            log.exception("Step %s.%s failed", process, node)
            left = job["retries"] - 1
            if not left:
                with db.tx():
                    self.e.alert("Process step failed", "HIGH", v.get("txnId"), f"{process}.{node}: {x}")
            self.rest(
                "POST",
                f"/external-job-api/acquire/jobs/{job['id']}/fail",
                dict(workerId=WORKER, errorMessage=str(x)[:500], retries=left, retryTimeout="PT5S"),
            )
            return 1
        for last in (False, True):  # a second try saves the wait for the lock to end; None: the first one had arrived
            try:
                self.rest(
                    "POST", f"/external-job-api/acquire/jobs/{job['id']}/complete", dict(workerId=WORKER, variables=pack(json.loads(saved)))
                )
                break
            except ConnectionError:
                if last:
                    raise
            except RuntimeError as x:  # the lock has run out: the job comes again and the stored result is used
                log.warning("%s", x)
                break
        return 1

    # ---- comparison -------------------------------------------------------------
    def rows(self, path, **body):
        """All pages of a query."""
        out = []
        while True:
            r = self.rest("POST", path + f"?size=500&start={len(out)}", body)
            out += r["data"]
            if len(out) >= r["total"] or not r["data"]:
                return out

    def person_steps(self):
        """Open steps of persons in Flowable: {(process, step, key)}. This is the work list of the engine."""
        out = set()
        for t in self.rows("/service/query/tasks", includeProcessVariables=True):
            process = t["processDefinitionId"].split(":")[0]
            out.add((process, t["taskDefinitionKey"], unpack(t["variables"]).get(KEYS.get(process, "txnId"))))
        return out

    def snapshot(self, catch_up=0):
        """Everything Flowable waits for, together with the last log entry seen before.
        Flowable finishes a step shortly after its answer. The pause keeps such a step from looking lost."""
        db = self.e.db
        with db.lock:
            seq = db.val("SELECT MAX(seq) FROM event_log") or 0
        time.sleep(catch_up)
        keys = {
            p["id"]: (p["processDefinitionId"].split(":")[0], unpack(p["variables"]))
            for p in self.rows("/service/query/process-instances", includeProcessVariables=True)
        }
        out = self.person_steps()

        def add(instance, node):
            if instance in keys:
                process, v = keys[instance]
                out.add((process, node, v.get(KEYS.get(process, "txnId"))))

        for node in RECEIVE:
            for x in self.rows("/service/query/executions", activityId=node):
                add(x["processInstanceId"], TIMERS if node == "await_invoice" else node)
        start = 0
        while page := self.rest("GET", f"/service/management/timer-jobs?size=500&start={start}")["data"]:
            for t in page:
                if t["elementId"] == TIMERS:
                    add(t["processInstanceId"], TIMERS)
            start += len(page)
        return seq, out

    # ---- start --------------------------------------------------------------------
    def deploy(self):
        """Loads the BPMN files when they have changed since the last deployment."""
        files = sorted(DIR.glob("*.bpmn"))
        name = "p2p-" + hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:16]
        if self.rest("GET", f"/service/repository/deployments?name={quote(name)}")["data"]:
            return
        buf, mark = io.BytesIO(), "p2p-boundary-7f3a"
        with zipfile.ZipFile(buf, "w") as z:
            for f in files:
                z.write(f, f.stem + ".bpmn20.xml")
        raw = (
            (
                f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="{name}.zip"\r\nContent-Type: application/zip\r\n\r\n'
            ).encode()
            + buf.getvalue()
            + f"\r\n--{mark}--\r\n".encode()
        )
        self.rest("POST", "/service/repository/deployments", raw=raw, ctype=f"multipart/form-data; boundary={mark}")

    def prepare(self, fresh, wait=120):
        """Waits for the server and loads the processes. A new P2P database needs an empty engine."""
        end = time.monotonic() + wait
        while True:
            try:
                known = self.rest("GET", "/service/history/historic-process-instances?size=1")["total"]  # running or finished
                break
            except ConnectionError, RuntimeError:
                if time.monotonic() > end:
                    raise
                time.sleep(1)
        if fresh and known:
            raise RuntimeError(
                f"The P2P database is new but Flowable still holds {known} processes. Empty both together, for example with: docker compose down -v"
            )
        self.deploy()

    def keep_working(self, every=1.0):
        """Background thread: due dates, retries and everything a request did not finish."""

        def loop():
            while True:
                try:
                    if self.pump():
                        continue
                except Exception as x:  # the engine may be restarting; the queue is kept
                    log.warning("%s", x)
                time.sleep(every)

        threading.Thread(target=loop, daemon=True, name="p2p-flowable").start()
