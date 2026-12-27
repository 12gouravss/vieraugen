"""Create or check your own folder.

python -m vieraugen new my_company      copies the starter folder
python -m vieraugen check my_company    reads everything and reports mistakes
"""
import shutil
import sys
from pathlib import Path

from .policies import read
from .setup import from_folder
from .workflows import ROOT, WorkflowError


def main(args):
    if len(args) != 2 or args[0] not in ("new", "check"):
        sys.exit(__doc__)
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
