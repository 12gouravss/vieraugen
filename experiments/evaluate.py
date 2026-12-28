"""Two evaluations. 1) What the verifying agent finds. 2) A SIMULATION of how review rules cope with tiredness.

The reviewer numbers in part 2 are assumptions, not measurements. They will be replaced by a user study.
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vieraugen.demo_data import Demo          # noqa: E402
from vieraugen.policy import required         # noqa: E402
from vieraugen.verifier import Verifier       # noqa: E402
from vieraugen.workflows import load_all      # noqa: E402

# assumed chance that a reviewer approves a bad item: (agent warned, agent said nothing)
MISS = {"alert": (0.05, 0.30), "tired": (0.25, 0.65)}


def items(seeds=5, normal=300, each=30):
    """Fresh data for every seed. Returns workflow, kind, risk and whether anything was found."""
    out, flows = [], load_all()
    for seed in range(100, 100 + seeds):
        demo = Demo(seed)
        for w, wf in ((w, flows[w]) for w in sorted(Demo.KINDS)):
            v = Verifier(wf, demo.records[w], demo.history(w))
            first = demo.normal(w)
            for kind in [None] * normal + [k for k in Demo.KINDS[w] for _ in range(each)]:
                r = v.verify(demo.bad(w, kind) if kind else demo.normal(w), [first])
                out.append((w, kind, r["risk"], bool(r["findings"])))
    return out


def detection(data):
    table = {}
    for w, kind, _, found in data:
        n, k = table.get((w, kind or "normal"), (0, 0))
        table[(w, kind or "normal")] = (n + 1, k + found)
    return [dict(workflow=w, kind=k, items=n, flagged=f, share=round(f / n, 3)) for (w, k), (n, f) in sorted(table.items())]


def simulate(data, rule, detector, rng, n=400, bad_share=0.1):
    good, bad = [d for d in data if d[1] is None], [d for d in data if d[1]]
    slipped = reviews = bad_n = 0
    for i in range(n):
        tired = rng.random() < i / n                  # tiredness becomes more likely during the session
        is_bad = rng.random() < bad_share
        _, _, risk, found = rng.choice(bad if is_bad else good)
        miss = MISS["tired" if tired else "alert"][0 if found else 1]
        seen = tired if rng.random() < detector else not tired
        need = {"one": "single", "two": "second_person",
                "risk": "second_person" if risk == "high" else "single",
                "vieraugen": required(risk, "tired" if seen else "alert")}[rule]
        reviews += 1
        passed = rng.random() < miss if is_bad else True
        if need == "check_question" and is_bad and passed:
            # the question makes a tired reviewer look again; assumed to work half of the time
            passed = rng.random() >= 0.5
        if need == "second_person" and passed:
            reviews += 1
            passed = rng.random() < MISS["alert"][0 if found else 1] if is_bad else True
        bad_n += is_bad
        slipped += is_bad and passed
    return slipped, bad_n, reviews / n


def study(data, runs=400):
    out = []
    for rule, detector in [("one", 1), ("risk", 1), ("two", 1)] + [("vieraugen", d) for d in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)]:
        rng = random.Random(11)
        res = [simulate(data, rule, detector, rng) for _ in range(runs)]
        out.append(dict(rule=rule, detector=detector, slipped=round(sum(r[0] for r in res) / sum(r[1] for r in res), 4),
                        reviews_per_item=round(sum(r[2] for r in res) / runs, 3)))
    return out


if __name__ == "__main__":
    data = items()
    result = dict(detection=detection(data), simulation=study(data))
    (ROOT / "experiments" / "results.json").write_text(json.dumps(result, indent=1))
    for r in result["detection"]:
        print(f"{r['workflow']:18}{r['kind']:12}{r['flagged']:5}/{r['items']}")
    for r in result["simulation"]:
        print(r)
