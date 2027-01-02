"""Try the invoice reader on PDFs from other sources, and on PDFs that are no invoices.

git clone --depth 1 https://github.com/invoice-x/invoice2data
LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=qwen2.5:7b python experiments/reader_other_test.py invoice2data

Invoices: the sample PDFs of the open-source project invoice2data. The right values below were read by a person.
Other documents: made-up PDFs in experiments/other_pdfs. The reader should say that they are no invoices.
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "experiments")]
from reader_test import grade  # noqa: E402
from vieraugen import reader  # noqa: E402
from vieraugen.text_agent import TextAgent  # noqa: E402

NAMES = ("supplier", "invoice_no", "date", "net", "tax", "gross", "iban")
RIGHT = {
    "AmazonWebServices": ("Amazon Web Services", "42183017", "2014-08-03", "4.11", "", "4.11", ""),
    "AzureInterior": ("Azure Interior", "INV/2023/03/0008", "2023-03-20", "262.90", "16.94", "279.84", ""),
    "FlipkartInvoice": ("WS Retail Services Pvt. Ltd.", "BLR_WFLD20151000982590", "2015-10-20", "278.61", "40.39", "319.00", ""),
    "NetpresseInvoice": ("NETPRESSE", "2022089083", "2022-11-28", "46.68", "9.34", "56.02", "FR7610107002450061705231739"),
    "QualityHosting": ("QualityHosting AG", "30064443", "2014-05-07", "34.73", "", "34.73", ""),
    "SammyMaystoneLinesTest": ("Sammy Maystone", "invoice_number_1", "2022-01-01", "127.50", "", "127.50", ""),
    "camelot-bol100649863": ("bol.com b.v.", "8587333880016", "2015-10-29", "156.20", "32.80", "189.00", "NL27INGB0000026500"),
    "camelot-example": ("circle.com b.v.", "3906541086000", "2022-04-20", "18.60", "3.90", "22.50", "NL27INGB0000026501"),
    "coolblue1": ("Coolblue B.V.", "993548900", "2014-04-19", "593.36", "124.61", "717.97", "NL50INGB0683251309"),
    "coolblue2": ("Coolblue B.V.", "992288600", "2014-03-29", "4053.67", "851.27", "4904.94", "NL50INGB0683251309"),
    "free_fiber": ("Free", "562044387", "2015-07-02", "24.99", "5.00", "29.99", ""),
    "oyo": ("OYO", "", "2017-12-31", "", "", "1939", ""),
    "saeco": ("", "VF1005193039", "2022-09-08", "41.31", "8.68", "49.99", ""),        # the supplier stands only in a picture
}


def main(folder, part=0, parts=1):
    agent, rows = TextAgent.from_settings(daily_limit=10_000), []
    todo = [(p, RIGHT[p.stem]) for p in sorted(Path(folder).rglob("*.pdf")) if p.stem in RIGHT]
    todo += [(p, None) for p in sorted((ROOT / "experiments" / "other_pdfs").glob("*.pdf"))]
    for path, right in todo[part::parts]:
        text, start = reader.text_of(path.read_bytes()), time.time()
        right = right and {k: reader.amount(v) if k in ("net", "tax", "gross") else v for k, v in zip(NAMES, right, strict=True) if v}
        row = dict(file=path.name, invoice=bool(right))
        ways = dict(rules=reader.read_with_rules(text), **(dict(model=reader.read_with_model(agent, text)) if agent else {}))
        for way, out in ways.items():
            if right:
                row[way] = grade(out["values"], right)
        if agent:
            out = ways["model"]
            row |= dict(seconds=round(time.time() - start, 1), called_other=any(p["field"] == "document" for p in out["problems"]),
                        problems=[p["message"] for p in out["problems"]],
                        mistakes={k: [str(out["values"][k]), str(right[k])] for k, g in row["model"].items() if g != "right"} if right else {})
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    return rows


def summary(rows):
    out = dict(model=os.environ.get("LLM_MODEL"), invoices=sum(r["invoice"] for r in rows), others=sum(not r["invoice"] for r in rows))
    for way in ("rules", "model"):
        g = [x for r in rows for x in r.get(way, {}).values()]
        out[way] = dict(fields=len(g), **{k: g.count(k) for k in ("right", "wrong", "open")})
    out["others_noticed"] = sum(r.get("called_other", False) for r in rows if not r["invoice"])
    out["invoices_called_other"] = sum(r.get("called_other", False) for r in rows if r["invoice"])
    return out


if __name__ == "__main__":
    if sys.argv[1] == "--join":
        result = [r for f in sys.argv[2:] for r in json.loads(Path(f).read_text())]
        result = dict(summary(result), rows=result)
        (ROOT / "experiments" / "reader_other_results.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    else:
        result = main(sys.argv[1], *map(int, sys.argv[2:4]))
        if len(sys.argv) > 4:
            Path(sys.argv[4]).write_text(json.dumps(result, ensure_ascii=False))
    print(json.dumps({k: v for k, v in (result if isinstance(result, dict) else summary(result)).items() if k != "rows"}))
