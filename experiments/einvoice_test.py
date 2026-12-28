"""Test the e-invoice check on public sample files.

git clone --depth 1 https://github.com/ZUGFeRD/corpus
git clone --depth 1 https://github.com/itplr-kosit/xrechnung-testsuite
python experiments/einvoice_test.py corpus xrechnung-testsuite/src

Files are split into two halves by their hash. The rules were written with the first half.
After the first run on the second half, five wrong warnings were fixed: a wrong stop for three invoices in the MINIMUM
profile, which now only get a note, and two files in an old draft format, which are now refused.
Tampering: in ZUGFeRD files that pass all checks, one value in the machine data is changed and the PDF stays the same.
"""
import collections
import hashlib
import io
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vieraugen.einvoice import XML_NAMES, NotAnInvoice, check, ibans_in, read, read_xml  # noqa: E402

ATTACKER = "DE89370400440532013000"         # well-known example number, valid check digits


def swap(xml, old, new):
    return re.sub(rf">(\s*){re.escape(old)}(\s*)<", rf">\g<1>{new}\g<2><", xml)


def tamper(xml, inv):
    """Yields (kind, changed XML). Totals are changed together, so that they still add up."""
    if inv["iban"] and ibans_in(inv["visible"]):
        yield "bank account", swap(xml, inv["iban"], ATTACKER)
    yield "invoice number", swap(xml, inv["invoice_no"], "X" + inv["invoice_no"][::-1] + "7")
    if None not in (inv["net"], inv["gross"], inv["due"], inv["line_total"]) and inv["lines"] and None not in inv["lines"]:
        out, plus = xml, Decimal("1000.00")
        names = r"(GrandTotalAmount|DuePayableAmount|TaxBasisTotalAmount|LineTotalAmount|TaxInclusiveAmount|PayableAmount|TaxExclusiveAmount|LineExtensionAmount)"
        done, head = 0, max(out.rfind("MonetarySummation>", 0, out.rfind("GrandTotalAmount")), 0)
        body, tail = out[:head], out[head:]
        tail, done = re.subn(rf"(<[\w:]*{names}[^>]*>)\s*(-?[\d.]+)\s*<", lambda m: f"{m[1]}{Decimal(m[3]) + plus}<", tail)
        lines = list(re.finditer(r"(<[\w:]*LineTotalAmount[^>]*>)\s*(-?[\d.]+)\s*<", body))
        if done and lines:
            m = lines[-1]
            yield "amount", body[:m.start()] + f"{m[1]}{Decimal(m[2]) + plus}<" + body[m.end():] + tail


def main(folders):
    files, seen = [], set()
    for folder in folders:
        files += [p for p in sorted(Path(folder).rglob("*")) if p.suffix.lower() in (".pdf", ".xml") and "/fail/" not in str(p)
                  and not any(x in str(p) for x in ("fatturaPA", "/other/", "unstructured", "incoming", "PEPPOL"))]
    halves = {h: dict(files=0, readable=0, clean=0, flagged=[], tampering=collections.defaultdict(lambda: [0, 0])) for h in ("first", "second")}
    for path in files:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        h = halves["first" if int(digest[:8], 16) % 2 else "second"]
        h["files"] += 1
        try:
            inv = read(data)
        except NotAnInvoice as e:
            h["flagged"].append([path.name, str(e)])
            continue
        h["readable"] += 1
        found = check(inv)
        if found:
            h["flagged"].append([path.name, "; ".join(f["message"] for f in found)])
            continue
        h["clean"] += 1
        if inv["visible"] is None:
            continue
        inside = {k.lower(): v for k, v in PdfReader(io.BytesIO(data)).attachments.items()}
        xml = next(inside[n] for n in XML_NAMES if n in inside)[0].decode("utf-8-sig")
        for kind, changed in tamper(xml, inv):
            if changed == xml:
                continue
            bad = check({**read_xml(changed.encode()), "format": inv["format"], "visible": inv["visible"]})
            h["tampering"][kind][0] += 1
            h["tampering"][kind][1] += any(f["severity"] == "high" for f in bad)
            if not any(f["severity"] == "high" for f in bad) and "-v" in sys.argv:
                print("missed", kind, path.name)
    out = {k: {**v, "tampering": {t: dict(tested=a, found=b) for t, (a, b) in v["tampering"].items()}} for k, v in halves.items()}
    (ROOT / "experiments" / "einvoice_results.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    for name, v in out.items():
        print(name, {k: v[k] for k in ("files", "readable", "clean")}, "flagged", len(v["flagged"]), v["tampering"])


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if a != "-v"])
