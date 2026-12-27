"""Reads and writes structured invoices: UBL 2.1, UN/CEFACT CII and PDFs with embedded XML (Factur-X, ZUGFeRD). Terms follow EN 16931.

Both XML languages end up in the same dictionary, so nothing behind this module depends on the format.
"""

import io
import re
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal, InvalidOperation

from pypdf import PdfReader, PdfWriter, apply_configuration
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, create_string_object

D0, CENT = Decimal(0), Decimal("0.01")
MAX_XML = 5_000_000
NS = dict(
    inv="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    cn="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2",
    cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
)
for _p, _u in NS.items():
    if _p not in ("inv", "cn"):
        ET.register_namespace(_p, _u)
XRECHNUNG = "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
CORE = "urn:cen.eu:en16931:2017"
EMBEDDED = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml")
TYPE_CODE = {"INVOICE": "380", "ADVANCE": "386", "CREDIT_NOTE": "381", "CARD_CHARGE": "380"}
CREDIT_CODES = {"81", "83", "381", "396", "420", "458", "502", "503", "532"}
SELF_BILLED = {"261", "389", "500", "501", "527"}
FORMATS = ("UBL", "CII", "HYBRID_PDF")


# ---- reading -----------------------------------------------------------------
class Paths:
    """Where each invoice term stands. Lines, parties and allowances have paths below their own element."""

    UBL = dict(
        profile="CustomizationID",
        number="ID",
        code="InvoiceTypeCode|CreditNoteTypeCode",
        issued="IssueDate",
        tax_point="TaxPointDate",
        delivered="Delivery/ActualDeliveryDate",
        currency="DocumentCurrencyCode",
        start="InvoicePeriod/StartDate",
        end="InvoicePeriod/EndDate",
        order="OrderReference/ID",
        contract="ContractDocumentReference/ID",
        corrects="BillingReference/InvoiceDocumentReference/ID",
        reference="BuyerReference",
        seller="AccountingSupplierParty/Party",
        buyer="AccountingCustomerParty/Party",
        name="PartyLegalEntity/RegistrationName|PartyName/Name",
        party_id="PartyIdentification/ID",
        tax_reg="PartyTaxScheme",
        tax_reg_id="CompanyID",
        iban="PaymentMeans/PayeeFinancialAccount/ID",
        tax="TaxTotal/TaxAmount",
        net="LegalMonetaryTotal/TaxExclusiveAmount",
        gross="LegalMonetaryTotal/TaxInclusiveAmount",
        due="LegalMonetaryTotal/PayableAmount",
        rates="TaxTotal/TaxSubtotal",
        rate_base="TaxableAmount",
        rate_tax="TaxAmount",
        rate_pct="TaxCategory/Percent",
        lines="InvoiceLine|CreditNoteLine",
        qty="InvoicedQuantity|CreditedQuantity",
        line_net="LineExtensionAmount",
        price="Price/PriceAmount",
        per="Price/BaseQuantity",
        text="Item/Name",
        pct="Item/ClassifiedTaxCategory/Percent",
        cat="Item/ClassifiedTaxCategory/ID",
        po_line="OrderLineReference/LineID",
        line_start="InvoicePeriod/StartDate",
        line_end="InvoicePeriod/EndDate",
        line_extra="AllowanceCharge",
        extra="AllowanceCharge",
        charge="ChargeIndicator",
        extra_amount="Amount",
        extra_text="AllowanceChargeReason",
        extra_pct="TaxCategory/Percent",
        freight=None,
    )
    _A, _S, _T = (
        "SupplyChainTradeTransaction/ApplicableHeaderTradeAgreement/",
        "SupplyChainTradeTransaction/ApplicableHeaderTradeSettlement/",
        "/DateTimeString",
    )
    _SUM, _LS = _S + "SpecifiedTradeSettlementHeaderMonetarySummation/", "SpecifiedLineTradeSettlement/"
    CII = dict(
        profile="ExchangedDocumentContext/GuidelineSpecifiedDocumentContextParameter/ID",
        number="ExchangedDocument/ID",
        code="ExchangedDocument/TypeCode",
        issued="ExchangedDocument/IssueDateTime" + _T,
        tax_point=_S + "ApplicableTradeTax/TaxPointDate/DateString",
        delivered="SupplyChainTradeTransaction/ApplicableHeaderTradeDelivery/ActualDeliverySupplyChainEvent/OccurrenceDateTime" + _T,
        currency=_S + "InvoiceCurrencyCode",
        start=_S + "BillingSpecifiedPeriod/StartDateTime" + _T,
        end=_S + "BillingSpecifiedPeriod/EndDateTime" + _T,
        order=_A + "BuyerOrderReferencedDocument/IssuerAssignedID",
        contract=_A + "ContractReferencedDocument/IssuerAssignedID",
        corrects=_S + "InvoiceReferencedDocument/IssuerAssignedID",
        reference=_A + "BuyerReference",
        seller=_A + "SellerTradeParty",
        buyer=_A + "BuyerTradeParty",
        name="Name",
        party_id="ID|GlobalID",
        tax_reg="SpecifiedTaxRegistration",
        tax_reg_id="ID",
        iban=_S + "SpecifiedTradeSettlementPaymentMeans/PayeePartyCreditorFinancialAccount/IBANID",
        tax=_SUM + "TaxTotalAmount",
        net=_SUM + "TaxBasisTotalAmount",
        gross=_SUM + "GrandTotalAmount",
        due=_SUM + "DuePayableAmount",
        rates=_S + "ApplicableTradeTax",
        rate_base="BasisAmount",
        rate_tax="CalculatedAmount",
        rate_pct="RateApplicablePercent",
        lines="SupplyChainTradeTransaction/IncludedSupplyChainTradeLineItem",
        qty="SpecifiedLineTradeDelivery/BilledQuantity",
        line_net=_LS + "SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount",
        price="SpecifiedLineTradeAgreement/NetPriceProductTradePrice/ChargeAmount",
        per="SpecifiedLineTradeAgreement/NetPriceProductTradePrice/BasisQuantity",
        text="SpecifiedTradeProduct/Name",
        pct=_LS + "ApplicableTradeTax/RateApplicablePercent",
        cat=_LS + "ApplicableTradeTax/CategoryCode",
        po_line="SpecifiedLineTradeAgreement/BuyerOrderReferencedDocument/LineID",
        line_start=_LS + "BillingSpecifiedPeriod/StartDateTime" + _T,
        line_end=_LS + "BillingSpecifiedPeriod/EndDateTime" + _T,
        line_extra=_LS + "SpecifiedTradeAllowanceCharge",
        extra=_S + "SpecifiedTradeAllowanceCharge",
        charge="ChargeIndicator/Indicator",
        extra_amount="ActualAmount",
        extra_text="Reason",
        extra_pct="CategoryTradeTax/RateApplicablePercent",
        freight=_S + "SpecifiedLogisticsServiceCharge",
    )


def attached(raw: bytes) -> list:
    """The invoice files inside a PDF."""
    try:
        with apply_configuration(zlib_maximum_output_length=MAX_XML):  # a small PDF must not unpack to a huge file
            pdf = PdfReader(io.BytesIO(raw))
            if pdf.is_encrypted:
                raise ValueError("The PDF is protected by a password")
            return [a.content for a in pdf.attachment_list if a.name.lower() in EMBEDDED]
    except ValueError:
        raise
    except Exception as e:  # pypdf raises many types on damaged files
        raise ValueError("The PDF is damaged") from e


def has_data(raw: bytes) -> bool:
    return bool(attached(raw))


def embedded_xml(raw: bytes) -> bytes:
    """The XML inside a PDF. It is the invoice in the legal sense, the page is only a picture of it."""
    found = attached(raw)
    if not found:
        raise ValueError("This PDF contains no structured invoice. Ask the supplier for an e-invoice")
    if len(found) > 1:
        raise ValueError("This PDF contains more than one structured invoice")
    return found[0]


def decode(raw: bytes) -> str:
    if len(raw) > MAX_XML:
        raise ValueError("The invoice data is larger than 5 MB")
    head = re.match(rb"""(?:\xef\xbb\xbf)?\s*<\?xml[^>]*?encoding=["']([\w.-]+)["']""", raw)
    name = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else head[1].decode().lower() if head else "utf-8"
    if name not in ("utf-8", "utf-16", "us-ascii", "iso-8859-1", "iso-8859-15", "windows-1252"):
        raise ValueError(f"The character set {name} is not accepted")
    try:
        text = raw.decode("utf-8-sig" if name == "utf-8" else name)
    except UnicodeDecodeError as e:
        raise ValueError("The file is not readable text. Send XML or a PDF with embedded XML") from e
    return text


class NoDoctype(ET.TreeBuilder):
    """The parser itself reports a DOCTYPE, before any entity in it is read."""

    def doctype(self, name, pubid, system):
        raise ValueError("XML with a DOCTYPE is not accepted")


def profile_name(uri: str) -> str:
    """Readable name of the rule set the sender claims to follow."""
    u = uri.lower()
    if m := re.search(r"xrechnung_(\d\.\d)", u):
        return "XRechnung " + m[1] + (" Extension" if "extension" in u else "")
    if "peppol" in u:
        return "Peppol BIS Billing 3.0"
    for key, name in (("minimum", "MINIMUM"), ("basicwl", "BASIC WL"), ("extended", "EXTENDED"), ("basic", "BASIC")):
        if key in u:
            return name
    return "EN 16931" if "en16931" in u else "Not stated"


def number(s) -> Decimal:
    v = Decimal(s)
    if not v.is_finite() or abs(v) >= Decimal(10) ** 15:
        raise InvalidOperation
    return v


def a_day(s):
    return date.fromisoformat(s[:10]) if s else None


def read(raw: bytes) -> dict:
    """The invoice as a dictionary with positive amounts. Raises ValueError with a text for the sender."""
    pdf = raw.lstrip()[:5] == b"%PDF-"
    try:
        root = ET.fromstring(decode(embedded_xml(raw) if pdf else raw), ET.XMLParser(target=NoDoctype()))  # noqa: S314  refuses a DOCTYPE, so no entities
    except ET.ParseError as err:
        raise ValueError(f"The file is not valid XML: {err}") from err
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    if root.tag == "CrossIndustryDocument":
        raise ValueError("ZUGFeRD 1.0 does not meet the European standard EN 16931. Ask for version 2 or later")
    if root.tag not in ("Invoice", "CreditNote", "CrossIndustryInvoice"):
        raise ValueError("The file is not an invoice in UBL or CII format")
    p = Paths.CII if root.tag == "CrossIndustryInvoice" else Paths.UBL

    def every(key, node=root):
        return [e for path in p[key].split("|") for e in node.findall(path)] if p[key] else []

    def t(key, node=root, default=None):
        return next((e.text.strip() for e in every(key, node) if e.text and e.text.strip()), default)

    def in_currency(key):  # a second amount may be given in the currency of the tax return
        es = every(key)
        return number(next((e for e in es if e.get("currencyID") in (None, t("currency"))), es[0]).text) if es else D0

    def tax_id(node):
        ids = (
            [
                (t("tax_reg_id", r), r.findtext("TaxScheme/ID") or (r.find("ID").get("schemeID") if r.find("ID") is not None else ""))
                for r in every("tax_reg", node)
            ]
            if node is not None
            else []
        )
        ids = [(re.sub(r"\s", "", i), s) for i, s in ids if i]
        return next((i for i, s in ids if s in ("VAT", "VA")), ids[0][0] if ids else None)

    profile = profile_name(t("profile", default=""))
    if profile in ("MINIMUM", "BASIC WL"):
        raise ValueError(f"The profile {profile} has no invoice lines and is not a complete e-invoice. Ask for profile BASIC or higher")
    try:
        lines, periods = [], []
        for l in every("lines"):
            if l.findtext("AssociatedDocumentLineDocument/LineStatusReasonCode") in ("GROUP", "INFORMATION"):
                continue  # headings and explanations of the EXTENDED profile carry no amount of their own
            qty, net, ref = number(t("qty", l, "1")), number(t("line_net", l)), t("po_line", l, "")
            reduced = bool(every("line_extra", l)) and qty
            price = net / qty if reduced else number(t("price", l, "0")) / (number(t("per", l, "1")) or 1)
            periods += [(a_day(t("line_start", l)), a_day(t("line_end", l)))]
            lines.append(
                dict(
                    qty=qty,
                    net=net,
                    unit_price=price,
                    description=t("text", l, "Line"),
                    rate=number(t("pct", l, "0")),
                    category=t("cat", l),
                    po_line_no=int(ref) if re.fullmatch(r"\d{1,6}", ref) else None,
                    extra=False,
                )
            )
        if not lines:
            raise ValueError("The invoice has no lines")
        for x in every("extra"):
            up = t("charge", x, "").lower() in ("true", "1")
            amount = number(t("extra_amount", x)) * (1 if up else -1)
            lines.append(
                dict(
                    qty=Decimal(1 if up else -1),
                    net=amount,
                    unit_price=abs(amount),
                    description=("Charge: " if up else "Allowance: ") + t("extra_text", x, "no reason given"),
                    rate=number(t("extra_pct", x, "0")),
                    category=None,
                    po_line_no=None,
                    extra=True,
                )
            )
        for x in every("freight"):
            amount = number(x.findtext("AppliedAmount"))
            lines.append(
                dict(
                    qty=Decimal(1),
                    net=amount,
                    unit_price=amount,
                    description="Charge: " + (x.findtext("Description") or "freight"),
                    rate=number(x.findtext("AppliedTradeTax/RateApplicablePercent") or "0"),
                    category=None,
                    po_line_no=None,
                    extra=True,
                )
            )
        start, end = a_day(t("start")), a_day(t("end"))
        if not (start and end) and all(a and b for a, b in periods):
            start, end = min(a for a, _ in periods), max(b for _, b in periods)
        code = t("code", default="381" if root.tag == "CreditNote" else "380")
        d = dict(
            format="HYBRID_PDF" if pdf else "CII" if p is Paths.CII else "UBL",
            profile=profile,
            period=(start, end) if start and end else None,
            type_code=code,
            number=t("number"),
            issue_date=a_day(t("issued")),
            tax_point=a_day(t("tax_point") or t("delivered")),
            currency=t("currency"),
            order_ref=t("order"),
            contract_ref=t("contract"),
            corrects=t("corrects"),
            supplier_tax_id=tax_id(next(iter(every("seller")), None)),
            supplier_name=t("name", every("seller")[0]),
            buyer_tax_id=tax_id(next(iter(every("buyer")), None)),
            buyer_name=t("name", every("buyer")[0]),
            ent_code=t("party_id", every("buyer")[0]) or t("reference"),
            ibans=[re.sub(r"\s", "", e.text) for e in every("iban") if e.text],
            tax=in_currency("tax"),
            net=number(t("net")),
            lines=lines,
        )
        d["gross"], d["due"] = number(t("gross", default=str(d["net"] + d["tax"]))), number(t("due", default=str(d["net"] + d["tax"])))
        rates = [
            (number(t("rate_pct", r, "0")), number(t("rate_base", r, "0")), number(t("rate_tax", r, "0")))
            for r in every("rates")
            if (r.find(p["rate_tax"]).get("currencyID") or d["currency"]) == d["currency"]
        ]
    except (TypeError, AttributeError, IndexError, InvalidOperation) as e:
        raise ValueError("A mandatory invoice field is missing or not a number") from e
    if not (d["number"] and d["issue_date"] and re.fullmatch("[A-Z]{3}", d["currency"] or "")):
        raise ValueError("Number, date or currency of the invoice is missing")
    if code in SELF_BILLED:
        raise ValueError("Self-billed invoices are not received here. The buyer writes them")
    check_sums(d, rates)
    return as_document(d, root.tag == "CreditNote" or code in CREDIT_CODES)


def check_sums(d, rates):
    """The arithmetic rules of EN 16931. An invoice that does not add up goes back to the supplier."""

    def same(a, b, what, tolerance=CENT):
        if abs(a - b) > tolerance:
            raise ValueError(f"The invoice does not add up: {what} give {a:.2f}, stated are {b:.2f}")

    same(sum(l["net"] for l in d["lines"]), d["net"], "lines, allowances and charges")
    same(sum(l["net"] for l in d["lines"]) + d["tax"], d["gross"], "lines and tax")
    same(d["net"] + d["tax"], d["gross"], "net amount and tax")  # one cent is allowed, the posting books it as rounding
    if rates:
        same(sum(r[2] for r in rates), d["tax"], "tax amounts per rate")
        same(sum(r[1] for r in rates), d["net"], "net amounts per rate")
        for pct in {r[0] for r in rates}:
            base = sum(r[1] for r in rates if r[0] == pct)
            same(sum(l["net"] for l in d["lines"] if l["rate"] == pct), base, f"lines with {pct.normalize():f} % tax")
            same(
                base * pct / 100,
                sum(r[2] for r in rates if r[0] == pct),
                f"net amounts at {pct.normalize():f} %",
                max(CENT, CENT * len(d["lines"])),
            )


def as_document(d, credit):
    if credit and d["net"] < 0:
        raise ValueError("A credit note with a negative amount is unclear. Ask the supplier for a correct document")
    if d["net"] < 0:  # an invoice or corrected invoice with a negative total gives money back
        credit = True
        for k in ("net", "tax", "gross", "due"):
            d[k] = -d[k]
        for l in d["lines"]:
            l["net"], l["qty"] = -l["net"], -l["qty"]
    d["doc_type"] = "CREDIT_NOTE" if credit else "ADVANCE" if d["type_code"] == "386" else "INVOICE"
    return d


# ---- writing: only for the simulated suppliers ---------------------------------
PLACE = {
    "FR": ("59000", "Lille", "+33 3 00 00 00 00"),
    "DE": ("40210", "Düsseldorf", "+49 211 000000"),
    "ES": ("41001", "Sevilla", "+34 950 000 000"),
    "CA": ("H2X 1Y4", "Montréal", "+1 514 555 0100"),
    "US": ("75201", "Dallas", "+1 214 555 0100"),
    "SG": ("018956", "Singapore", "+65 6000 0000"),
    "GB": ("EC1A 1BB", "London", "+44 20 7946 0000"),
}
EXEMPT = {"AE": "Reverse charge", "K": "Intra-Community supply", "G": "Export outside the EU", "E": "Exempt from tax"}


def node(tag, *children, **attrs):
    """An element, or None when it would be empty."""
    children = [c for c in children if c is not None and c != ""]
    if not children:
        return None
    prefix, name = tag.split(":")
    e = ET.Element(f"{{{NS[prefix]}}}{name}", attrs)
    for c in children:
        if isinstance(c, ET.Element):
            e.append(c)
        else:
            e.text = str(c)
    return e


def two(x):
    return f"{x:.2f}"


def by_rate(d):
    """Net and tax per rate and category. The last group takes the rounding cents."""
    groups = {}
    for l in d["lines"]:
        k = (l["rate"], l.get("category") or "S")
        groups[k] = groups.get(k, D0) + l["net"]
    out = [[*k, base, (base * k[0] / 100).quantize(CENT)] for k, base in groups.items()]
    out[-1][3] += d["tax"] - sum(g[3] for g in out)
    return out


def write(d: dict, fmt="UBL") -> bytes:
    """The document a supplier would send. Factur-X and ZUGFeRD are the same format under two names."""
    if fmt == "HYBRID_PDF":
        return hybrid(d, write_cii(d, CORE))
    root = write_cii(d, XRECHNUNG) if fmt == "CII" else write_ubl(d)
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def country(d, who):
    return ((d["supplier_tax_id"] if who == "supplier" else d.get("buyer_tax_id")) or "FR")[:2]


def write_ubl(d):
    credit = d["doc_type"] == "CREDIT_NOTE"
    cur = {"currencyID": d["currency"]}

    def party(who, name, tax, ident):
        code, city, phone = PLACE[country(d, who)]
        return node(
            "cac:Party",
            node("cbc:EndpointID", f"invoices@{who}.example", schemeID="EM"),
            node("cac:PartyIdentification", node("cbc:ID", ident)),
            node(
                "cac:PostalAddress",
                node("cbc:StreetName", "1 Example Street"),
                node("cbc:CityName", city),
                node("cbc:PostalZone", code),
                node("cac:Country", node("cbc:IdentificationCode", country(d, who))),
            ),
            node("cac:PartyTaxScheme", node("cbc:CompanyID", tax), node("cac:TaxScheme", node("cbc:ID", "VAT"))) if tax else None,
            node("cac:PartyLegalEntity", node("cbc:RegistrationName", name)),
            node(
                "cac:Contact",
                node("cbc:Name", "Accounts receivable"),
                node("cbc:Telephone", phone),
                node("cbc:ElectronicMail", f"invoices@{who}.example"),
            )
            if who == "supplier"
            else None,
        )

    def tax_cat(tag, rate, cat, reason=False):
        return node(
            "cac:" + tag,
            node("cbc:ID", cat),
            node("cbc:Percent", rate),
            node("cbc:TaxExemptionReason", EXEMPT.get(cat)) if reason else None,
            node("cac:TaxScheme", node("cbc:ID", "VAT")),
        )

    lines = [
        node(
            "cac:CreditNoteLine" if credit else "cac:InvoiceLine",
            node("cbc:ID", n),
            node("cbc:CreditedQuantity" if credit else "cbc:InvoicedQuantity", l["qty"], unitCode="C62"),
            node("cbc:LineExtensionAmount", two(l["net"]), **cur),
            node("cac:OrderLineReference", node("cbc:LineID", l.get("po_line_no"))),
            node("cac:Item", node("cbc:Name", l["description"]), tax_cat("ClassifiedTaxCategory", l["rate"], l.get("category") or "S")),
            node("cac:Price", node("cbc:PriceAmount", l["unit_price"], **cur)),
        )
        for n, l in enumerate(d["lines"], 1)
    ]
    return node(
        "cn:CreditNote" if credit else "inv:Invoice",
        node("cbc:CustomizationID", CORE),
        node("cbc:ProfileID", "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"),
        node("cbc:ID", d["number"]),
        node("cbc:IssueDate", d["issue_date"]),
        node("cbc:CreditNoteTypeCode" if credit else "cbc:InvoiceTypeCode", TYPE_CODE[d["doc_type"]]),
        node("cbc:DocumentCurrencyCode", d["currency"]),
        node("cbc:BuyerReference", d["ent_code"]),
        node("cac:InvoicePeriod", node("cbc:StartDate", d["period"][0]), node("cbc:EndDate", d["period"][1])) if d.get("period") else None,
        node("cac:OrderReference", node("cbc:ID", d.get("order_ref"))),
        node("cac:BillingReference", node("cac:InvoiceDocumentReference", node("cbc:ID", d.get("corrects")))),
        node("cac:ContractDocumentReference", node("cbc:ID", d.get("contract_ref"))),
        node("cac:AccountingSupplierParty", party("supplier", d["supplier_name"], d["supplier_tax_id"], None)),
        node("cac:AccountingCustomerParty", party("buyer", d["buyer_name"], d.get("buyer_tax_id"), d["ent_code"])),
        node("cac:Delivery", node("cbc:ActualDeliveryDate", d["issue_date"])),
        *[
            node("cac:PaymentMeans", node("cbc:PaymentMeansCode", "30"), node("cac:PayeeFinancialAccount", node("cbc:ID", i)))
            for i in d["ibans"]
        ],
        node("cac:PaymentTerms", node("cbc:Note", "As agreed")),
        node(
            "cac:TaxTotal",
            node("cbc:TaxAmount", two(d["tax"]), **cur),
            *[
                node(
                    "cac:TaxSubtotal",
                    node("cbc:TaxableAmount", two(base), **cur),
                    node("cbc:TaxAmount", two(tax), **cur),
                    tax_cat("TaxCategory", rate, cat, True),
                )
                for rate, cat, base, tax in by_rate(d)
            ],
        ),
        node(
            "cac:LegalMonetaryTotal",
            *[
                node("cbc:" + k, two(v), **cur)
                for k, v in (
                    ("LineExtensionAmount", d["net"]),
                    ("TaxExclusiveAmount", d["net"]),
                    ("TaxInclusiveAmount", d["net"] + d["tax"]),
                    ("PayableAmount", d["net"] + d["tax"]),
                )
            ],
        ),
        *lines,
    )


def write_cii(d, guideline):
    def when(tag, v):
        return node("ram:" + tag, node("udt:DateTimeString", f"{v:%Y%m%d}", format="102"))

    def party(tag, who, name, tax, ident):
        code, city, phone = PLACE[country(d, who)]
        mail = node("ram:URIID", f"invoices@{who}.example", schemeID="EM")
        return node(
            "ram:" + tag,
            node("ram:ID", ident),
            node("ram:Name", name),
            node(
                "ram:DefinedTradeContact",
                node("ram:PersonName", "Accounts receivable"),
                node("ram:TelephoneUniversalCommunication", node("ram:CompleteNumber", phone)),
                node("ram:EmailURIUniversalCommunication", node("ram:URIID", f"invoices@{who}.example")),
            )
            if who == "supplier"
            else None,
            node(
                "ram:PostalTradeAddress",
                node("ram:PostcodeCode", code),
                node("ram:LineOne", "1 Example Street"),
                node("ram:CityName", city),
                node("ram:CountryID", country(d, who)),
            ),
            node("ram:URIUniversalCommunication", mail),
            node("ram:SpecifiedTaxRegistration", node("ram:ID", tax, schemeID="VA")),
        )

    def period():
        return (
            node("ram:BillingSpecifiedPeriod", when("StartDateTime", d["period"][0]), when("EndDateTime", d["period"][1]))
            if d.get("period")
            else None
        )

    lines = [
        node(
            "ram:IncludedSupplyChainTradeLineItem",
            node("ram:AssociatedDocumentLineDocument", node("ram:LineID", n)),
            node("ram:SpecifiedTradeProduct", node("ram:Name", l["description"])),
            node(
                "ram:SpecifiedLineTradeAgreement",
                node("ram:BuyerOrderReferencedDocument", node("ram:LineID", l.get("po_line_no"))),
                node("ram:NetPriceProductTradePrice", node("ram:ChargeAmount", l["unit_price"])),
            ),
            node("ram:SpecifiedLineTradeDelivery", node("ram:BilledQuantity", l["qty"], unitCode="C62")),
            node(
                "ram:SpecifiedLineTradeSettlement",
                node(
                    "ram:ApplicableTradeTax",
                    node("ram:TypeCode", "VAT"),
                    node("ram:CategoryCode", l.get("category") or "S"),
                    node("ram:RateApplicablePercent", l["rate"]),
                ),
                node("ram:SpecifiedTradeSettlementLineMonetarySummation", node("ram:LineTotalAmount", two(l["net"]))),
            ),
        )
        for n, l in enumerate(d["lines"], 1)
    ]
    settlement = node(
        "ram:ApplicableHeaderTradeSettlement",
        node("ram:InvoiceCurrencyCode", d["currency"]),
        *[
            node(
                "ram:SpecifiedTradeSettlementPaymentMeans",
                node("ram:TypeCode", "30"),
                node("ram:PayeePartyCreditorFinancialAccount", node("ram:IBANID", i)),
            )
            for i in d["ibans"]
        ],
        *[
            node(
                "ram:ApplicableTradeTax",
                node("ram:CalculatedAmount", two(tax)),
                node("ram:TypeCode", "VAT"),
                node("ram:ExemptionReason", EXEMPT.get(cat)),
                node("ram:BasisAmount", two(base)),
                node("ram:CategoryCode", cat),
                node("ram:RateApplicablePercent", rate),
            )
            for rate, cat, base, tax in by_rate(d)
        ],
        period(),
        node("ram:SpecifiedTradePaymentTerms", node("ram:Description", "As agreed")),
        node(
            "ram:SpecifiedTradeSettlementHeaderMonetarySummation",
            node("ram:LineTotalAmount", two(d["net"])),
            node("ram:TaxBasisTotalAmount", two(d["net"])),
            node("ram:TaxTotalAmount", two(d["tax"]), currencyID=d["currency"]),
            node("ram:GrandTotalAmount", two(d["net"] + d["tax"])),
            node("ram:DuePayableAmount", two(d["net"] + d["tax"])),
        ),
        node("ram:InvoiceReferencedDocument", node("ram:IssuerAssignedID", d.get("corrects"))),
    )
    delivery = node(
        "ram:ApplicableHeaderTradeDelivery", node("ram:ActualDeliverySupplyChainEvent", when("OccurrenceDateTime", d["issue_date"]))
    )
    return node(
        "rsm:CrossIndustryInvoice",
        node(
            "rsm:ExchangedDocumentContext",
            node("ram:BusinessProcessSpecifiedDocumentContextParameter", node("ram:ID", "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0")),
            node("ram:GuidelineSpecifiedDocumentContextParameter", node("ram:ID", guideline)),
        ),
        node(
            "rsm:ExchangedDocument",
            node("ram:ID", d["number"]),
            node("ram:TypeCode", TYPE_CODE[d["doc_type"]]),
            when("IssueDateTime", d["issue_date"]),
        ),
        node(
            "rsm:SupplyChainTradeTransaction",
            *lines,
            node(
                "ram:ApplicableHeaderTradeAgreement",
                node("ram:BuyerReference", d["ent_code"]),
                party("SellerTradeParty", "supplier", d["supplier_name"], d["supplier_tax_id"], None),
                party("BuyerTradeParty", "buyer", d["buyer_name"], d.get("buyer_tax_id"), d["ent_code"]),
                node("ram:BuyerOrderReferencedDocument", node("ram:IssuerAssignedID", d.get("order_ref"))),
                node("ram:ContractReferencedDocument", node("ram:IssuerAssignedID", d.get("contract_ref"))),
            ),
            delivery,
            settlement,
        ),
    )


XMP = """<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" xmlns:fx="urn:factur-x:pdfa:CrossIndustryDocument:invoice:1p0#">
<fx:DocumentType>INVOICE</fx:DocumentType><fx:DocumentFileName>factur-x.xml</fx:DocumentFileName><fx:Version>1.0</fx:Version><fx:ConformanceLevel>EN 16931</fx:ConformanceLevel></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="r"?>"""


def hybrid(d, root) -> bytes:
    """One readable page plus the CII file. It lacks embedded fonts and colour profile, so it is not a full PDF/A-3."""
    ET.indent(root)
    title = {"CREDIT_NOTE": "Credit note", "ADVANCE": "Advance invoice"}.get(d["doc_type"], "Invoice")
    rows = [
        (18, 50, f"{title} {d['number']}"),
        (10, 50, f"{d['supplier_name']}   {d['supplier_tax_id']}"),
        (10, 50, f"To {d['buyer_name']}   {d.get('buyer_tax_id') or ''}"),
        (10, 50, f"Date {d['issue_date']}   Order or contract {d.get('order_ref') or d.get('contract_ref') or 'none'}"),
        (10, 50, ""),
    ]
    rows += [
        (9, 50, f"{l['qty'].normalize():f} x {l['description'][:70]}   {l['net']:.2f} {d['currency']}   tax {l['rate'].normalize():f} %")
        for l in d["lines"][:35]
    ]
    rows += [
        (10, 50, ""),
        (10, 50, f"Net {d['net']:.2f}   Tax {d['tax']:.2f}   Total {d['net'] + d['tax']:.2f} {d['currency']}"),
        *[(10, 50, f"IBAN {i}") for i in d["ibans"]],
    ]
    ops, y = [], 780
    for size, x, text in rows:
        safe = re.sub(r"([\\()])", r"\\\1", text)
        ops.append(f"BT /F1 {size} Tf {x} {y} Td ({safe}) Tj ET")
        y -= size + 8
    w = PdfWriter()
    page = w.add_blank_page(595, 842)
    stream = DecodedStreamObject()
    stream.set_data("\n".join(ops).encode("cp1252", "replace"))
    name = NameObject
    font = DictionaryObject(
        {
            name("/Type"): name("/Font"),
            name("/Subtype"): name("/Type1"),
            name("/BaseFont"): name("/Helvetica"),
            name("/Encoding"): name("/WinAnsiEncoding"),
        }
    )
    page[name("/Contents")] = w._add_object(stream)
    page[name("/Resources")] = DictionaryObject({name("/Font"): DictionaryObject({name("/F1"): w._add_object(font)})})
    file = w.add_attachment("factur-x.xml", ET.tostring(root, encoding="utf-8", xml_declaration=True))
    file.pdf_object[name("/AFRelationship")] = name("/Alternative")
    file.pdf_object[name("/Desc")] = create_string_object("Invoice data")
    w._root_object[name("/AF")] = ArrayObject([file.pdf_object.indirect_reference])
    meta = DecodedStreamObject()
    meta.set_data(XMP.encode())
    meta.update({name("/Type"): name("/Metadata"), name("/Subtype"): name("/XML")})
    w._root_object[name("/Metadata")] = w._add_object(meta)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()
