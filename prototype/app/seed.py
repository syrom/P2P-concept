"""Fictional reference data. Account numbers are illustrative; rates carry their legal basis."""

from datetime import date, datetime, timedelta
from decimal import Decimal as D
from typing import Any

from .hrtb import take_people

START = datetime(2026, 11, 2, 8, 0)
D0 = date(2020, 1, 1)

# id, entity, name, address, country, region. The first one of an entity is its default.
SITES = [
    ("FR-LILLE", "FR01", "Lille, head office", "1 rue de l'Exemple, 59000 Lille", "FR", None),
    ("FR-LYON", "FR01", "Lyon, warehouse", "2 rue de l'Exemple, 69000 Lyon", "FR", None),
    ("DE-DUS", "DE01", "Düsseldorf, plant", "Musterstraße 1, 40210 Düsseldorf", "DE", None),
    ("ES-SVQ", "ES01", "Sevilla, workshop", "Calle Ejemplo 1, 41001 Sevilla", "ES", None),
    ("CA-MTL", "CA01", "Montréal, office", "1 rue Exemple, Montréal QC H2X 1Y4", "CA", "QC"),
    ("CA-TOR", "CA01", "Toronto, event store", "1 Example Street, Toronto ON M5H 2N2", "CA", "ON"),
    ("CA-HAL", "CA01", "Halifax, event store", "1 Example Road, Halifax NS B3H 4R2", "CA", "NS"),
    ("US-DAL", "US01", "Dallas, facility", "1 Example Drive, Dallas TX 75201", "US", "TX"),
    ("SG-SIN", "SG01", "Singapore, office", "1 Example Way, Singapore 018956", "SG", None),
]
ENTS = [
    ("FR01", "COMP SA (MOTHER)", True, "FR", None, "EU_VAT", "EUR", False, "FR22000000001"),
    ("DE01", "COMP Deutschland GmbH", False, "DE", None, "EU_VAT", "EUR", False, "DE900000001"),
    ("ES01", "COMP Iberia SL", False, "ES", None, "EU_VAT", "EUR", False, "ESB90000001"),
    ("CA01", "COMP Canada Inc.", False, "CA", "QC", "CA_GST", "CAD", True, "CA900000001RT0001"),
    ("US01", "COMP USA LLC", False, "US", "TX", "US_SALES", "USD", False, "US-00-9000001"),
    ("SG01", "COMP Asia Pte Ltd", False, "SG", None, "OTHER_VAT", "SGD", False, "SG90000001"),
]
FX = {"EUR": "1", "CAD": "0.62", "USD": "0.86", "SGD": "0.67", "GBP": "1.15"}

# group account: name, type, {ENT: [(local, name), ...]}; the first local account is the default. FR01 uses the group number unless listed.
ACCTS = {
    "606300": (
        "Supplies and small equipment",
        "EXPENSE",
        dict(
            FR01=[("606310", "Office supplies"), ("606320", "Small equipment"), ("606330", "Safety equipment")],
            DE01=[("4930", "Bürobedarf"), ("4985", "Werkzeuge und Kleingeräte")],
            ES01=[("6290", "Otros servicios"), ("6020", "Otros aprovisionamientos")],
            X=[("6100", "Supplies"), ("6110", "Small tools")],
        ),
    ),
    "606100": (
        "Energy and water",
        "EXPENSE",
        dict(DE01=[("4240", "Gas, Strom, Wasser")], ES01=[("6280", "Suministros")], X=[("6150", "Utilities")]),
    ),
    "626000": (
        "Post and telephone",
        "EXPENSE",
        dict(DE01=[("4920", "Telefon")], ES01=[("6293", "Comunicaciones")], X=[("6250", "Telephone")]),
    ),
    "613200": ("Property rent", "EXPENSE", dict(DE01=[("4210", "Miete")], ES01=[("6210", "Arrendamientos")], X=[("6300", "Rent")])),
    "613500": (
        "Equipment leasing",
        "EXPENSE",
        dict(
            DE01=[("4810", "Mietleasing"), ("4570", "Leasingfahrzeuge")],
            ES01=[("6211", "Arrendamiento equipos")],
            X=[("6310", "Equipment lease")],
        ),
    ),
    "616000": (
        "Insurance premiums",
        "EXPENSE",
        dict(DE01=[("4360", "Versicherungen")], ES01=[("6250", "Primas de seguros")], X=[("6400", "Insurance")]),
    ),
    "618000": (
        "Books and documentation",
        "EXPENSE",
        dict(DE01=[("4940", "Zeitschriften, Bücher")], ES01=[("6291", "Documentación")], X=[("6450", "Books and subscriptions")]),
    ),
    "622600": (
        "Professional fees",
        "EXPENSE",
        dict(
            DE01=[("4950", "Rechts- und Beratungskosten"), ("4909", "Fremdleistungen")],
            ES01=[("6230", "Servicios profesionales")],
            X=[("6500", "Professional fees")],
        ),
    ),
    "623000": (
        "Advertising and events",
        "EXPENSE",
        dict(DE01=[("4600", "Werbekosten")], ES01=[("6270", "Publicidad")], X=[("6550", "Marketing")]),
    ),
    "651000": (
        "Software subscriptions",
        "EXPENSE",
        dict(DE01=[("4964", "Lizenzen und Konzessionen")], ES01=[("6292", "Software")], X=[("6600", "Software")]),
    ),
    "658000": (
        "Rounding differences",
        "EXPENSE",
        dict(DE01=[("4905", "Sonstige Aufwendungen")], ES01=[("6590", "Otras pérdidas")], X=[("6990", "Rounding")]),
    ),
    "215400": (
        "Industrial equipment",
        "ASSET",
        dict(DE01=[("0210", "Maschinen")], ES01=[("2130", "Maquinaria")], X=[("1520", "Machinery")]),
    ),
    "218300": (
        "Office and IT equipment",
        "ASSET",
        dict(
            DE01=[("0420", "Büroeinrichtung"), ("0490", "Sonstige BGA")],
            ES01=[("2170", "Equipos informáticos")],
            X=[("1530", "IT equipment")],
        ),
    ),
    "409100": (
        "Advances to suppliers",
        "PREPAID",
        dict(DE01=[("1510", "Geleistete Anzahlungen")], ES01=[("4070", "Anticipos a proveedores")], X=[("1410", "Supplier advances")]),
    ),
    "486000": (
        "Prepaid expenses",
        "PREPAID",
        dict(DE01=[("0980", "Aktive Rechnungsabgrenzung")], ES01=[("4800", "Gastos anticipados")], X=[("1400", "Prepaid expenses")]),
    ),
    "401000": (
        "Trade payables",
        "PAYABLE",
        dict(DE01=[("1600", "Verbindlichkeiten aus LuL")], ES01=[("4000", "Proveedores")], X=[("2000", "Accounts payable")]),
    ),
    "404000": (
        "Payables for fixed assets",
        "PAYABLE",
        dict(
            DE01=[("1600A", "Verbindlichkeiten aus LuL, Anlagen")],
            ES01=[("5230", "Proveedores de inmovilizado")],
            X=[("2010", "Accounts payable, capex")],
        ),
    ),
    "467000": (
        "Company card clearing",
        "CLEARING",
        dict(DE01=[("1730", "Kreditkartenabrechnung")], ES01=[("5550", "Partidas pendientes")], X=[("2050", "Card clearing")]),
    ),
    "445660": (
        "Recoverable tax on purchases",
        "TAX",
        dict(
            DE01=[("1576", "Abziehbare Vorsteuer 19 %"), ("1571", "Abziehbare Vorsteuer 7 %"), ("1577", "Vorsteuer § 13b UStG")],
            ES01=[("4720", "IVA soportado")],
            CA01=[("1310", "GST recoverable"), ("1320", "QST recoverable"), ("1330", "HST recoverable")],
            X=[("1300", "Recoverable tax")],
        ),
    ),
    "445620": (
        "Recoverable tax on fixed assets",
        "TAX",
        dict(
            DE01=[("1576A", "Abziehbare Vorsteuer, Anlagen")],
            ES01=[("4721", "IVA soportado, inmovilizado")],
            X=[("1305", "Recoverable tax, capex")],
        ),
    ),
    "445200": (
        "Self-assessed VAT due",
        "TAX",
        dict(DE01=[("1787", "Umsatzsteuer § 13b UStG")], ES01=[("4770", "IVA repercutido")], X=[("2310", "Self-assessed tax due")]),
    ),
    "447100": ("Use tax payable", "TAX", dict(X=[("2320", "Use tax payable")])),
}

# id, name, ent, dept, manager, title, roles beyond requester
PEOPLE = [
    ("philippe", "Philippe Garnier", "FR01", "FR-FIN", None, "Group CFO", ["APPROVER"]),
    ("helene", "Hélène Caron", "FR01", "FR-FIN", None, "Chair of the audit committee", ["APPROVER", "SECOND_APPROVER"]),
    ("isabelle", "Isabelle Roux", "FR01", "FR-OPS", "philippe", "Operations director", ["APPROVER"]),
    ("hugo", "Hugo Martin", "FR01", "FR-OPS", "isabelle", "Operations manager", ["APPROVER"]),
    ("camille", "Camille Laurent", "FR01", "FR-OPS", "hugo", "Site coordinator", []),
    ("luc", "Luc Moreau", "FR01", "FR-FIN", "philippe", "Group controller", ["APPROVER", "CONTROLLER"]),
    ("sofia", "Sofia Benali", "FR01", "FR-PUR", "philippe", "Senior purchaser", ["PURCHASER"]),
    ("marc", "Marc Petit", "FR01", "FR-PUR", "philippe", "Purchaser", ["PURCHASER"]),
    ("claire", "Claire Dubois", "FR01", "FR-FIN", "luc", "AP accountant EU and Asia", ["ACCOUNTANT"]),
    ("yves", "Yves Morel", "FR01", "FR-FIN", "luc", "Head of accounts payable", ["ACCOUNTANT"]),
    ("nadia", "Nadia Fournier", "FR01", "FR-AUD", "philippe", "Head of internal audit", ["SUPERVISOR"]),
    ("karl", "Karl Brandt", "DE01", "DE-OPS", "philippe", "Managing director Germany", ["APPROVER"]),
    ("anna", "Anna Schmidt", "DE01", "DE-OPS", "karl", "Plant manager", ["APPROVER"]),
    ("jonas", "Jonas Weber", "DE01", "DE-OPS", "anna", "Production engineer", []),
    ("lena", "Lena Vogt", "DE01", "DE-OPS", "anna", "Warehouse planner", []),
    ("javier", "Javier Ruiz", "ES01", "ES-OPS", "philippe", "Country manager Spain", ["APPROVER"]),
    ("lucia", "Lucía Torres", "ES01", "ES-OPS", "javier", "Workshop lead", []),
    ("olivier", "Olivier Gagnon", "CA01", "CA-MKT", "philippe", "General manager Canada", ["APPROVER"]),
    ("emilie", "Émilie Tremblay", "CA01", "CA-MKT", "olivier", "Marketing specialist", []),
    ("karen", "Karen Lee", "US01", "US-OPS", "philippe", "President North America", ["APPROVER"]),
    ("david", "David Clark", "US01", "US-OPS", "karen", "Facility manager", ["APPROVER"]),
    ("mia", "Mia Johnson", "US01", "US-OPS", "david", "Facility assistant", []),
    ("ryan", "Ryan Cooper", "US01", "US-OPS", "karen", "AP accountant North America", ["ACCOUNTANT"]),
    ("priya", "Priya Nair", "SG01", "SG-OPS", "philippe", "Country manager Singapore", ["APPROVER"]),
    ("wei", "Wei Tan", "SG01", "SG-OPS", "priya", "Office manager", []),
]
# Pseudonyms from HRTB for the event log: they never change and are never used for another person.
LOG_IDS = {
    "philippe": "HR-CD5B7D",
    "helene": "HR-B3N8PS",
    "isabelle": "HR-MRVQPG",
    "hugo": "HR-AZ4TKF",
    "camille": "HR-4J9XQJ",
    "luc": "HR-68TVYS",
    "sofia": "HR-YVAT65",
    "marc": "HR-5266Z2",
    "claire": "HR-2WZXYY",
    "nadia": "HR-TM9EDJ",
    "yves": "HR-9KDT4W",
    "karl": "HR-MDZXYY",
    "anna": "HR-YCVQW8",
    "jonas": "HR-VA2DHN",
    "lena": "HR-T8W5HT",
    "javier": "HR-2ZGK5F",
    "lucia": "HR-7GXM3K",
    "olivier": "HR-32RW7H",
    "emilie": "HR-D263D2",
    "karen": "HR-Z2KPMZ",
    "david": "HR-5MK83X",
    "mia": "HR-YRWTB2",
    "ryan": "HR-49ZJ6A",
    "priya": "HR-8ABR6P",
    "wei": "HR-ZDERKA",
}
ACCOUNTANT_ENTS = {"claire": ["FR01", "DE01", "ES01", "SG01"], "ryan": ["CA01", "US01"]}
DEPTS = [
    ("FR-OPS", "Operations France", "FR01", "hugo"),
    ("FR-FIN", "Finance", "FR01", "philippe"),
    ("FR-PUR", "Purchasing", "FR01", "philippe"),
    ("FR-AUD", "Internal audit", "FR01", "philippe"),
    ("DE-OPS", "Production Germany", "DE01", "anna"),
    ("ES-OPS", "Operations Spain", "ES01", "javier"),
    ("CA-MKT", "Marketing Canada", "CA01", "olivier"),
    ("US-OPS", "Facilities USA", "US01", "david"),
    ("SG-OPS", "Operations Singapore", "SG01", "priya"),
]
PROJECTS = [
    (
        "P-ATLAS",
        "Atlas: shared planning platform",
        "isabelle",
        [("karl", "Technical, Germany"), ("karen", "Business, North America"), ("priya", "Business, Asia"), ("luc", "Finance")],
    ),
    ("P-NORTH", "North: brand launch Canada", "olivier", [("karen", "Business, North America"), ("luc", "Finance")]),
]

# id, name, country, state, tax id, iban, currency, terms, channel, collects US tax
SUPPLIERS = [
    ("S-BUREAU", "Bureau & Co SAS", "FR", None, "FR11000000001", "FR76 0000 1000 0100 0000 0000 001", "EUR", 45, "PEPPOL", False),
    ("S-SECUR", "Sécurité Pro SARL", "FR", None, "FR11000000002", "FR76 0000 1000 0100 0000 0000 002", "EUR", 30, "PEPPOL", False),
    ("S-ITPLUS", "ITplus France SA", "FR", None, "FR11000000003", "FR76 0000 1000 0100 0000 0000 003", "EUR", 60, "CXML", False),
    ("S-IMMO", "Immo Gestion SA", "FR", None, "FR11000000004", "FR76 0000 1000 0100 0000 0000 004", "EUR", 30, "EMAIL", False),
    ("S-ASSUR", "Assurance Centrale SA", "FR", None, "FR11000000005", "FR76 0000 1000 0100 0000 0000 005", "EUR", 30, "EMAIL", False),
    ("S-ETIQ", "Étiquettes du Rhône SAS", "FR", None, "FR11000000010", "FR76 0000 1000 0100 0000 0000 010", "EUR", 30, "EMAIL", False),
    ("S-CONV", "Convoyeurs du Nord SAS", "FR", None, "FR11000000006", "FR76 0000 1000 0100 0000 0000 006", "EUR", 45, "PEPPOL", False),
    ("S-LOGI", "LogiTech Manutention SA", "FR", None, "FR11000000007", "FR76 0000 1000 0100 0000 0000 007", "EUR", 60, "PEPPOL", False),
    ("S-ENERGIE", "Énergie du Midi SA", "FR", None, "FR11000000008", "FR76 0000 1000 0100 0000 0000 008", "EUR", 30, "EMAIL", False),
    ("S-FONCIER", "Foncière des Quais SA", "FR", None, "FR11000000009", "FR76 0000 1000 0100 0000 0000 009", "EUR", 30, "EMAIL", False),
    ("S-FUNK", "Rheinfunk Telefon AG", "DE", None, "DE000000004", "DE00 1000 0000 0000 0000 04", "EUR", 14, "EMAIL", False),
    ("S-BERATER", "Berater Nord GmbH", "DE", None, "DE000000001", "DE00 1000 0000 0000 0000 01", "EUR", 30, "PEPPOL", False),
    ("S-LEASE", "Stapler Leasing AG", "DE", None, "DE000000002", "DE00 1000 0000 0000 0000 02", "EUR", 14, "EMAIL", False),
    ("S-FORDER", "Fördertechnik Rhein GmbH", "DE", None, "DE000000003", "DE00 1000 0000 0000 0000 03", "EUR", 30, "PEPPOL", False),
    ("S-TALLER", "Talleres Sur SL", "ES", None, "ESB00000001", "ES00 1000 0000 0000 0000 0001", "EUR", 60, "EMAIL", False),
    ("S-AGENCE", "Agence Boréale inc.", "CA", "QC", "CA000000001RT0001", None, "CAD", 30, "EMAIL", False),
    ("S-LONESTAR", "Lone Star Supply Co.", "US", "TX", "US-00-0000001", None, "USD", 30, "CXML", True),
    ("S-PRAIRIE", "Prairie Tools Online", "US", "OK", "US-00-0000002", None, "USD", 0, "EMAIL", False),
    ("S-SENSOR", "Sensor Works Inc.", "US", "CA", "US-00-0000003", None, "USD", 30, "EMAIL", False),
    ("S-LION", "Lion Office Pte Ltd", "SG", None, "SG00000001", None, "SGD", 30, "EMAIL", False),
    ("S-LONDON", "London Research Ltd", "GB", None, "GB000000001", "GB00 TEST 0000 0000 0000 01", "GBP", 30, "EMAIL", False),
]
# Format in which each supplier sends invoices, UBL when not listed. PSFT does not know it, the reader recognises it from the file.
SENDS = {
    **dict.fromkeys(("S-BUREAU", "S-SECUR", "S-IMMO", "S-CONV", "S-ENERGIE", "S-LEASE", "S-FUNK"), "HYBRID_PDF"),
    **dict.fromkeys(("S-BERATER", "S-FORDER"), "CII"),
}
# code, name, supply, treatment, account, tax category, asset class, life, keywords
CATEGORIES = [
    (
        "OFFICE",
        "Office supplies",
        "GOODS",
        "EXPENSE",
        "606300",
        "STANDARD",
        None,
        None,
        "paper pen chair office stationery toner coffee desk papier bureau stylo Stuhl Büro",
    ),
    (
        "SAFETY",
        "Safety and small equipment",
        "GOODS",
        "EXPENSE",
        "606300",
        "STANDARD",
        None,
        None,
        "safety vest glove helmet tool drill screwdriver sécurité gants Handschuhe Werkzeug",
    ),
    ("BOOKS", "Books", "GOODS", "EXPENSE", "618000", "BOOKS", None, None, "book books manual handbook guide livre livres Buch Bücher"),
    (
        "IT_HW",
        "Laptops and IT hardware",
        "GOODS",
        "ASSET",
        "218300",
        "STANDARD",
        "IT_EQUIPMENT",
        36,
        "laptop notebook computer monitor screen docking phone ordinateur écran Rechner",
    ),
    (
        "MACHINE",
        "Machinery",
        "GOODS",
        "ASSET",
        "215400",
        "STANDARD",
        "MACHINERY",
        120,
        "machine conveyor press lathe robot sensor machine convoyeur Maschine Förderband",
    ),
    (
        "CONSULT",
        "Consulting and expert services",
        "SERVICES",
        "EXPENSE",
        "622600",
        "PROF_SERVICE",
        None,
        None,
        "consulting consultant advisory study expert training workshop conseil formation Beratung Schulung",
    ),
    (
        "MARKETING",
        "Marketing and events",
        "SERVICES",
        "EXPENSE",
        "623000",
        "PROF_SERVICE",
        None,
        None,
        "marketing campaign agency event brochure video publicité Kampagne",
    ),
    (
        "SOFTWARE",
        "Software subscriptions",
        "SERVICES",
        "EXPENSE",
        "651000",
        "SOFTWARE",
        None,
        None,
        "software licence license subscription saas cloud logiciel Lizenz",
    ),
    ("RENT", "Property rent", "SERVICES", "EXPENSE", "613200", "RENT", None, None, "rent lease office warehouse loyer Miete"),
    (
        "LEASING",
        "Equipment leasing",
        "SERVICES",
        "EXPENSE",
        "613500",
        "STANDARD",
        None,
        None,
        "leasing forklift vehicle copier chariot Stapler",
    ),
    (
        "ENERGY",
        "Electricity, gas and water",
        "SERVICES",
        "EXPENSE",
        "606100",
        "STANDARD",
        None,
        None,
        "electricity power gas water energy électricité énergie eau Strom Wasser",
    ),
    (
        "TELECOM",
        "Telephone and internet",
        "SERVICES",
        "EXPENSE",
        "626000",
        "STANDARD",
        None,
        None,
        "telephone mobile internet line telecom téléphone Telefon Mobilfunk",
    ),
    ("INSURANCE", "Insurance", "SERVICES", "PREPAID", "616000", "INSURANCE", None, None, "insurance premium cover assurance Versicherung"),
]

CGI = "CGI art. "
# Key: place of supply (country, region), where the supplier is (its country, EU for another member state, OTHER for any other country; region), supply, category.
# Then component, code, treatment, rate, recoverable, legal basis, and dates if the rate has changed. * means any.
TAX: list[tuple[Any, ...]] = [
    ("FR", "*", "FR", "*", "*", "STANDARD", "VAT", "FR-I20", "INPUT", "20", 100, CGI + "278"),
    ("FR", "*", "FR", "*", "*", "PROF_SERVICE", "VAT", "FR-I20", "INPUT", "20", 100, CGI + "278"),
    ("FR", "*", "FR", "*", "*", "SOFTWARE", "VAT", "FR-I20", "INPUT", "20", 100, CGI + "278"),
    ("FR", "*", "FR", "*", "*", "BOOKS", "VAT", "FR-I055", "INPUT", "5.5", 100, CGI + "278-0 bis"),
    ("FR", "*", "FR", "*", "*", "RENT", "VAT", "FR-I20", "INPUT", "20", 100, CGI + "260, 2° (landlord opted for VAT)"),
    ("FR", "*", "FR", "*", "*", "INSURANCE", "VAT", "FR-EX", "EXEMPT", "0", 100, CGI + "261 C, 2°"),
    ("FR", "*", "EU", "*", "SERVICES", "PROF_SERVICE", "VAT", "FR-RC20", "REVERSE_CHARGE", "20", 100, CGI + "283-2"),
    ("FR", "*", "EU", "*", "SERVICES", "SOFTWARE", "VAT", "FR-RC20", "REVERSE_CHARGE", "20", 100, CGI + "283-2"),
    ("FR", "*", "EU", "*", "GOODS", "STANDARD", "VAT", "FR-AC20", "ACQUISITION", "20", 100, CGI + "256 bis"),
    ("FR", "*", "OTHER", "*", "GOODS", "STANDARD", "VAT", "FR-IM20", "IMPORT", "20", 100, CGI + "1695"),
    ("DE", "*", "DE", "*", "*", "STANDARD", "VAT", "DE-V19", "INPUT", "19", 100, "UStG § 12 (1)"),
    ("DE", "*", "DE", "*", "*", "PROF_SERVICE", "VAT", "DE-V19", "INPUT", "19", 100, "UStG § 12 (1)"),
    ("DE", "*", "DE", "*", "*", "SOFTWARE", "VAT", "DE-V19", "INPUT", "19", 100, "UStG § 12 (1)"),
    ("DE", "*", "DE", "*", "*", "BOOKS", "VAT", "DE-V07", "INPUT", "7", 100, "UStG § 12 (2)"),
    ("DE", "*", "EU", "*", "SERVICES", "PROF_SERVICE", "VAT", "DE-RC19", "REVERSE_CHARGE", "19", 100, "UStG § 13b"),
    ("DE", "*", "EU", "*", "GOODS", "STANDARD", "VAT", "DE-AC19", "ACQUISITION", "19", 100, "UStG § 1a"),
    ("ES", "*", "ES", "*", "*", "STANDARD", "VAT", "ES-S21", "INPUT", "21", 100, "LIVA art. 90"),
    ("ES", "*", "ES", "*", "*", "PROF_SERVICE", "VAT", "ES-S21", "INPUT", "21", 100, "LIVA art. 90"),
    ("ES", "*", "OTHER", "*", "SERVICES", "SOFTWARE", "VAT", "ES-RC21", "REVERSE_CHARGE", "21", 100, "LIVA art. 84"),
    ("US", "TX", "US", "*", "GOODS", "STANDARD", "SALES", "TX-825", "SALES_TAX", "8.25", 0, "Texas Tax Code ch. 151, 321"),
    (
        "US",
        "TX",
        "US",
        "*",
        "SERVICES",
        "PROF_SERVICE",
        "SALES",
        "TX-NT",
        "EXEMPT",
        "0",
        0,
        "Texas Tax Code ch. 151, not a listed taxable service",
    ),
    ("SG", "*", "SG", "*", "*", "STANDARD", "GST", "SG-T9", "INPUT", "9", 100, "GST Act 1993 s. 16"),
    ("SG", "*", "SG", "*", "*", "PROF_SERVICE", "GST", "SG-T9", "INPUT", "9", 100, "GST Act 1993 s. 16"),
]
ETA, NS = "Excise Tax Act s. 165", date(2025, 4, 1)  # Nova Scotia went from 15 % to 14 % on this day
for _cat in (
    "STANDARD",
    "PROF_SERVICE",
):  # one full set of rows per province, https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses/charge-collect-which-rate/calculator.html
    _ca = ("CA", "*", "*", _cat)
    TAX += [
        ("CA", "QC", *_ca, "GST", "CA-GST5", "INPUT", "5", 100, ETA),
        ("CA", "QC", *_ca, "QST", "QC-QST", "INPUT", "9.975", 100, "Act respecting the QST, s. 16"),
        ("CA", "ON", *_ca, "HST", "ON-HST13", "INPUT", "13", 100, ETA),
        ("CA", "NS", *_ca, "HST", "NS-HST15", "INPUT", "15", 100, ETA, D0, NS - timedelta(days=1)),
        ("CA", "NS", *_ca, "HST", "NS-HST14", "INPUT", "14", 100, ETA, NS, None),
    ]
# What a posting needs, under which conditions, and the accounts: purpose, entity, asset or expense, tax code, treatment, payment type, group account, local account.
# The row with the most conditions wins. * means any, and for the local account: the default of the group account in that entity.
POSTING = [
    ("ADVANCE", "*", "*", "*", "*", "*", "409100", "*"),
    ("LOW_VALUE", "*", "*", "*", "*", "*", "606300", "*"),
    ("PREPAID", "*", "*", "*", "*", "*", "486000", "*"),
    ("ROUNDING", "*", "*", "*", "*", "*", "658000", "*"),
    ("TAX_RECOVERABLE", "*", "EXPENSE", "*", "*", "*", "445660", "*"),
    ("TAX_RECOVERABLE", "*", "ASSET", "*", "*", "*", "445620", "*"),
    ("TAX_RECOVERABLE", "DE01", "EXPENSE", "*", "REVERSE_CHARGE", "*", "445660", "1577"),
    ("TAX_RECOVERABLE", "DE01", "EXPENSE", "DE-V07", "*", "*", "445660", "1571"),
    ("TAX_RECOVERABLE", "CA01", "EXPENSE", "QC-QST", "*", "*", "445660", "1320"),
    ("TAX_RECOVERABLE", "CA01", "EXPENSE", "ON-HST13", "*", "*", "445660", "1330"),
    ("TAX_RECOVERABLE", "CA01", "EXPENSE", "NS-HST15", "*", "*", "445660", "1330"),
    ("TAX_RECOVERABLE", "CA01", "EXPENSE", "NS-HST14", "*", "*", "445660", "1330"),
    ("TAX_DUE", "*", "*", "*", "*", "*", "445200", "*"),
    ("TAX_DUE", "*", "*", "*", "USE_TAX", "*", "447100", "*"),
    ("PAYABLE", "*", "EXPENSE", "*", "*", "*", "401000", "*"),
    ("PAYABLE", "*", "ASSET", "*", "*", "*", "404000", "*"),
    ("PAYABLE", "*", "EXPENSE", "*", "*", "CARD", "467000", "*"),
    ("PAYABLE", "*", "ASSET", "*", "*", "CARD", "467000", "*"),
]
POLICIES = [
    ("RFQ_THRESHOLD_EUR", 50000, "Sourcing event needed from this net amount in EUR without a contract"),
    ("PRICE_TOL_PCT", 2, "Accepted price difference in percent"),
    ("PRICE_TOL_EUR", 50, "Accepted price difference per line in EUR"),
    ("AUTO_POST_EUR", 2000, "Clean invoices up to this gross amount in EUR post without review"),
    ("ASSET_MIN_EUR", 500, "Unit price in EUR below which an asset category is expensed"),
    ("CATALOGUE_TOL_PCT", 3, "Supplier price changes up to this percentage are accepted automatically"),
    ("TAX_TOL", "0.05", "Accepted difference between the tax on an invoice and the tax rules, in invoice currency"),
    ("TERMS_MAX_DAYS", 60, "Longest payment term before an alert is raised"),
    ("SPLIT_WINDOW_DAYS", 30, "Window for the order-splitting control in days"),
    ("VARIABLE_MAX_PCT", 50, "Contracts by use: largest accepted difference from the expected amount that may be agreed, in percent"),
    ("INDEX_MAX_PCT", 10, "Contracts with an index: largest yearly increase an approval may cover, in percent"),
    ("REMIND_DAYS", 3, "Working days without progress until the person who must act is reminded"),
    ("ESCALATE_DAYS", 5, "Working days without progress until the direct manager is informed"),
    ("SUBSTITUTE_MAX_DAYS", 60, "Longest period for which a substitute can be named, in days"),
    ("TEXT_RETENTION_YEARS", 10, "Texts typed by people are deleted this many full years after the year of the log entry"),
]
# Real published values, see the pages at INSEE. code, name, page, (quarter, value, published on)
PUBLISHED = {
    "2025-Q1": date(2025, 6, 24),
    "2025-Q2": date(2025, 9, 23),
    "2025-Q3": date(2025, 12, 16),
    "2025-Q4": date(2026, 3, 24),
    "2026-Q1": date(2026, 6, 24),
    "2026-Q2": date(2026, 9, 23),
}
INDEXES = [
    (
        "ILAT",
        "Indice des loyers des activités tertiaires",
        "https://www.insee.fr/fr/statistiques/serie/001617112",
        ["137.29", "137.15", "137.07", "137.21", "137.42", "138.01"],
    ),
    (
        "ILC",
        "Indice des loyers commerciaux",
        "https://www.insee.fr/fr/statistiques/serie/001532540",
        ["135.87", "136.81", "137.09", "134.62", "135.26"],
    ),
]  # 2026-Q2, 137.16, is left for testers to record
# level, needed above this net total in EUR; the same for every entity at the start
LEVELS = [(1, 0), (2, 25000), (3, 100000)]
BUDGETS = [
    ("FR01", "DPTMT", "FR-OPS", 900000, "OVERRIDE"),
    ("FR01", "DPTMT", "FR-FIN", 200000, "OVERRIDE"),
    ("FR01", "DPTMT", "FR-PUR", 60000, "OVERRIDE"),
    ("FR01", "DPTMT", "FR-AUD", 40000, "OVERRIDE"),
    ("DE01", "DPTMT", "DE-OPS", 90000, "BLOCK"),
    ("ES01", "DPTMT", "ES-OPS", 60000, "OVERRIDE"),
    ("CA01", "DPTMT", "CA-MKT", 40000, "OVERRIDE"),
    ("US01", "DPTMT", "US-OPS", 80000, "OVERRIDE"),
    ("SG01", "DPTMT", "SG-OPS", 25000, "OVERRIDE"),
    ("FR01", "PROJ", "P-ATLAS", 150000, "OVERRIDE"),
    ("CA01", "PROJ", "P-NORTH", 60000, "OVERRIDE"),
]
FRAMEWORKS = [
    (
        "K-IT",
        "IT equipment framework",
        "FR01",
        "S-ITPLUS",
        "marc",
        400000,
        "EUR",
        "API",
        [
            ("LT-14", "Laptop 14 inch, 32 GB", "IT_HW", "1150.00", 5),
            ("MON-27", "Monitor 27 inch", "IT_HW", "289.00", 3),
            ("DOCK-1", "Docking station", "IT_HW", "149.00", 3),
        ],
    ),
    (
        "K-OFFICE",
        "Office supplies framework",
        "FR01",
        "S-BUREAU",
        "marc",
        80000,
        "EUR",
        "MANUAL",
        [
            ("PAP-A4", "Paper A4, box of 5", "OFFICE", "24.50", 2),
            ("CHAIR-E", "Ergonomic chair", "OFFICE", "245.00", 10),
            ("BOOK-PM", "Handbook of project management", "BOOKS", "48.00", 4),
        ],
    ),
    (  # ends soon: shows the reminder of the notice date. No test case buys from it
        "K-PRINT",
        "Labels and forms framework",
        "FR01",
        "S-BUREAU",
        "marc",
        15000,
        "EUR",
        "MANUAL",
        [("LBL-A6", "Shipping labels A6, roll of 500", "OFFICE", "12.80", 3)],
    ),
    (
        "K-US",
        "Facility supplies framework",
        "US01",
        "S-LONESTAR",
        "sofia",
        60000,
        "USD",
        "PUNCHOUT",
        [("GLV-50", "Work gloves, 50 pairs", "SAFETY", "185.00", 3), ("LAD-8", "Step ladder", "SAFETY", "139.00", 4)],
    ),
]


def load(db):
    for e in ENTS:
        db.ins(
            "ent",
            **dict(zip("ent_code name is_mother country state_province tax_regime currency proj_code_mandatory tax_id".split(), e)),
            psft_business_unit=e[0][:2] + "0" + e[0][2:],
        )
    for ga, (name, typ, local) in ACCTS.items():
        db.ins("group_acct", group_acct=ga, name=name, acct_type=typ)
        for e in ENTS:
            rows = local.get(e[0]) or ([(ga, name)] if e[0] == "FR01" else local.get("X") or [(ga, name)])
            for i, (la, ln) in enumerate(rows):
                db.ins("local_acct", ent_code=e[0], local_acct=la, name=ln, group_acct=ga, is_default=i == 0)
    for i, x in enumerate(SITES):
        db.ins(
            "site",
            **dict(zip("site_id ent_code name address country region".split(), x)),
            is_default=x[1] not in {y[1] for y in SITES[:i]},
            active=True,
        )
    all_ents = [e[0] for e in ENTS]
    for e in all_ents:
        for n, above in LEVELS:
            db.ins("approval_level", ent_code=e, level=n, above_eur=D(above), valid_from=D0, valid_to=None)
    take_people(
        db,
        [
            dict(person_id=pid, name=name, ent_code=ent, dptmt_code=dept, manager_id=mgr, job_title=title, active=True, log_id=LOG_IDS[pid])
            for pid, name, ent, dept, mgr, title, _ in PEOPLE
        ],
    )
    for pid, _, ent, _, _, _, roles in PEOPLE:
        db.ins("role_assignment", person_id=pid, role="REQUESTER", ent_code=ent)
        for r in roles:
            scope = {"ACCOUNTANT": ACCOUNTANT_ENTS.get(pid), "APPROVER": [ent]}.get(r) or all_ents
            for e in scope:
                db.ins("role_assignment", person_id=pid, role=r, ent_code=e)
    for d in DEPTS:
        db.ins("dptmt", **dict(zip("dptmt_code name ent_code manager_id".split(), d)))
    for code, name, owner, approvers in PROJECTS:
        db.ins("project", proj_code=code, name=name, owner_id=owner, active=True)
        for p, resp in approvers:
            db.ins("project_approver", proj_code=code, person_id=p, responsibility=resp)
    db.ins(
        "delegation",
        delegation_id=db.next_id("SB"),
        task="APPROVAL",
        delegator_id="david",
        delegate_id="karen",
        valid_from=date(2026, 11, 2),
        valid_to=date(2026, 12, 31),
        named_by="david",
        status="ACTIVE",
        created_at=datetime(2026, 10, 28, 9, 0),
        changed_at=datetime(2026, 10, 29, 9, 0),
    )
    for c, r in FX.items():
        db.ins("fx_rate", currency=c, rate_date=D0, eur_per_unit=D(r))
    for s in SUPPLIERS:
        db.ins(
            "supplier",
            **dict(
                zip(
                    "supplier_id name country state_province tax_id iban currency payment_terms_days order_channel charges_us_tax".split(),
                    s,
                )
            ),
            active=True,
        )
    for c in CATEGORIES:
        place = "SITE" if c[2] == "GOODS" or c[0] in ("RENT", "ENERGY") else "ENTITY"
        db.ins(
            "category",
            **dict(
                zip("category_code name supply_type treatment group_acct tax_category asset_class useful_life_months keywords".split(), c)
            ),
            place_of_supply=place,
        )
    for i, t in enumerate(TAX, 1):
        row = dict(
            zip(
                "place_country place_region supplier_from supplier_region supply_type tax_category component tax_code treatment rate recoverable_pct legal_ref valid_from valid_to".split(),
                (*t, D0, None)[:14],
            )
        )
        row["rate"] = D(row["rate"])
        db.ins("tax_rule", rule_id=f"TR-{i:03d}", **row)
    for i, t in enumerate(POSTING, 1):
        db.ins(
            "posting_rule",
            rule_id=f"PO-{i:02d}",
            **dict(zip("purpose ent_code line_kind tax_code treatment payment_type group_acct local_acct".split(), t)),
        )
    for k, v, d in POLICIES:
        db.ins("policy", policy_key=k, num_value=D(v), description=d)
    for b in BUDGETS:
        for year in (2026, 2027):
            db.ins(
                "budget",
                budget_id=f"B-{b[2]}-{year}",
                ent_code=b[0],
                dimension=b[1],
                code=b[2],
                fiscal_year=year,
                amount_eur=D(b[3]),
                overrun_policy=b[4],
            )
    for code, name, url, values in INDEXES:
        db.ins("price_index", index_code=code, name=name, publisher="INSEE", source_url=url)
        for (period, day), v in zip(PUBLISHED.items(), values):
            db.ins("index_value", index_code=code, period=period, index_value=D(v), published_on=day, recorded_by=None)
    for cid, title, ent, sup, owner, ceiling, cur, source, items in FRAMEWORKS:
        db.ins(
            "contract",
            contract_id=cid,
            contract_type="FRAMEWORK",
            title=title,
            ent_code=ent,
            supplier_id=sup,
            owner_id=owner,
            category_code=None,
            dptmt_code=None,
            currency=cur,
            ceiling_amount=D(ceiling),
            price_model="FIXED",
            start_date=date(2026, 1, 1),
            end_date=date(2027, 1, 31) if cid == "K-PRINT" else date(2028, 12, 31),
            notice_days=60,
            payment_type="STANDARD",
            mandate_ref=None,
            ifrs16_scope=False,
            status="ACTIVE",
        )
        db.ins(
            "catalogue",
            catalogue_id="CAT-" + cid[2:],
            contract_id=cid,
            name=title.replace("framework", "catalogue"),
            source=source,
            last_sync=datetime(2026, 10, 30, 6, 0),
        )
        for sku, name, cat, price, lead in items:
            db.ins(
                "catalogue_item",
                item_id=sku,
                catalogue_id="CAT-" + cid[2:],
                sku=sku,
                name=name,
                category_code=cat,
                unit="each",
                price=D(price),
                currency=cur,
                lead_days=lead,
                active=True,
            )
    db.set_state("now", START.isoformat())
