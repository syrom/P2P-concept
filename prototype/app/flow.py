"""Moves a process on. Two versions with the same methods: BuiltIn follows the BPMN files inside the
database transaction; Flowable (flowable.py) queues the same calls for the Flowable engine."""

from .bpmn import CALLS, NODES, START, follow

KEYS = dict(
    invoice_to_voucher="invoiceId",
    post_and_hand_over="invoiceId",
    finding_review="alertId",
    substitution="delegationId",
    paper_intake="readingId",
)  # all others: txnId


class BuiltIn:
    waiting = None  # (last log entry, open steps) reported by an outside engine, for the daily comparison
    dirty = False  # True when commands for an outside engine are queued

    def __init__(self, engine):
        self.e = engine

    def start(self, process, **v):
        self.walk(process, START[process], v)

    def complete(self, process, node, more=False, **v):
        """A person has finished a step. more: further approvers of the same step follow."""
        if not more:
            self.walk(process, node, v)

    def assign(self, process, node, person, **v):
        """Another person takes over an open step. Here the documents alone decide who that is."""

    def signal(self, process, node, **v):
        """Something arrived from outside: an offer, a delivery or an invoice."""
        self.walk(process, node, v)

    def cancel(self, process, **v):
        """Ends a process early. Here nothing waits in memory: the documents say that nothing is open any more."""

    def repeat(self, seq):
        """A command that failed is queued again. Here no command can fail."""

    def settle(self, txn=None):
        """Waits until all automatic steps are done. Here they already are."""

    def person_steps(self):
        return None

    def walk(self, process, node, v):
        while True:
            node = follow(process, node, v)
            kind = NODES[process][node]
            if kind == "service":
                v.update(self.e.step(process, node, v))
            elif kind == "call":
                process = CALLS[process, node]
                node = START[process]
            elif kind == "end":
                caller = self.e.caller(process, v)
                if not caller:
                    return
                process, node = caller
            elif kind != "gateway":
                return  # waits for a person, an outside event or a date
