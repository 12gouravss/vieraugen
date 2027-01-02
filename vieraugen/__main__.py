"""Create or check your own folder, or check an e-invoice.

python -m vieraugen new my_company      copies the starter folder
python -m vieraugen check my_company    reads everything and reports mistakes
python -m vieraugen invoice FILE        checks one e-invoice (XRechnung or ZUGFeRD) on your computer
                                        a normal PDF is read by a language model, if LLM_BASE_URL or LLM_API_KEY is set
"""
import shutil
import sys
from pathlib import Path

from . import einvoice, reader
from .policies import read
from .setup import from_folder
from .text_agent import TextAgent, Unavailable
from .workflows import ROOT, WorkflowError


def main(args):
    if len(args) != 2 or args[0] not in ("new", "check", "invoice"):
        sys.exit(__doc__)
    if args[0] == "invoice":
        try:
            data = Path(args[1]).read_bytes()
            try:
                inv = einvoice.read(data)
                item, found = einvoice.to_item(inv), einvoice.check(inv)
            except einvoice.NoMachineData:
                agent = TextAgent.from_settings()
                if not agent:
                    raise
                text = reader.text_of(data)
                out = reader.read_with_model(agent, text)
                item, found = reader.to_item(out, text), reader.findings(out, text)
        except (einvoice.NotAnInvoice, Unavailable, OSError) as e:
            sys.exit(f"Problem: {e}")
        for name, value in item.items():
            print(f"{name:12} {value}")
        print("\nNo problem found. This does not replace checking the content." if not found else "\nPlease look at:")
        for f in found:
            print(f"- {f['message']}")
        sys.exit(1 if found else 0)
    folder = Path(args[1])
    if args[0] == "new":
        if folder.exists():
            sys.exit(f"{folder} already exists.")
        shutil.copytree(ROOT / "starter", folder)
        print(f"Created {folder}. Change the files, then run: python -m vieraugen check {folder}")
        return
    try:
        service = from_folder(folder)
    except (WorkflowError, OSError) as e:
        sys.exit(f"Problem: {e}")
    for wid, v in service.verifiers.items():
        rows = len(v.records.rows) if hasattr(v.records, "rows") else 0
        print(f"{wid}: {len(v.wf['checks'])} checks, {rows} records, unusual amounts {'on' if v.model else 'off'}, "
              f"{len(read(wid, folder / 'policies'))} rules")
    print("Everything is readable.")


if __name__ == "__main__":
    main(sys.argv[1:])
