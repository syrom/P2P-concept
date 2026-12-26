"""Reads invoices without embedded data: PDFs with text, scans and photos. Everything found is a proposal which a person compares with the page.

1. pages()   words with their position. Taken from the PDF itself where possible, otherwise recognised by Tesseract.
2. propose() invoice fields from the words, each with a confidence between 0 and 1. Labels in English, French, German and Spanish.
"""

import io
import re
import time
from collections import namedtuple
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

import pypdfium2 as pdfium
import pytesseract
from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

LANGUAGES = ("eng", "fra", "deu", "spa")
MAX_PAGES, DPI, MAX_PIXELS, SECONDS = 20, 300, 40_000_000, 60
TOTAL = 120  # seconds of text recognition per file. Later pages stay empty and are typed
GRAIN = 4  # average change of a pixel by the noise filter, from which a page counts as grainy
SURE = 0.9  # from here on a value counts as read safely
Word = namedtuple("Word", "text x0 y0 x1 y1 conf")  # position as a share of the page, from the top left
CENT = Decimal("0.01")


# ---- step 1: words -------------------------------------------------------------
def installed():
    """The languages Tesseract can read here. Empty when the program is missing."""
    try:
        return [x for x in LANGUAGES if x in pytesseract.get_languages()]
    except pytesseract.TesseractNotFoundError, pytesseract.TesseractError, OSError:
        return []


def is_image(raw):
    return raw[:8] == b"\x89PNG\r\n\x1a\n" or raw[:3] == b"\xff\xd8\xff" or raw[:4] in (b"II*\0", b"MM\0*")


def open_file(raw):
    """A PDF document, or a list of pictures."""
    try:
        if is_image(raw):
            im = Image.open(io.BytesIO(raw))
            if im.width * im.height > MAX_PIXELS or getattr(im, "n_frames", 1) > MAX_PAGES:
                raise ValueError("The picture is too large")
            pages = []
            for n in range(getattr(im, "n_frames", 1)):
                im.seek(n)
                pages.append(ImageOps.exif_transpose(im).convert("L"))
            return pages
        doc = pdfium.PdfDocument(raw)
    except ValueError:
        raise
    except Exception as e:  # both libraries raise many types on damaged files
        raise ValueError("The PDF is protected by a password" if "assword" in str(e) else "The file is damaged") from e
    if len(doc) > MAX_PAGES:
        raise ValueError(f"The file has more than {MAX_PAGES} pages")
    return doc


def picture(page, dpi=DPI):
    if isinstance(page, Image.Image):
        return page
    w, h = page.get_size()
    return page.render(scale=min(dpi / 72, (MAX_PIXELS / max(w * h, 1)) ** 0.5), grayscale=True).to_pil().convert("L")


def pages(raw):
    """One entry per page: method TEXT or OCR, the turn needed to see it upright, and the words."""
    doc = open_file(raw)
    langs, out, end = None, [], time.monotonic() + TOTAL
    for n in range(len(doc)):
        page = doc[n]
        words = [] if isinstance(page, Image.Image) or scanned(page) else text_words(page)
        if sum(len(w.text) for w in words) >= 20:
            out.append(dict(method="TEXT", turn=0, words=words))
            continue
        langs = installed() if langs is None else langs
        turn, words = recognise(picture(page), langs) if langs and time.monotonic() < end else (0, [])
        out.append(dict(method="OCR", turn=turn, words=words))
    return out


def scanned(page):
    """A picture fills the page. Text behind it comes from the scanner and is not trusted."""
    w, h = page.get_size()
    for o in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
        a, b, c, d = o.get_bounds()
        if (c - a) * (d - b) > 0.7 * w * h:
            return True
    return False


def text_words(page):
    w, h = page.get_size()
    tp, out, now = page.get_textpage(), [], []

    def close():
        if now:
            xs, ys = [b[0] for _, b in now] + [b[2] for _, b in now], [b[1] for _, b in now] + [b[3] for _, b in now]
            out.append(Word("".join(c for c, _ in now), min(xs) / w, 1 - max(ys) / h, max(xs) / w, 1 - min(ys) / h, 1.0))
            now.clear()

    n = tp.count_chars()
    text = tp.get_text_range(0, n) if n > 0 else ""
    if len(text) != n:  # characters outside the basic plane count twice
        text = "".join(chr(pdfium.raw.FPDFText_GetUnicode(tp, i)) for i in range(n))
    for i, c in enumerate(text):
        if c.isspace() or c in "\0\ufffe\u00ad" or "\ud800" <= c <= "\udfff":
            close()
            continue
        box = tp.get_charbox(i, loose=True)
        if now:
            last = now[-1][1]
            size = max(last[3] - last[1], 1)
            if box[0] - last[2] > 0.25 * size or box[0] < last[0] - size or abs(box[1] - last[1]) > 0.6 * size:
                close()
        now.append((c, box))
    close()
    return out


def upright(im):
    """The turn in degrees that sets a scan straight: first quarter turns, then the small angle of a crooked sheet."""
    turn = 0
    try:
        osd = pytesseract.image_to_osd(im, output_type=pytesseract.Output.DICT, timeout=SECONDS)
        if osd["orientation_conf"] >= 2:
            turn = -osd["rotate"] % 360
    except pytesseract.TesseractError, RuntimeError, OSError:
        pass
    small = ImageOps.invert(im.rotate(turn, expand=True, fillcolor=255))
    small.thumbnail((700, 700))

    def sharp(angle):  # text lines give a strong change between rows only when they are level
        r = small.rotate(angle, resample=Image.Resampling.BILINEAR)
        return ImageStat.Stat(r.resize((1, r.height), Image.Resampling.BOX)).var[0]

    best = max((a / 4 for a in range(-16, 17)), key=lambda a: (sharp(a), -abs(a)))
    return turn + (best if sharp(best) > 1.02 * sharp(0) else 0)


def turned(im, turn):
    return (
        im.rotate(turn, expand=turn % 90 == 0, resample=Image.Resampling.BICUBIC, fillcolor=255)
        if turn % 90 == 0
        else im.rotate(round(turn / 90) * 90, expand=True).rotate(
            turn - round(turn / 90) * 90, resample=Image.Resampling.BICUBIC, fillcolor=255
        )
    )


def cleaned(im):
    """Removes the grain of a scan and the shadows of a photo. Without this step Tesseract finds next to nothing on such pages."""
    smooth = im.filter(ImageFilter.MedianFilter(3))
    if ImageStat.Stat(ImageChops.difference(im, smooth)).mean[0] > GRAIN:  # a clean page keeps its thin strokes
        im = smooth
    paper = (
        im.resize((max(1, im.width // 16), max(1, im.height // 16)), Image.Resampling.BOX)
        .filter(ImageFilter.MaxFilter(5))
        .filter(ImageFilter.GaussianBlur(3))
        .resize(im.size, Image.Resampling.BICUBIC)
    )
    return ImageOps.autocontrast(ImageOps.invert(ImageChops.subtract(paper, im)), cutoff=(0.5, 0))


def recognise(im, langs):
    im = cleaned(im)
    if im.width < 1800:  # small photos: Tesseract needs letters of about 30 pixels
        im = im.resize((im.width * 2, im.height * 2), Image.Resampling.LANCZOS)
    turn = upright(im)
    im = turned(im, turn)
    try:
        d = pytesseract.image_to_data(
            im, lang="+".join(langs), config="--psm 6 -c preserve_interword_spaces=1", output_type=pytesseract.Output.DICT, timeout=SECONDS
        )
    except pytesseract.TesseractError, RuntimeError, OSError:
        return turn, []
    out = []
    for t, c, x, y, w, h in zip(d["text"], d["conf"], d["left"], d["top"], d["width"], d["height"]):
        t = t.strip()
        if t and float(c) > 20 and not re.fullmatch(r"[|_~\-—=.'‘’\"]+", t):
            out.append(Word(t.strip("|"), x / im.width, y / im.height, (x + w) / im.width, (y + h) / im.height, float(c) / 100))
    return turn, out


# ---- step 2: fields ------------------------------------------------------------
AMOUNT = re.compile(
    r"(?<![\d.,/-])[-–(]? ?(?:[$€£] ?|(?:CA|US|C)\$ ?|(?:EUR|USD|CAD) )?(\d{1,3}(?:([ .,'’\u00a0\u202f])\d{3})(?:\2\d{3})*[.,]\d{2}|\d+[.,]\d{2})(?![\d%]|[.,/]\d| ?%)(-?)"
)
QTY = re.compile(r"(?<![\w.,])(\d{1,6}(?:[.,]\d{1,4})?)(?![\w.,%]| ?%)")
RATE = re.compile(r"(\d{1,2}(?:[.,]\d{1,4})?) {0,2}%")
MONTHS = {
    m: n
    for n, names in enumerate(
        (
            "jan janv ene jän",
            "feb fev févr fév",
            "mar mär mars mrz",
            "apr avr abr",
            "may mai mayo",
            "jun juin",
            "jul juil",
            "aug aoû aout août ago",
            "sep set",
            "oct okt",
            "nov",
            "dec déc dez dic",
        ),
        1,
    )
    for m in names.split()
}
DATES = re.compile(
    r"\b(\d{4})-(\d\d)-(\d\d)\b|\b(\d{1,2})([./-])(\d{1,2})\5(\d{4}|\d\d)\b|\b(\d{1,2})(?:er|st|nd|rd|th|\.)? (?:de )?([A-Za-zäéû]{3,10})\.?,? (?:de )?(\d{4})\b|\b([A-Za-zé]{3,10})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})\b"
)
WORDS = dict(
    number=r"(?:invoice|bill|credit note|credit memo|\w*rechnungs?|rechnungskorrektur|gutschrifts?|facture|avoir|note de crédit|factura|abono)[ -]*(?:\(\w+\) *)?(?:number|no\b|nr\b|num(?:ber|éro|ero)?\b|n[°ºo]|#|nummer)|(?:no|n[°ºo]|numéro|nr|número)\.? ?(?:de )?(?:la )?(?:facture|factura|rechnung)|belegnummer|rechnung ?s?-?nr",
    issue_date=r"invoice date|date of issue|issue date|bill date|date d['’ ]?(?:émission|emission|facture)|date de (?:la )?facture|date de facturation|facture du|rechnungsdatum|belegdatum|ausstellungsdatum|date facture|fecha(?: de)?(?: la)?(?: factura| emisión| expedición)?|\bdatum\b|\bdate\b",
    gross=r"(?:total|amount|balance) (?:amount )?(?:due|payable)|grand total|total (?:incl|including|with)|invoice total|total ttc|montant (?:total )?ttc|total (?:à|a) payer|net (?:à|a) payer|montant (?:dû|à payer)|gesamtbetrag(?! der)|bruttosumme|gesamtsumme|rechnungsbetrag|rechnungssumme(?! ohne)|brutto(?:betrag|summe)?|endbetrag|zahlbetrag|zu zahlen|fälliger betrag|total (?:a pagar|factura|con iva)|importe total|\btotal\b(?! (?:ht|hors|net|excl|before|avant|tax|tva|vat|h\.t))",
    net=r"rechnungssumme ohne|sub-?total|total (?:excl|before|avant|ht|hors|net|h\.t)|montant (?:total )?h\.?t|sous-?total|total h\.?t|net (?:amount|total)|taxable (?:amount|base)|netto(?:betrag|summe)?|summe netto|gesamt netto|zwischensumme|warenwert|base imponible|importe neto|base ht",
    tax=r"\b(?:vat|tva|tps|gst|tvq|qst|hst|pst|mwst|ust|iva|igic|mehrwertsteuer|umsatzsteuer|sales tax|total tax|\w*steuerbetrag|steuern?|taxe?s?)\b",
    due=r"due date|payment due|échéance|echeance|fällig|zahlbar|vencimiento|payable (?:by|on|before)|delivery|liefer|livraison|leistung|bestell|order date|commande",
)
LABELS = {k: re.compile(v, re.I) for k, v in WORDS.items()}
STOP = re.compile(
    r"\b(?:vat|tva|tax|ust|uid|siret|siren|gst|qst|tps|tvq|ein)\b[^\d]{0,12}(?:id|no|nr|n°|number|reg|identification|intra)|ust-?id|n° ?(?:de )?tva|iban",
    re.I,
)
HEADS = [
    re.compile(x, re.I)
    for x in (
        r"description|désignation|designation|libellé|bezeichnung|artikel|beschreibung|descripción|concepto|item\b|leistung|produkt|product|service",
        r"\bqty|quantity|quantité|qté|\bqte|menge|anzahl|cantidad|\bcant\b|hours|heures",
        r"unit price|\bprice|\brate\b|prix|\bp\.?u\b|einzelpreis|e-?preis|\bpreis|precio",
        r"amount|total|montant|betrag|gesamt|importe|\bnetto|summe",
    )
]
CREDIT = re.compile(
    r"credit (?:note|memo)|note de crédit|facture d['’]avoir|\bavoir\b|gutschrift|rechnungskorrektur|stornorechnung|abono|rectificativa",
    re.I,
)
ADVANCE = re.compile(
    r"advance invoice|down ?payment invoice|facture d['’ ]?acompte|anzahlungsrechnung|abschlagsrechnung|factura de anticipo", re.I
)
CURRENCY = [
    ("CAD", r"\bCAD\b|C\$|CA\$"),
    ("USD", r"\bUSD\b|US\$"),
    ("GBP", r"\bGBP\b|£"),
    ("CHF", r"\bCHF\b"),
    ("SGD", r"\bSGD\b|S\$"),
    ("EUR", r"\bEUR\b|€|\beuros?\b"),
]
IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?)\b")


def money(text):
    """1,234.56 / 1.234,56 / 1 234,56: the last mark before two digits separates the cents."""
    digits = re.sub(r"\D", "", text)
    return Decimal(digits) / 100


def plain(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


class Row:
    """One printed line. Wide gaps become two blanks, so that values of two columns never run together."""

    def __init__(self, page, words):
        self.page, self.words, self.spans, text = page, sorted(words, key=lambda w: w.x0), [], ""
        for i, w in enumerate(self.words):
            if i:
                a = self.words[i - 1]
                text += "  " if w.x0 - a.x1 > 0.75 * (a.y1 - a.y0) * 1.0 else " "
            self.spans.append((len(text), len(text) + len(w.text)))
            text += w.text
        self.text = text

    def hit(self, start, end):
        """Words behind a piece of the text, as (confidence, box)."""
        ws = [w for w, (a, b) in zip(self.words, self.spans) if a < end and b > start]
        return min(w.conf for w in ws), [
            self.page,
            *(round(x, 4) for x in (min(w.x0 for w in ws), min(w.y0 for w in ws), max(w.x1 for w in ws), max(w.y1 for w in ws))),
        ]


def rows_of(pages):
    out = []
    for n, p in enumerate(pages, 1):
        bands = []
        for w in sorted((Word(*w) for w in p["words"]), key=lambda w: (w.y0 + w.y1) / 2):
            mid = (w.y0 + w.y1) / 2
            band = next((b for b in reversed(bands[-4:]) if abs(b[0] - mid) < 0.45 * max(w.y1 - w.y0, b[1])), None)
            if band:
                band[2].append(w)
                band[0], band[1] = (band[0] * (len(band[2]) - 1) + mid) / len(band[2]), max(band[1], w.y1 - w.y0)
            else:
                bands.append([mid, w.y1 - w.y0, [w]])
        out += [Row(n, b[2]) for b in sorted(bands, key=lambda b: b[0])]
    return out


def field(value, conf=0.0, box=None, note=None):
    return dict(value=value, conf=round(max(0.0, min(1.0, conf)), 2), box=box, note=note)


def amounts(row, start=0):
    out = []
    for m in AMOUNT.finditer(row.text, start):
        v = money(m[1])
        out.append((-v if m[0][0] in "-–(" or m[3] else v, *row.hit(m.start(1), m.end(1)), m.start(1), m.end(1)))
    return out


def days(text, american):
    """All dates in a text: (date, certain?, start, end)."""
    out = []
    for m in DATES.finditer(text):
        g, sure = m.groups(), True
        try:
            if g[0]:
                d = date(int(g[0]), int(g[1]), int(g[2]))
            elif g[3]:
                a, b, y = int(g[3]), int(g[5]), int(g[6]) + (2000 if len(g[6]) == 2 else 0)
                if g[4] == ".":
                    d = date(y, b, a)
                else:
                    sure = a == b or max(a, b) > 12 or american is not None
                    d = date(y, a, b) if b > 12 or (american and a <= 12) else date(y, b, a)
            else:
                name, day, y = (g[8], g[7], g[9]) if g[7] else (g[10], g[11], g[12])
                month = MONTHS.get(name.lower()[:4]) or MONTHS.get(name.lower()[:3])
                if not month:
                    continue
                d = date(int(y), month, int(day))
        except ValueError:
            continue
        out.append((d, sure, m.start(), m.end()))
    return out


def below(rows, i, box):
    """Rows directly under a label, limited to its column."""
    for r in rows[i + 1 : i + 3]:
        if r.page != box[0]:
            return
        ws = [w for w in r.words if w.x1 > box[1] - 0.02 and w.x0 < max(box[3], box[1] + 0.14)]
        if ws:
            yield Row(r.page, ws)


def find_number(rows):
    for i, r in enumerate(rows):
        for m in LABELS["number"].finditer(r.text):
            c, box = r.hit(m.start(), m.end())
            right = Row(r.page, [w for w, (a, _) in zip(r.words, r.spans) if a >= m.end() - 1])
            for place, factor in [(right, 0.97), *((b, 0.92) for b in below(rows, i, box))]:
                if not place.words:
                    continue
                v = re.match(r"[\s:.#°º]*((?=[A-Z0-9/_.-]*\d)[A-Z0-9][A-Z0-9/_.-]{1,24}(?: \d{2,8}(?![\d.,/-]))?)", place.text, re.I)
                if v and not days(v[1], None) and not AMOUNT.fullmatch(v[1]):
                    conf, box = place.hit(v.start(1), v.end(1))
                    return field(v[1].rstrip(".-/"), conf * factor, box)
    for r in rows:  # "Invoice FA-2017-0008" as a title
        v = re.match(
            r"\s*(?:tax )?(?:invoice|facture|rechnung|factura|avoir|credit note|gutschrift)\s+((?=[A-Z0-9/_.-]*\d{2})[A-Z0-9][A-Z0-9/_.-]{3,24})\s*$",
            re.split(r"\s{3,}", r.text)[0],
            re.I,
        )
        if v and not days(v[1], None):
            conf, box = r.hit(v.start(1), v.end(1))
            return field(v[1], conf * 0.93, box)
    return field(None)


def month_first(rows, country):
    """True for 12/31/2026, False for 31/12/2026, None when neither the page nor the country tells."""
    text = " ".join(r.text for r in rows)
    seen = {int(a) > 12 for a, b in re.findall(r"\b(\d{1,2})[/-](\d{1,2})[/-]\d{2,4}\b", text) if (int(a) > 12) != (int(b) > 12)}
    if len(seen) == 1:
        return not seen.pop()
    english = len(re.findall(r"\b(?:invoice|date|due|amount|quantity|description|total|payment)\b", text, re.I)) >= 4 and re.search(
        r"\binvoice\b", text, re.I
    )
    return True if country == "US" else False if country and country != "CA" and (country in ("GB", "SG") or not english) else None


def find_date(rows, american):
    best = field(None)
    for i, r in enumerate(rows):
        found = [(d, r, 0) for d in days(r.text, american)]
        for m in LABELS["issue_date"].finditer(r.text):
            near = [(x, r, 2) for x in days(r.text, american) if 0 <= x[2] - m.end() < 25] or [
                (x, b, 2) for b in below(rows, i, r.hit(m.start(), m.end())[1]) for x in days(b.text, american)
            ][:1]
            if len(m[0]) > 5:
                near = [(x, b, 3) for x, b, _ in near]
            found += near
        if LABELS["number"].search(r.text):  # "Rechnung Nr. 471102 vom 05.06.2018"
            found += [(x, r, 2) for x in days(r.text, american)][:1]
        for (d, sure, a, b), row, rank in found:
            if LABELS["due"].search(row.text[max(0, a - 30) : a]):
                continue
            conf, box = row.hit(a, b)
            conf *= (0.5, 0.7, 0.9, 0.97)[rank]
            if conf > best["conf"] + 0.001:
                best = field(d.isoformat(), conf if sure else min(conf, 0.6), box, None if sure else "Day and month may be swapped")
    return best


def find_totals(rows):
    """Net, tax and gross. Three amounts with fitting labels that add up confirm each other."""
    got, rates = dict(net=[], tax=[], gross=[]), []
    for i, r in enumerate(rows):
        for key in ("gross", "net", "tax"):
            hits = list(LABELS[key].finditer(r.text))
            if not hits or key == "tax" and STOP.search(r.text):
                continue
            vals, weight = amounts(r, hits[0].end()), 1.0
            if not vals and not amounts(r):
                weight = 0.8
                vals = [a for b in list(below(rows, i, r.hit(hits[0].start(), hits[0].end())[1]))[:1] for a in amounts(b)][:1]
            if not vals:
                continue
            if key == "tax":
                pct = [Decimal(x[1].replace(",", ".")) for x in RATE.finditer(r.text)]
                rates.append((pct[0] if pct else None, vals[-1]))
            got[key] += [(v[0], v[1] * weight * (0.85 if hits[0][0].lower() == "total" else 1), v[2], i) for v in vals]
    everything = [(a[0], a[1], a[2], i) for i, r in enumerate(rows) for a in amounts(r)]
    sign = -1 if got["gross"] and all(g[0] <= 0 for g in got["gross"]) else 1  # some credit notes are printed with minus signs
    if sign < 0:
        got, everything = {k: [(-v[0], *v[1:]) for v in vs] for k, vs in got.items()}, [(-v[0], *v[1:]) for v in everything]
        rates = [(p, (-v[0], *v[1:])) for p, v in rates]
    taxed = any(t[0] > 0 for t in got["tax"]) or any(p for p, _ in rates)
    taxes = [(*x[:3], True) for x in [*tax_sums(rates), *got["tax"]] if x[0] >= 0] + [(Decimal(0), 0.6, None, False)]
    named = {k: {(v[0], v[3]) for v in got[k]} for k in ("net", "gross")}
    printed = [p for x in rows for p in (Decimal(m[1].replace(",", ".")) for m in RATE.finditer(x.text)) if p < 50]

    def odd(n, t):  # an extra charge of 1 % looks like a tax, but no rate on the page explains it
        return bool(t and printed) and not min(printed) - Decimal("0.1") <= t * 100 / n <= sum(set(printed)) + Decimal("0.1")

    best = None
    for n in [*got["net"], *everything[-40:]]:
        for t in taxes:
            for g in [*got["gross"], *everything[-40:]]:
                if (
                    n[0] > 0
                    and t[0] <= n[0] / 2
                    and abs(n[0] + t[0] - g[0]) <= CENT
                    and (t[0] or n[2] != g[2] or (g[0], g[3]) in named["gross"])
                ):
                    score = (
                        ((n[0], n[3]) in named["net"]) + ((g[0], g[3]) in named["gross"]) + t[3] - (taxed and not t[0]) - odd(n[0], t[0]),
                        g[0],
                        n[1] + t[1] + g[1],
                    )
                    if not best or score > best[0]:
                        best = (score, n, t, g)
    if best and best[0][0] >= 1:
        (points, *_), n, t, g = best
        full = points == 3 or points == 2 and not t[0] and not taxed
        c = [x[1] + (1 - x[1]) * 0.7 if full else min(x[1], 0.75) for x in (n, t, g)]
        note = None if full else "Please compare the totals"
        return dict(
            net=field(n[0], c[0], n[2], note),
            tax=field(t[0], c[1] if t[2] else min(c[1], 0.85), t[2], note if t[2] else "No tax found on the page"),
            gross=field(g[0], c[2], g[2], note),
        ), rates
    out = {}
    for k in ("net", "tax", "gross"):
        x = max(got[k], key=lambda v: (v[1], v[3]), default=None)
        out[k] = field(x[0], min(x[1], 0.6), x[2], "Net, tax and total do not add up") if x else field(None)
    return out, rates


def tax_sums(rates):
    """Two taxes on one invoice, such as GST and QST, are added."""
    vals = [v for _, v in rates]
    if len(vals) < 2:
        return []
    seen = list({(v[0], tuple(v[2])): v for v in vals}.values())
    return [
        (sum(v[0] for v in part), min(v[1] for v in part) - 0.01, part[0][2])
        for part in ([seen[a:b] for a in range(len(seen)) for b in range(a + 2, len(seen) + 1)])
        if len(part) < 6
    ]


def find_lines(rows, net):
    """The table of goods and services: from the row with the column names to the first total."""
    best = []
    for i, r in enumerate(rows):
        if sum(bool(h.search(r.text)) for h in HEADS) < 2 or amounts(r):
            continue
        got, open_row = [], None
        for q in rows[i + 1 :]:
            vals = amounts(q)
            if got and (
                LABELS["net"].search(q.text) or LABELS["gross"].search(q.text) or LABELS["tax"].search(q.text) and not RATE.search(q.text)
            ):
                break
            if not vals:
                words = q.text.strip()
                if (
                    got
                    and open_row
                    and q.page == open_row.page
                    and q.words[0].y0 - open_row.words[0].y0 < 0.03
                    and re.search(r"[A-Za-zÀ-ÿ]{3}", words)
                    and len(got[-1]["description"]["value"]) < 100
                ):
                    got[-1]["description"]["value"] += " " + re.sub(r"\s+", " ", words)
                    open_row = q
                elif not got and len(best) > 0:
                    continue
                continue
            new = table_row(q, vals)
            if (
                got
                and open_row
                and q.page == open_row.page
                and q.words[0].y0 - open_row.words[0].y0 < 0.03
                and len(vals) == 1
                and got[-1]["qty"]["conf"] < 0.9
                and not re.search(r"[A-Za-zÀ-ÿ]{4}", new["description"]["value"].replace("Line", ""))
            ):
                last = got[-1]  # the amount stands one row below quantity and price
                n = next((x for x in quantities(open_row) if abs(x[0] * last["net"]["value"] - vals[0][0]) <= CENT), None)
                if n:
                    last.update(qty=field(n[0], n[1] * 0.98, n[2]), unit_price=last["net"], net=new["net"])
                    continue
            got.append(new)
            open_row = q
        if net:  # tax tables and charges may follow: the lines end where their sum reaches the net amount
            total = Decimal(0)
            for k, l in enumerate(got, 1):
                total += l["net"]["value"]
                if abs(abs(total) - net) <= CENT * min(k, 5):
                    got = got[:k]
                    break
        if got and (not best or rank(got, net) > rank(best, net)):
            best = got
    return best


def rank(lines, net):
    return (net is not None and abs(sum(l["net"]["value"] for l in lines) - net) <= CENT * len(lines), len(lines))


def quantities(q):
    return [(Decimal(m[1].replace(",", ".")), *q.hit(m.start(1), m.end(1)), m.start(1), m.end(1)) for m in QTY.finditer(q.text)]


def table_row(q, vals):
    total, price, qty = vals[-1], None, None
    pct = RATE.search(q.text)
    cut = vals[0][3]
    numbers = quantities(q)
    for p in vals[:-1]:
        for n in numbers:
            if n[3] != p[3] and n[0] and abs(n[0] * p[0] - total[0]) <= max(CENT, n[0] * CENT / 2):
                price, qty = p, n
                break
        if price:
            break
    if not price:  # unit prices with three or four decimals
        for a in numbers:
            b = next((b for b in numbers if b[3] > a[3] and b[3] < total[3] and abs(a[0] * b[0] - total[0]) <= CENT / 2), None)
            if b:
                qty, price = (b, a) if re.search(r"[.,]\d{3,4}$", q.text[a[3] : a[4]]) else (a, b)
                break
    if pct and not price:  # a discount, not a tax rate
        off = 1 - Decimal(pct[1].replace(",", ".")) / 100
        for p in vals[:-1]:
            n = next((n for n in numbers if n[0] and n[3] != p[3] and abs(n[0] * p[0] * off - total[0]) <= CENT), None)
            if n:
                price, qty, pct = (total[0] / n[0], p[1], p[2], p[3], p[4]), n, None
                break
    fits = bool(price)
    if not fits:
        price = vals[-2] if len(vals) > 1 else None
        left = [n for n in numbers if n[3] < total[3] and n[3] != (price or total)[3]]
        if price and price[0]:
            exact = (total[0] / price[0]).quantize(Decimal("0.001"))
            qty = next((n for n in left if n[0] == exact), None)
            if not qty and exact == exact.to_integral_value():
                qty = (exact, 0.6, None, 0, 0)
    used = sorted((a[3], a[4]) for a in [*vals, *([qty] if qty and qty[2] else []), *([(0, 0, 0, pct.start(), pct.end())] if pct else [])])
    text, at = "", 0
    for a, b in used:
        text += q.text[at:a] + "  "
        at = max(at, b)
    text += q.text[at:]
    pieces = [re.sub(r"^[\W_]+|[\s$€£|:;,-]+$", "", x) for x in re.split(r"\s{2,}", text)]
    pieces = [
        x
        for x in pieces
        if re.search(r"[A-Za-zÀ-ÿ]{2}", x)
        and not re.fullmatch(r"(?:EUR|USD|CAD|pce|pcs?|stk|stück|unit[ée]?s?|h|hrs?|kg|ea|each|C62|HT|TTC)\.?", x, re.I)
    ]
    text = re.sub(r"^\d{1,3}[.)]? +", "", max(pieces, key=len, default=""))
    start = q.text.find(text) if text else -1
    dconf, dbox = q.hit(start, start + len(text)) if start >= 0 else (0.3, None)
    good = 0.98 if fits else 0.75
    qv = qty[0] if qty else Decimal(1)
    pv = price[0] if price and (fits or qty) else (total[0] / qv if qv else total[0])
    return dict(
        description=field(text or "Line", dconf, dbox),
        qty=field(qv, max(qty[1], 0.9 if fits else 0) * good if qty else 0.5, qty and qty[2]),
        unit_price=field(pv, max(price[1], 0.9 if fits else 0) * good if price and qty else 0.5, price and price[2]),
        net=field(total[0], max(total[1], 0.9 if fits else 0) * good, total[2]),
        rate=field(Decimal(pct[1].replace(",", ".")), *q.hit(pct.start(1), pct.end(1))) if pct else field(None),
        po_line_no=field(None),
        cut=cut,
    )


def find_party(rows, parties, key):
    """A supplier or an entity of the group: by its tax number, otherwise by its name."""
    whole = [(plain(r.text), r) for r in rows]
    for p in parties:
        t = plain(p["tax_id"])
        for text, r in whole:
            if (
                t and len(t) >= 8 and (t in text or p["country"] == "CA" and t.removeprefix("CA") in text)
            ):  # Canada prints the number without the country
                return field(p[key], 0.99, r.hit(0, len(r.text))[1]), True
    best = (0, None, None)
    for p in parties:
        name = p["name"].lower()
        for r in rows:
            for piece in re.split(r"\s{2,}", r.text):
                piece = piece.lower().strip(" ,.:")
                if abs(len(piece) - len(name)) <= max(4, len(name) // 3) or name in piece:
                    q = 1.0 if name in piece else SequenceMatcher(None, name, piece).ratio()
                    if q > best[0]:
                        best = (q, p, r)
    if best[0] < 0.8:
        return field(None), False
    return field(best[1][key], best[0] * 0.93, best[2].hit(0, len(best[2].text))[1]), False


def find_code(rows, pattern, known):
    """An order or contract number of this system. O and 0, I and 1 are often mixed up in scans."""
    for r in rows:
        for m in re.finditer(pattern, r.text):
            code = m[0].upper().replace(" ", "")
            head, _, tail = code.partition("-")
            for c in (code, f"{head.replace('0', 'O')}-{tail.translate(str.maketrans('OIL', '011'))}"):
                if known(c):
                    conf, box = r.hit(m.start(), m.end())
                    return field(c, max(conf, 0.95), box)
    return field(None)


def valid_iban(s):
    s = plain(s)
    return len(s) > 14 and int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def propose(pages, suppliers=(), ents=(), order=lambda c: False, contract=lambda c: False):
    rows = rows_of(pages)
    text = "\n".join(r.text for r in rows)
    sup, printed = find_party(rows, suppliers, "supplier_id")
    ent, _ = find_party(rows, ents, "ent_code")
    s = next((x for x in suppliers if x["supplier_id"] == sup["value"]), None)
    country = s and s["country"]
    totals, rates = find_totals(rows)
    cur = next((c for c, p in CURRENCY if re.search(p, text)), None)
    dollar = s["currency"] if s and cur is None and "$" in text else None
    ibans = [(m[1], *r.hit(m.start(), m.end())) for r in rows for m in IBAN.finditer(r.text)]
    iban = next(
        (field(re.sub(r"\s", "", i), 0.99 if s and plain(i) == plain(s["iban"]) or valid_iban(i) else 0.6, box) for i, _, box in ibans),
        field(None),
    )
    top = "\n".join(r.text for r in rows[: max(12, len(rows) // 3)])
    lines = find_lines(rows, totals["net"]["value"])
    if lines and sum(l["net"]["value"] for l in lines) < 0:  # a credit note printed with minus signs
        for l in lines:
            l["net"]["value"], l["qty"]["value"], l["unit_price"]["value"] = (
                -l["net"]["value"],
                abs(l["qty"]["value"]),
                abs(l["unit_price"]["value"]),
            )
    single = {p for p, v in rates if p is not None and v[0]}
    for l in lines:
        l.pop("cut")
        if l["rate"]["value"] is None:
            net, tax = totals["net"]["value"], totals["tax"]["value"]
            fits = [
                r
                for r in ({sum(single)} | single if single else set())
                if net and tax is not None and abs(net * r / 100 - tax) <= Decimal("0.02")
            ]
            if fits:
                l["rate"] = field(fits[0], 0.95)
            elif tax == 0:
                l["rate"] = field(Decimal(0), totals["tax"]["conf"])
    d = dict(
        doc_type=field("CREDIT_NOTE" if CREDIT.search(top) else "ADVANCE" if ADVANCE.search(top) else "INVOICE", 0.9),
        number=find_number(rows),
        issue_date=find_date(rows, month_first(rows, country)),
        currency=field(cur or dollar, 0.97 if cur else 0.8 if dollar else 0),
        supplier_id=sup,
        ent_code=ent,
        order_ref=find_code(rows, r"\bP[O0][ -]?[\dOIl]{4,8}\b", order),
        contract_ref=find_code(rows, r"\bK-[\dOIl]{4,8}\b", contract),
        iban=iban,
        **totals,
    )
    return dict(fields=d, lines=lines, tax_id_printed=printed)
