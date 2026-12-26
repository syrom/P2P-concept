"""Writes and reads the UBL 2.1 subset used for invoices and credit notes (EN 16931 terms)."""
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal, InvalidOperation

CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
NS = {"b": CBC, "a": CAC}
TYPE_CODE = {"INVOICE": "380", "ADVANCE": "386", "CREDIT_NOTE": "381", "CARD_CHARGE": "380"}
ET.register_namespace("cbc", CBC)
ET.register_namespace("cac", CAC)


def build(inv: dict) -> str:
    credit = inv["doc_type"] == "CREDIT_NOTE"
    root_name = "CreditNote" if credit else "Invoice"
    root = ET.Element(f"{{urn:oasis:names:specification:ubl:schema:xsd:{root_name}-2}}{root_name}")

    def b(parent, tag, text, **attrs):
        e = ET.SubElement(parent, f"{{{CBC}}}{tag}", attrs)
        e.text = str(text)

    def a(parent, *tags):
        for t in tags:
            parent = ET.SubElement(parent, f"{{{CAC}}}{t}")
        return parent
    cur = {"currencyID": inv["currency"]}
    b(root, "ID", inv["number"])
    b(root, "IssueDate", inv["issue_date"])
    b(root, "CreditNoteTypeCode" if credit else "InvoiceTypeCode", TYPE_CODE[inv["doc_type"]])
    b(root, "DocumentCurrencyCode", inv["currency"])
    if inv.get("period"):
        p = a(root, "InvoicePeriod")
        b(p, "StartDate", inv["period"][0])
        b(p, "EndDate", inv["period"][1])
    if inv.get("order_ref"):
        b(a(root, "OrderReference"), "ID", inv["order_ref"])
    if inv.get("corrects"):
        b(a(root, "BillingReference", "InvoiceDocumentReference"), "ID", inv["corrects"])
    if inv.get("contract_ref"):
        b(a(root, "ContractDocumentReference"), "ID", inv["contract_ref"])
    party = a(root, "AccountingSupplierParty", "Party")
    b(a(party, "PartyTaxScheme"), "CompanyID", inv["supplier_tax_id"] or "")
    b(a(party, "PartyLegalEntity"), "RegistrationName", inv["supplier_name"])
    b(a(root, "AccountingCustomerParty", "Party", "PartyIdentification"), "ID", inv["ent_code"])
    if inv.get("iban"):
        b(a(root, "PaymentMeans", "PayeeFinancialAccount"), "ID", inv["iban"])
    b(a(root, "TaxTotal"), "TaxAmount", inv["tax"], **cur)
    total = a(root, "LegalMonetaryTotal")
    b(total, "TaxExclusiveAmount", inv["net"], **cur)
    b(total, "TaxInclusiveAmount", inv["net"] + inv["tax"], **cur)
    b(total, "PayableAmount", inv["net"] + inv["tax"], **cur)
    for i, l in enumerate(inv["lines"], 1):
        line = a(root, "CreditNoteLine" if credit else "InvoiceLine")
        b(line, "ID", i)
        b(line, "CreditedQuantity" if credit else "InvoicedQuantity", l["qty"], unitCode="C62")
        b(line, "LineExtensionAmount", l["net"], **cur)
        if l.get("po_line_no"):
            b(a(line, "OrderLineReference"), "LineID", l["po_line_no"])
        item = a(line, "Item")
        b(item, "Name", l["description"])
        b(a(item, "ClassifiedTaxCategory"), "Percent", l["rate"])
        b(a(line, "Price"), "PriceAmount", l["unit_price"], **cur)
    ET.indent(root)
    return ET.tostring(root, encoding="unicode")


def parse(xml: str) -> dict:
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise ValueError("XML with a DOCTYPE is not accepted")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError(f"The file is not valid XML: {e}") from e
    kind = root.tag.split("}")[-1]
    if kind not in ("Invoice", "CreditNote"):
        raise ValueError("The file is not a UBL invoice or credit note")

    def t(path, node=root, default=None):
        e = node.find(path, NS)
        return e.text.strip() if e is not None and e.text else default
    try:
        code = t("b:InvoiceTypeCode", default="381")
        lines = [dict(qty=Decimal(t("b:InvoicedQuantity", l) or t("b:CreditedQuantity", l, "1")), net=Decimal(t("b:LineExtensionAmount", l)),
                      unit_price=Decimal(t("a:Price/b:PriceAmount", l, "0")), description=t("a:Item/b:Name", l, "Line"),
                      rate=Decimal(t("a:Item/a:ClassifiedTaxCategory/b:Percent", l, "0")), po_line_no=int(t("a:OrderLineReference/b:LineID", l, "0")) or None)
                 for l in root.findall("a:InvoiceLine", NS) + root.findall("a:CreditNoteLine", NS)]
        if not lines:
            raise ValueError("The invoice has no lines")
        period = tuple(date.fromisoformat(x) for x in (t("a:InvoicePeriod/b:StartDate"), t("a:InvoicePeriod/b:EndDate")) if x)
        return dict(
            period=period if len(period) == 2 else None,
            doc_type="CREDIT_NOTE" if kind == "CreditNote" else "ADVANCE" if code == "386" else "INVOICE",
            number=t("b:ID"), issue_date=date.fromisoformat(t("b:IssueDate")), currency=t("b:DocumentCurrencyCode"), order_ref=t("a:OrderReference/b:ID"),
            corrects=t("a:BillingReference/a:InvoiceDocumentReference/b:ID"), contract_ref=t("a:ContractDocumentReference/b:ID"),
            supplier_tax_id=t("a:AccountingSupplierParty/a:Party/a:PartyTaxScheme/b:CompanyID"),
            supplier_name=t("a:AccountingSupplierParty/a:Party/a:PartyLegalEntity/b:RegistrationName"),
            ent_code=t("a:AccountingCustomerParty/a:Party/a:PartyIdentification/b:ID"), iban=t("a:PaymentMeans/a:PayeeFinancialAccount/b:ID"),
            tax=sum((Decimal(e.text) for e in root.findall("a:TaxTotal/b:TaxAmount", NS)[:1]), Decimal(0)),
            net=Decimal(t("a:LegalMonetaryTotal/b:TaxExclusiveAmount")), lines=lines)
    except (TypeError, InvalidOperation) as e:
        raise ValueError("A mandatory invoice field is missing or not a number") from e
