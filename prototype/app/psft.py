"""PSFT, simulated: Voucher Build reads the staging message, creates a voucher or refuses it, and the pay cycle pays it.
Everything here stands for the other side. The P2P system sees only the answers of voucher_build() and vouchers()."""

import json
from decimal import Decimal

TABLE = """CREATE TABLE sim_psft_voucher (build_key VARCHAR PRIMARY KEY, business_unit VARCHAR, voucher_id VARCHAR, supplier_id VARCHAR,
           gross DECIMAL(18,2), currency VARCHAR, due_date DATE, paid_on DATE)"""
# Suppliers whose master record in PSFT is incomplete until somebody there completes it. In the prototype this happens after the first refusal.
INCOMPLETE = {"S-ETIQ"}


def voucher_build(db, message, attempt):
    """Returns (voucher number, None) or (None, error). The same key sent twice gives the same voucher."""
    p = json.loads(message)
    h, pay, amount = p["VCHR_HDR_STG"], p["VCHR_PYMNT_STG"], lambda rows, k: sum((Decimal(r[k]) for r in rows), Decimal(0))
    if known := db.val("SELECT voucher_id FROM sim_psft_voucher WHERE build_key = ?", h["VCHR_BLD_KEY"]):
        return known, None
    if not db.one("SELECT 1 FROM ent WHERE psft_business_unit = ?", h["BUSINESS_UNIT"]):
        return None, f"Business unit {h['BUSINESS_UNIT']} does not exist"
    if attempt == 1 and h["VENDOR_ID"] in INCOMPLETE:
        return None, f"Supplier {h['VENDOR_ID']} has no payment address in business unit {h['BUSINESS_UNIT']}"
    if amount(p["VCHR_DIST_STG"], "MONETARY_AMOUNT"):
        return None, "Debit and credit are not equal"
    if pay and amount(pay, "PYMNT_GROSS_AMT") != Decimal(p["p2p"]["payable_amount"]):
        return None, "The payment schedule does not match the amount payable"
    n = (db.val("SELECT COUNT(*) FROM sim_psft_voucher WHERE business_unit = ?", h["BUSINESS_UNIT"]) or 0) + 1
    db.ins(
        "sim_psft_voucher",
        build_key=h["VCHR_BLD_KEY"],
        business_unit=h["BUSINESS_UNIT"],
        voucher_id=f"{n:08d}",
        supplier_id=h["VENDOR_ID"],
        gross=Decimal(h["GROSS_AMT"]),
        currency=h["TXN_CURRENCY_CD"],
        due_date=pay[0]["SCHEDULED_PAY_DT"] if pay else None,
        paid_on=None,
    )
    return f"{n:08d}", None


def vouchers(db, today):
    """What the read-only view of PSFT shows for this source. Vouchers that are due have been paid."""
    db.con.execute("UPDATE sim_psft_voucher SET paid_on = due_date WHERE paid_on IS NULL AND due_date <= ?", [today])
    return db.q("SELECT * FROM sim_psft_voucher ORDER BY build_key")
