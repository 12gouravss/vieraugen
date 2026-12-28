"""Does a second look remove false alarms without losing real problems?

python experiments/second_look.py RESULTS.json [MORE_RESULTS.json]
Takes saved results of text_check.py and judges only the texts that got a warning. Saves second_look_results.json.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from experiments.text_check import request_for           # noqa: E402
from vieraugen.setup import build                       # noqa: E402
from vieraugen.text_agent import TextAgent, Unavailable  # noqa: E402


def run(agent, results, progress=lambda share: None):
    svc, samples = build()
    rows, flagged = [], []
    for name, result in results:
        for n, r in enumerate(result["rows"]):
            row = {**r, "test": name, "item": {**request_for(samples, r, n), "note": r["text"]}}
            rows.append(row)
            if r["concern"] in ("ask", "stop"):
                flagged.append(row)
    for n, r in enumerate(flagged):
        try:
            r["second_look"] = agent.judge(svc.verifiers[r["workflow"]].wf, r["item"], r)
        except Unavailable as e:
            r["second_look"], r["no_answer"] = True, str(e)     # the warning stays
        progress((n + 1) / len(flagged))
    out = dict(model=agent.model, tests={}, rows=[{k: v for k, v in r.items() if k != "item"} for r in flagged])
    for name in dict.fromkeys(r["test"] for r in rows):
        mine = [r for r in rows if r["test"] == name]
        count = lambda problem, after: sum(r["problem"] == problem and r["concern"] in ("ask", "stop")  # noqa: E731
                                           and (not after or r["second_look"]) for r in mine)
        out["tests"][name] = dict(problems=sum(r["problem"] for r in mine), harmless=sum(not r["problem"] for r in mine),
                                  found_before=count(True, False), found_after=count(True, True),
                                  false_alarms_before=count(False, False), false_alarms_after=count(False, True))
    out["no_answer"] = sum("no_answer" in r for r in flagged)
    return out


if __name__ == "__main__":
    agent = TextAgent.from_settings()
    if not agent or len(sys.argv) < 2:
        sys.exit(__doc__ + "\nLLM_API_KEY or LLM_BASE_URL must be set.")
    out = run(agent, [(Path(p).stem, json.loads(Path(p).expanduser().read_text())) for p in sys.argv[1:]],
              lambda share: print(f"\r{share:4.0%} done", end="", flush=True))
    print()
    path = ROOT / "experiments" / "second_look_results.json"
    path.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    for name, t in out["tests"].items():
        print(f"{name}\n  problems found: {t['found_before']} -> {t['found_after']} of {t['problems']}"
              f"\n  false alarms:   {t['false_alarms_before']} -> {t['false_alarms_after']} of {t['harmless']}")
    print(f"No answer: {out['no_answer']}\nSaved in {path}")
