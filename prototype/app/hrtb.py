"""Takes people from HRTB, including the pseudonym under which the event log knows them. HRTB alone creates it."""

from .errors import Invalid


def take_people(db, people):
    """Adds or updates people. Nothing is taken when one pseudonym is missing, changed or used for somebody else."""
    known = {r["person_id"]: r["log_id"] for r in db.q("SELECT person_id, log_id FROM person")}
    owner = {log_id: pid for pid, log_id in known.items()}
    for p in people:
        pid, log_id = p["person_id"], p.get("log_id") or ""
        if not log_id or log_id != "".join(log_id.split()):
            raise Invalid(f"HRTB delivers no usable pseudonym for {pid}")
        if known.get(pid, log_id) != log_id:
            raise Invalid(f"HRTB delivers another pseudonym for {pid}. It must never change, because the event log refers to it")
        if owner.setdefault(log_id, pid) != pid:
            raise Invalid(f"HRTB delivers the pseudonym of {pid} for two people")
    for p in people:
        if p["person_id"] in known:
            db.upd("person", dict(person_id=p["person_id"]), **{k: v for k, v in p.items() if k not in ("person_id", "log_id")})
        else:
            db.ins("person", **p)
