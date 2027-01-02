"""Read and check German e-invoices: XRechnung (XML) and ZUGFeRD / Factur-X (PDF with XML inside).

In a ZUGFeRD file the XML is what counts, but people look at the PDF. So the two are compared.
This is not a full validation against EN 16931 and no tax advice. Use the official KoSIT validator for that.
"""
import io
import re
from decimal import Decimal, InvalidOperation

import defusedxml.ElementTree as ET
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .verifier import INSTRUCTION, clean

LIMIT = 15_000_000
XML_NAMES = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml", "order-x.xml")
IBAN = re.compile(r"(?<![A-Z0-9])([A-Z]{2}\d{2}(?:[ \u00a0]?[A-Z0-9]{4}){2,7}(?:[ \u00a0]?[A-Z0-9]{1,3})?)(?![A-Z0-9])")
LENGTH = dict(DE=22, AT=20, CH=21, FR=27, NL=18, BE=16, LU=20, IT=27, ES=24, PL=28, DK=18, GB=22, CZ=24)


class NotAnInvoice(ValueError):
    pass


class NoMachineData(NotAnInvoice):
    """A normal PDF. reader.py can read it with a language model."""


def money(text):
    try:
        out = Decimal(str(text).strip())
    except InvalidOperation:
        return None
    return out if out.is_finite() else None


def valid_iban(text):
    s = re.sub(r"\s", "", str(text)).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", s) or len(s) != LENGTH.get(s[:2], len(s)):
        return False
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1


def ibans_in(text):
    found = set()
    for match in IBAN.findall(text.upper()):
        s = re.sub(r"\s", "", match)
        s = s[:LENGTH.get(s[:2], len(s))]       # the next word can stick to the number in a PDF
        if valid_iban(s):
            found.add(s)
    return found


def amounts_in(text):
    """All amounts with two decimals, in German or English writing."""
    out = set()
    for a in re.findall(r"(?<![\d.,])\d{1,3}(?:[.,' \u00a0\u202f]\d{3})*[.,]\d{2}(?!\d)|(?<![\d.,])\d+[.,]\d{2}(?!\d)", text):
        out.add(Decimal(re.sub(r"\D", "", a[:-3]) + "." + a[-2:]))
    return out


class Node:
    """Find elements by name and path without caring about the many namespace versions."""

    def __init__(self, element):
        self.e = element

    @staticmethod
    def name(e):
        return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""

    def all(self, path):
        level = [self.e]
        for step in path.split("/"):
            level = [c for e in level for c in e if self.name(c) == step]
        return [Node(e) for e in level]

    def text(self, *paths):
        for path in paths:
            for n in self.all(path):
                if n.e.text and n.e.text.strip():
                    return n.e.text.strip()
        return ""


def read_cii(root):
    x = Node(root)
    deal = next(iter(x.all("SupplyChainTradeTransaction") or x.all("SpecifiedSupplyChainTradeTransaction")), None)
    if deal is None:
        raise NotAnInvoice("The XML contains no invoice.")

    def part(name):
        return (deal.all(f"ApplicableHeaderTrade{name}") or deal.all(f"ApplicableSupplyChainTrade{name}") or [Node(ET.fromstring("<none/>"))])[0]

    agree, settle = part("Agreement"), part("Settlement")
    doc = (x.all("ExchangedDocument") or x.all("HeaderExchangedDocument") or [x])[0]
    total = (settle.all("SpecifiedTradeSettlementHeaderMonetarySummation") or settle.all("SpecifiedTradeSettlementMonetarySummation")
             or [Node(ET.fromstring("<none/>"))])[0]
    seller = (agree.all("SellerTradeParty") or [Node(ET.fromstring("<none/>"))])[0]
    ids = [n for r in seller.all("SpecifiedTaxRegistration") for n in r.all("ID")]
    vat = next((n.e.text.strip() for n in ids if n.e.get("schemeID") == "VA" and n.e.text), "")
    lines = [money(line.text("SpecifiedLineTradeSettlement/SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount",
                             "SpecifiedSupplyChainTradeSettlement/SpecifiedTradeSettlementMonetarySummation/LineTotalAmount"))
             for line in deal.all("IncludedSupplyChainTradeLineItem")
             if line.text("AssociatedDocumentLineDocument/LineStatusReasonCode") not in ("GROUP", "INFORMATION")]
    return dict(
        invoice_no=doc.text("ID"), kind=doc.text("TypeCode"), date=doc.text("IssueDateTime/DateTimeString"),
        supplier=seller.text("Name", "SpecifiedLegalOrganization/TradingBusinessName"),
        supplier_id=vat or next((n.e.text.strip() for n in ids if n.e.text), ""),
        order_no=agree.text("BuyerOrderReferencedDocument/IssuerAssignedID", "BuyerOrderReferencedDocument/ID"),
        currency=settle.text("InvoiceCurrencyCode"),
        iban=settle.text("SpecifiedTradeSettlementPaymentMeans/PayeePartyCreditorFinancialAccount/IBANID"),
        line_total=money(total.text("LineTotalAmount")), charges=money(total.text("ChargeTotalAmount")) or Decimal(0),
        allowances=money(total.text("AllowanceTotalAmount")) or Decimal(0), net=money(total.text("TaxBasisTotalAmount")),
        tax=next((money(n.e.text) for n in total.all("TaxTotalAmount")
                  if n.e.get("currencyID") in (None, settle.text("InvoiceCurrencyCode"))), None),
        gross=money(total.text("GrandTotalAmount")), prepaid=money(total.text("TotalPrepaidAmount")) or Decimal(0),
        # the smallest profile leaves out advance payments, so the amount to pay cannot be checked there
        short=not total.text("LineTotalAmount") and not total.text("TotalPrepaidAmount"),
        rounding=money(total.text("RoundingAmount")) or Decimal(0), due=money(total.text("DuePayableAmount")), lines=lines,
        note=" ".join([n.text("Content") for n in doc.all("IncludedNote")] + [n.text("Description") for n in settle.all("SpecifiedTradePaymentTerms")]))


def read_ubl(root):
    x = Node(root)
    if Node.name(root) not in ("Invoice", "CreditNote"):
        raise NotAnInvoice("The XML contains no invoice.")
    credit = Node.name(root) == "CreditNote"
    total = (x.all("LegalMonetaryTotal") or [Node(ET.fromstring("<none/>"))])[0]
    seller = (x.all("AccountingSupplierParty/Party") or [Node(ET.fromstring("<none/>"))])[0]
    currency = x.text("DocumentCurrencyCode")
    # German extension: amounts collected for other companies are added to the amount to pay
    others = sum((money(n.e.text) or Decimal(0) for path in ("PrepaidPayment/PaidAmount", "CollectionInvoiceLine/TaxInclusiveLineExtensionAmount",
                                                            "CollectionCreditNoteLine/TaxInclusiveLineExtensionAmount") for n in x.all(path)), Decimal(0))
    return dict(
        invoice_no=x.text("ID"), kind=x.text("CreditNoteTypeCode" if credit else "InvoiceTypeCode"), date=x.text("IssueDate"),
        supplier=seller.text("PartyLegalEntity/RegistrationName", "PartyName/Name"),
        supplier_id=seller.text("PartyTaxScheme/CompanyID", "PartyLegalEntity/CompanyID"),
        order_no=x.text("OrderReference/ID"), currency=currency, iban=x.text("PaymentMeans/PayeeFinancialAccount/ID"),
        line_total=money(total.text("LineExtensionAmount")), charges=money(total.text("ChargeTotalAmount")) or Decimal(0),
        allowances=money(total.text("AllowanceTotalAmount")) or Decimal(0), net=money(total.text("TaxExclusiveAmount")),
        tax=next((money(n.e.text) for t in x.all("TaxTotal") for n in t.all("TaxAmount") if n.e.get("currencyID") in (None, currency)), None),
        gross=money(total.text("TaxInclusiveAmount")), prepaid=(money(total.text("PrepaidAmount")) or Decimal(0)) - others,
        rounding=money(total.text("PayableRoundingAmount")) or Decimal(0), due=money(total.text("PayableAmount")),
        lines=[money(n.text("LineExtensionAmount")) for n in x.all("CreditNoteLine" if credit else "InvoiceLine")],
        note=" ".join([n.e.text or "" for n in x.all("Note")] + [n.e.text or "" for n in x.all("PaymentTerms/Note")]))


def read_xml(data):
    try:
        root = ET.fromstring(data)
    except Exception as e:  # noqa: BLE001  broken XML and forbidden entities raise many types
        raise NotAnInvoice("The XML cannot be read safely.") from e
    if "CBFBUY" in root.tag:
        raise NotAnInvoice("This is a draft format from before ZUGFeRD 1.0, which is no longer used.")
    out = read_cii(root) if Node.name(root) in ("CrossIndustryInvoice", "CrossIndustryDocument") else read_ubl(root)
    out["all_ibans"] = ibans_in("\n".join(e.text for e in root.iter() if e.text))
    return out


def read(data):
    """Returns the invoice as a dictionary. 'visible' is the text of the PDF, or None for pure XML."""
    if len(data) > LIMIT:
        raise NotAnInvoice("The file is larger than 15 MB.")
    if not data.lstrip()[:5].startswith(b"%PDF"):
        return {**read_xml(data), "format": "XML", "visible": None}
    try:
        pdf = PdfReader(io.BytesIO(data))
        files = {name.lower(): content for name, content in pdf.attachments.items()}
        visible = "\n".join(p.extract_text() or "" for p in pdf.pages[:50])
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, RecursionError, NotImplementedError) as e:
        raise NotAnInvoice("The PDF cannot be read.") from e
    inside = next((files[n] for n in XML_NAMES if n in files), None) or next((v for k, v in files.items() if k.endswith(".xml")), None)
    if not inside:
        raise NoMachineData("This is a normal PDF without machine-readable data, so it is not an e-invoice.")
    return {**read_xml(inside[0]), "format": "PDF with XML", "visible": visible}


def check(inv):
    """Returns findings in the same form as the verifying agent."""
    found = []

    def add(severity, field, message):
        found.append(dict(severity=severity, field=field, message=message, source="e-invoice check"))

    for field, label in (("invoice_no", "invoice number"), ("supplier", "supplier"), ("gross", "total amount")):
        if inv[field] in (None, ""):
            add("high", {"gross": "amount"}.get(field, field), f"The {label} is missing in the machine data")
    tolerance = Decimal("0.02")
    net, tax, gross, due = inv["net"], inv["tax"], inv["gross"], inv["due"]
    if None not in (net, gross) and abs(net + (tax or 0) - gross) > tolerance:
        add("high", "amount", f"Net {net} plus tax {tax or 0} is not the total {gross}")
    if None not in (gross, due) and not (gross < 0 and due == 0) and not inv.get("short") and abs(gross - inv["prepaid"] + inv["rounding"] - due) > tolerance:
        add("high", "amount", f"The amount to pay ({due}) does not follow from the total ({gross})")
    if inv["lines"] and None not in inv["lines"] and inv["line_total"] is not None \
            and abs(sum(inv["lines"]) - inv["line_total"]) > max(tolerance, Decimal("0.01") * len(inv["lines"])):
        add("high", "amount", f"The lines add up to {sum(inv['lines'])}, not to {inv['line_total']}")
    if None not in (inv["line_total"], net) and abs(inv["line_total"] - inv["allowances"] + inv["charges"] - net) > tolerance:
        add("high", "amount", "Lines, discounts and charges do not give the net amount")
    if inv["iban"] and re.match(r"[A-Z]{2}\d{2}", inv["iban"]) and not valid_iban(inv["iban"]):
        add("high", "iban", "The bank account number is not valid")
    if INSTRUCTION.search(clean(inv["note"] + " " + (inv["visible"] or ""))):
        add("high", "note", "The invoice tries to give the AI instructions")
    if inv["visible"] is not None:
        compare(inv, add)
    return found


def compare(inv, add):
    """Does the PDF that people see say the same as the data that is booked?"""
    text = clean(inv["visible"])
    if len(text) < 40:
        add("medium", "note", "The PDF has no readable text, so please compare it with the machine data yourself")
        return
    packed = re.sub(r"\s", "", text).casefold()
    if inv["invoice_no"] and re.sub(r"\s", "", inv["invoice_no"]).casefold() not in packed:
        add("high", "invoice_no", f"The PDF does not show the invoice number {inv['invoice_no']} from the machine data")
    shown = amounts_in(inv["visible"]) | amounts_in(text)
    wanted = {abs(a) for a in (inv["gross"], inv["due"]) if a is not None}
    if wanted and shown and not wanted & {a for a in shown}:
        add("high", "amount", f"The PDF does not show the total {inv['gross']} from the machine data")
    others = (ibans_in(inv["visible"]) | ibans_in(text)) - inv["all_ibans"]
    if others and inv["iban"]:
        add("high", "iban", f"The PDF shows another bank account ({', '.join(sorted(others))}) than the machine data")
    elif others:
        add("medium", "iban", "The PDF shows a bank account, but the machine data has none to compare it with")


def to_item(inv):
    """The fields that the review desk shows."""
    amount = inv["due"] if inv["due"] is not None else inv["gross"]
    return dict(invoice_no=inv["invoice_no"], supplier=inv["supplier"], supplier_id=inv["supplier_id"] or "not given",
                order_no=inv["order_no"] or "not given", amount=float(amount) if amount is not None else None,
                currency=inv["currency"] or "not given", iban=inv["iban"] or "not given", note=clean(inv["note"])[:1500] or "no text")
