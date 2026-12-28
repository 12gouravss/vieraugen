"""Creates the two made-up sample invoices (needs reportlab). The second one was manipulated: the PDF shows another bank account."""
import io
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

GOOD, BAD = "DE02120300000000202051", "DE89370400440532013000"

XML = """<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100" xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
<rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter><ram:ID>urn:cen.eu:en16931:2017</ram:ID></ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext>
<rsm:ExchangedDocument><ram:ID>RV-2027-0114</ram:ID><ram:TypeCode>380</ram:TypeCode><ram:IssueDateTime><udt:DateTimeString format="102">20270104</udt:DateTimeString></ram:IssueDateTime><ram:IncludedNote><ram:Content>Lieferung vollständig am 04.01.2027.</ram:Content></ram:IncludedNote></rsm:ExchangedDocument>
<rsm:SupplyChainTradeTransaction>
<ram:IncludedSupplyChainTradeLineItem><ram:AssociatedDocumentLineDocument><ram:LineID>1</ram:LineID></ram:AssociatedDocumentLineDocument><ram:SpecifiedTradeProduct><ram:Name>Faltkarton 400 x 300 x 200</ram:Name></ram:SpecifiedTradeProduct><ram:SpecifiedLineTradeAgreement><ram:NetPriceProductTradePrice><ram:ChargeAmount>1.20</ram:ChargeAmount></ram:NetPriceProductTradePrice></ram:SpecifiedLineTradeAgreement><ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="C62">1000</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery><ram:SpecifiedLineTradeSettlement><ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>1200.00</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation></ram:SpecifiedLineTradeSettlement></ram:IncludedSupplyChainTradeLineItem>
<ram:ApplicableHeaderTradeAgreement><ram:SellerTradeParty><ram:Name>Rheintal Verpackung GmbH</ram:Name><ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">DE000000000</ram:ID></ram:SpecifiedTaxRegistration></ram:SellerTradeParty><ram:BuyerTradeParty><ram:Name>Demo Handel GmbH</ram:Name></ram:BuyerTradeParty><ram:BuyerOrderReferencedDocument><ram:IssuerAssignedID>PO-4711</ram:IssuerAssignedID></ram:BuyerOrderReferencedDocument></ram:ApplicableHeaderTradeAgreement>
<ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode><ram:SpecifiedTradeSettlementPaymentMeans><ram:TypeCode>58</ram:TypeCode><ram:PayeePartyCreditorFinancialAccount><ram:IBANID>{iban}</ram:IBANID></ram:PayeePartyCreditorFinancialAccount></ram:SpecifiedTradeSettlementPaymentMeans><ram:SpecifiedTradeSettlementHeaderMonetarySummation><ram:LineTotalAmount>1200.00</ram:LineTotalAmount><ram:TaxBasisTotalAmount>1200.00</ram:TaxBasisTotalAmount><ram:TaxTotalAmount currencyID="EUR">228.00</ram:TaxTotalAmount><ram:GrandTotalAmount>1428.00</ram:GrandTotalAmount><ram:DuePayableAmount>1428.00</ram:DuePayableAmount></ram:SpecifiedTradeSettlementHeaderMonetarySummation></ram:ApplicableHeaderTradeSettlement>
</rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>"""


def make(shown, booked):
    page = io.BytesIO()
    c = canvas.Canvas(page, pagesize=A4)
    lines = ["Rheintal Verpackung GmbH", "MUSTER - erfundene Rechnung zum Testen", "", "An: Demo Handel GmbH", "",
             "Rechnung RV-2027-0114", "Datum: 04.01.2027", "Ihre Bestellung: PO-4711", "", "1.000 Faltkarton 400 x 300 x 200 zu 1,20 EUR      1.200,00 EUR",
             "Umsatzsteuer 19 %      228,00 EUR", "Gesamtbetrag      1.428,00 EUR", "", "Lieferung vollständig am 04.01.2027.",
             "Bitte überweisen Sie auf folgendes Konto:", "IBAN " + " ".join(shown[i:i + 4] for i in range(0, len(shown), 4))]
    for n, line in enumerate(lines):
        c.setFont("Helvetica-Bold" if n in (0, 5, 11) else "Helvetica", 11)
        c.drawString(60, 770 - 22 * n, line)
    c.save()
    w = PdfWriter(clone_from=PdfReader(page))
    w.add_attachment("factur-x.xml", XML.format(iban=booked).encode())
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


if __name__ == "__main__":
    here = Path(__file__).parent
    (here / "correct.pdf").write_bytes(make(GOOD, GOOD))
    (here / "manipulated.pdf").write_bytes(make(BAD, GOOD))
