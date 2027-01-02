"""Test the invoice reader on public sample invoices.

git clone --depth 1 https://github.com/ZUGFeRD/corpus
LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=qwen2.5:7b python experiments/reader_test.py corpus
python experiments/reader_test.py --join parts/*.json      (writes experiments/reader_results.json)

These PDFs carry machine data. The reader never sees it, so it is the answer key and nobody had to type one.
Many sample files show the same invoice in another version of the format. Only one file per invoice is used.
A field counts only if the right value really stands in the PDF.
The invoices are split into two halves. The instructions for the model were written with the first half.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vieraugen import einvoice, reader  # noqa: E402
from vieraugen.text_agent import TextAgent, Unavailable  # noqa: E402

TESTED = ("supplier", "invoice_no", "date", "net", "tax", "gross", "iban")


def answers(inv, text):
    """The right values from the machine data, as far as they stand in the PDF."""
    d = "".join(c for c in inv["date"] if c.isdigit())
    raw = dict(invoice_no=inv["invoice_no"], date=f"{d[:4]}-{d[4:6]}-{d[6:8]}", iban=inv["iban"],
               **{k: f"{inv[k]:.2f}" if inv[k] is not None else "" for k in ("net", "tax", "gross")})
    right = {k: v for k, v in reader.verify(raw, text)[0].items() if k in TESTED and v is not None and v != 0}
    # some samples give two lines, such as a short name and the legal name. Each of them is a right answer
    names = [s.strip() for s in inv["supplier"].splitlines() if s.strip() and not s.startswith("GLN") and reader.packed(s) in reader.packed(text)]
    return right | (dict(supplier="\n".join(names)) if names else {})


def invoices(folder):
    seen = {}
    for path in sorted(Path(folder).rglob("*")):
        if path.suffix.lower() != ".pdf" or "/fail/" in str(path) or any(x in str(path) for x in ("fatturaPA", "/other/", "unstructured", "incoming", "PEPPOL")):
            continue
        data = path.read_bytes()
        try:
            inv, text = einvoice.read(data), reader.text_of(data)
        except einvoice.NotAnInvoice:
            continue
        right = answers(inv, text)
        key = "|".join(str(inv[k]) for k in ("supplier", "invoice_no", "gross"))
        if "gross" in right and "invoice_no" in right and key not in seen:      # otherwise PDF and data are not the same invoice
            seen[key] = dict(file=path.name, text=text, right=right, half="first" if int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % 2 else "second")
    return list(seen.values())


def same(field, got, right):
    if got is None:
        return False
    if field == "supplier":
        a = reader.packed(str(got))
        return any(a == b or (min(len(a), len(b)) >= 6 and (a in b or b in a)) for b in map(reader.packed, str(right).splitlines()))
    if field == "invoice_no":
        return reader.packed(got) == reader.packed(right)
    return got == right


def grade(values, right):
    """right, wrong or open for each field that can be read."""
    return {k: "right" if same(k, values.get(k), v) else "open" if values.get(k) is None else "wrong" for k, v in right.items()}


def unchecked(raw, text):
    """The same answer of the model, but without the check that a value stands in the PDF."""
    out = {k: reader.clean(raw.get(k) or "").strip() or None for k in reader.FIELDS}
    for k in ("net", "tax", "gross"):
        out[k] = reader.amount(out[k])
    out["date"] = (reader.dates_in(out["date"] or "") or [out["date"]])[0]
    out["iban"] = "".join((out["iban"] or "").split()).upper() or None
    return out


def run(folder, half, part, parts):
    agent, rows = TextAgent.from_settings(daily_limit=10_000), []
    for n, x in enumerate(i for i in invoices(folder) if half in (i["half"], "both")):
        if n % parts != part:
            continue
        row = dict(file=x["file"], half=x["half"], rules=grade(reader.read_with_rules(x["text"])["values"], x["right"]))
        if agent:
            start = time.time()
            try:
                one = reader.read_with_model(agent, x["text"], second_try=False)
                row["seconds_one"] = round(time.time() - start, 1)
                two = reader.read_with_model(agent, x["text"]) if one["problems"] else one
                row |= dict(model_alone=grade(unchecked(one["raw"], x["text"]), x["right"]), checked=grade(one["values"], x["right"]),
                            second_try=grade(two["values"], x["right"]), asked=two["asked"], open_problems=[p["message"] for p in two["problems"]],
                            seconds=round(time.time() - start - (row["seconds_one"] if one["problems"] else 0), 1))
                row["mistakes"] = {k: [str(two["values"][k]), str(x["right"][k])] for k, g in row["second_try"].items() if g != "right"}
            except Unavailable as e:
                row["error"] = str(e)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    return rows


def summary(rows):
    out = {}
    for half in ("first", "second"):
        mine, out[half] = [r for r in rows if r["half"] == half], {}
        for way in ("rules", "model_alone", "checked", "second_try"):
            graded = [(k, g) for r in mine for k, g in r.get(way, {}).items()]
            if graded:
                out[half][way] = dict(fields=len(graded), **{g: sum(x == g for _, x in graded) for g in ("right", "wrong", "open")},
                                      by_field={k: [sum(a == k and b == "right" for a, b in graded), sum(a == k for a, _ in graded)] for k in TESTED})
        times = sorted(r["seconds"] for r in mine if "seconds" in r)
        out[half] |= dict(invoices=len(mine), errors=sum("error" in r for r in mine), median_seconds=times[len(times) // 2] if times else None,
                          # the dangerous case: something is wrong and the person gets no special warning about it
                          wrong_without_warning=sum("wrong" in r["second_try"].values() and not r["open_problems"] for r in mine if "second_try" in r),
                          asked_twice=sum(r.get("asked") == 2 for r in mine),
                          invoices_all_right=sum(all(g == "right" for g in r["second_try"].values()) for r in mine if "second_try" in r))
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", nargs="*")
    p.add_argument("--half", default="both")
    p.add_argument("--part", type=int, default=0)
    p.add_argument("--parts", type=int, default=1)
    p.add_argument("--model", default="")
    p.add_argument("--out")
    p.add_argument("--join", nargs="+")
    a = p.parse_args()
    if a.join:
        models = {}
        for f in a.join:
            d = json.loads(Path(f).read_text())
            models.setdefault(d["model"], []).extend(d["rows"])
        result = {m: dict(summary(rows), rows=sorted(rows, key=lambda r: r["file"])) for m, rows in sorted(models.items())}
        (ROOT / "experiments" / "reader_results.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
        for m, r in result.items():
            print(m, json.dumps({h: {k: v for k, v in r[h].items()} for h in ("first", "second")}))
    else:
        rows = run(a.folder[0], a.half, a.part, a.parts)
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            Path(a.out).write_text(json.dumps(dict(model=a.model, rows=rows), ensure_ascii=False))
        print(json.dumps(summary(rows)))
