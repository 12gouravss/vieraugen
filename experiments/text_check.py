"""Test the language-model agent on 36 hand-written texts: 18 with a hidden problem, 18 harmless.

Needs LLM_API_KEY. The texts were written before the first run and are not used in the prompt.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vieraugen.setup import build                       # noqa: E402
from vieraugen.text_agent import TextAgent, Unavailable  # noqa: E402


def run(agent, progress=lambda share: None):
    svc, samples = build()
    cases, rows = json.loads((ROOT / "experiments" / "text_cases.json").read_text()), []
    for n, case in enumerate(cases):
        verifier = svc.verifiers[case["workflow"]]
        item = {**samples[case["workflow"]][n], "note": case["text"]}
        rules_only = bool(verifier.verify(item)["findings"])
        try:
            out = agent.check(verifier.wf, item, verifier.record_for(item))
        except Unavailable as e:
            out = dict(concern="unavailable", reason=str(e))
        rows.append({**case, "rules_only": rules_only, "concern": out["concern"], "reason": out.get("reason", ""), "rule": out.get("rule", "")})
        progress((n + 1) / len(cases))
    done = [r for r in rows if r["concern"] != "unavailable"]
    bad, good = [r for r in done if r["problem"]], [r for r in done if not r["problem"]]
    return dict(model=agent.model, answered=len(done), total=len(rows), problems=len(bad), harmless=len(good), tokens=agent.tokens,
                found=sum(r["concern"] != "none" for r in bad), false_alarms=sum(r["concern"] != "none" for r in good), rows=rows)


if __name__ == "__main__":
    agent = TextAgent.from_settings()
    if not agent:
        sys.exit("Set LLM_API_KEY first.")
    result = run(agent)
    (ROOT / "experiments" / "text_results.json").write_text(json.dumps(result, indent=1))
    print({k: v for k, v in result.items() if k != "rows"})
