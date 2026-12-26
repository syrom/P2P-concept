"""Invoice pages of the simulated suppliers: a PDF with text only, or the same page as a crooked, noisy scan."""

import io
import random
import re
import time
from decimal import Decimal

import pypdfium2 as pdfium
from PIL import Image, ImageOps
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

FR = dict(
    INVOICE="Facture",
    ADVANCE="Facture d'acompte",
    CREDIT_NOTE="Note de crédit",
    number="Facture no",
    day="Date de facture",
    order="Votre commande",
    contract="Contrat",
    corrects="Corrige la facture",
    to="Facturé à",
    cols=("Description", "Quantité", "Prix unitaire", "Montant"),
    net="Sous-total",
    taxes=("TPS", "TVQ"),
    tax="TVA",
    gross="Total",
    terms="Modalités : net {} jours",
    numbers=("No TPS", "No TVQ"),
)
EN = dict(
    INVOICE="Invoice",
    ADVANCE="Advance invoice",
    CREDIT_NOTE="Credit note",
    number="Invoice no.",
    day="Invoice date",
    order="Your order",
    contract="Contract",
    corrects="Corrects invoice",
    to="Bill to",
    cols=("Description", "Quantity", "Unit price", "Amount"),
    net="Subtotal",
    taxes=("GST", "QST"),
    tax="Tax",
    gross="Total",
    terms="Terms: net {} days",
    numbers=("GST no.", "QST no."),
)
CENT = Decimal("0.01")


def money(x, french):
    s = f"{x:,.2f}"
    return s.replace(",", " ").replace(".", ",") if french else s


def day(d, country):
    """As usual in the country of the supplier: 11/30/2026 in the USA, 2026-11-30 in Canada."""
    return f"{d:%m/%d/%Y}" if country == "US" else f"{d:%Y-%m-%d}" if country == "CA" else f"{d:%d/%m/%Y}"


def page(d, leaves_out=()):
    """One readable page. leaves_out: details the supplier forgot, for example tax_id or number."""
    french = d["country"] == "FR" or d.get("state") == "QC"
    w, h = (612, 792) if d["country"] in ("US", "CA") else (595, 842)
    t, ops, right = FR if french else EN, [], w - 50

    def put(x, y, text, size=10, bold=False, end=False):
        text = str(text)
        if end:
            x -= sum(278 if c in " .,/:" else 333 if c in "-()" else 556 for c in text) * size / 1000  # digits have one width in Helvetica
        ops.append(f"BT /{'F2' if bold else 'F1'} {size} Tf {x:.1f} {y:.1f} Td ({re.sub(r'([\\()])', chr(92) * 2 + r'\1', text)}) Tj ET")

    put(50, h - 60, d["supplier_name"], 15, True)
    y = h - 76
    if "tax_id" not in leaves_out:
        ids = (
            [f"{t['numbers'][0]} {d['supplier_tax_id'][2:11]} {d['supplier_tax_id'][11:]}"]
            + ([f"{t['numbers'][1]} 1{d['supplier_tax_id'][2:11]} TQ0001"] if d.get("state") == "QC" else [])
            if d["country"] == "CA"
            else [f"Tax ID {d['supplier_tax_id']}"]
        )
        for x in ids:
            put(50, y, x, 9)
            y -= 13
    put(right, h - 60, t[d["doc_type"]].upper(), 18, True, True)
    put(50, h - 140, t["to"], 9)
    put(50, h - 155, d["buyer_name"], 11, True)
    y = h - 140
    for k, x in (
        ("number", d["number"]),
        ("day", day(d["issue_date"], d["country"])),
        ("order", d.get("order_ref")),
        ("contract", d.get("contract_ref")),
        ("corrects", d.get("corrects")),
    ):
        if x and k not in leaves_out:
            put(330, y, t[k])
            put(440, y, x, 10, True)
            y -= 16
    y = h - 235
    cols = (50, 370, 460, right)
    for n, (x, c) in enumerate(zip(cols, t["cols"])):
        put(x, y, c, 10, True, n > 0)
    ops.append(f"0.6 w 50 {y - 6} m {right} {y - 6} l S")
    for l in d["lines"]:
        y -= 22
        price = l["unit_price"]
        for n, (x, c) in enumerate(
            zip(cols, (l["description"][:60], f"{l['qty'].normalize():f}", money(price, french), money(l["net"], french)))
        ):
            put(x, y, c, 10, False, n > 0)
    y -= 16
    ops.append(f"0.6 w 50 {y} m {right} {y} l S")
    sums = [(t["net"], d["net"], False)]
    rate = max((l["rate"] for l in d["lines"]), default=0)
    if d.get("state") == "QC" and d["tax"]:
        gst = (d["net"] * 5 / 100).quantize(CENT)
        sums += [(f"{t['taxes'][0]} 5 %", gst, False), (f"{t['taxes'][1]} 9,975 %", d["tax"] - gst, False)]
    else:
        sums.append((f"{t['tax']} {rate.normalize():f} %" if rate else t["tax"], d["tax"], False))
    for label, x, bold in [*sums, (f"{t['gross']} {d['currency']}", d["net"] + d["tax"], True)]:
        y -= 18
        put(370, y, label, 10, bold)
        put(right, y, money(x, french), 10, bold, True)
    y -= 45
    if "terms" not in leaves_out:
        put(50, y, t["terms"].format(d["terms"]))
    for i in d["ibans"]:
        y -= 15
        put(50, y, f"IBAN {i}")
    pdf, name = PdfWriter(), NameObject
    p, stream = pdf.add_blank_page(w, h), DecodedStreamObject()
    stream.set_data("\n".join(ops).encode("cp1252", "replace"))
    p[name("/Contents")] = pdf._add_object(stream)
    p[name("/Resources")] = DictionaryObject(
        {
            name("/Font"): DictionaryObject(
                {
                    name(f"/F{n}"): pdf._add_object(
                        DictionaryObject(
                            {
                                name("/Type"): name("/Font"),
                                name("/Subtype"): name("/Type1"),
                                name("/BaseFont"): name(f),
                                name("/Encoding"): name("/WinAnsiEncoding"),
                            }
                        )
                    )
                    for n, f in ((1, "/Helvetica"), (2, "/Helvetica-Bold"))
                }
            )
        }
    )
    out = io.BytesIO()
    pdf.write(out)
    return out.getvalue()


def scan(pdf, seed, dpi=200):
    """The page as it comes from an office scanner. The same seed always gives the same file."""
    rnd, doc = random.Random(str(seed)), pdfium.PdfDocument(pdf)  # noqa: S311  noise for a test picture
    im = doc[0].render(scale=dpi / 72, grayscale=True).to_pil().convert("L")
    im = im.rotate(rnd.choice((-1, 1)) * rnd.uniform(0.6, 1.4), resample=Image.Resampling.BICUBIC, fillcolor=255)
    noise = Image.frombytes("L", im.size, rnd.randbytes(im.width * im.height))
    im = ImageOps.autocontrast(Image.blend(im, noise, 0.12)).point(lambda v: min(255, int(v * 0.92 + 14)))
    jpg, out = io.BytesIO(), io.BytesIO()
    im.save(jpg, "JPEG", quality=60)
    stamp = time.struct_time((2026, 1, 1, 0, 0, 0, 3, 1, 0))
    Image.open(jpg).save(out, "PDF", resolution=dpi, creationDate=stamp, modDate=stamp)
    return out.getvalue()
