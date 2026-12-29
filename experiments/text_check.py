"""Test the language-model agent on 36 hand-written texts: 18 with a hidden problem, 18 harmless.

Needs LLM_API_KEY, or LLM_BASE_URL for a model on your own computer.
--retry repeats only the texts that got no answer last time. Answers that exist are never asked again.
The texts were written before the first run and are not used in the prompt.
The company rules are compared one by one when the first look finds nothing. The result shows both, with and without that.
--no-rules switches it off, which is faster.
--cases FILE.csv tests other texts. Columns: workflow, text, problem (yes or no),
and if wanted request (number of the demo request it belongs to) and language. Saved next to the file as FILE_results.json.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vieraugen.setup import build                       # noqa: E402
from vieraugen.text_agent import TextAgent, Unavailable  # noqa: E402


def read_cases(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = []
    for n, r in enumerate(rows, 2):
        workflow, text, problem = ((r.get(k) or "").strip() for k in ("workflow", "text", "problem"))
        if workflow not in ("supplier_payment", "customer_refund", "access_request") or not text or problem.lower() not in ("yes", "no"):
            sys.exit(f"Line {n}: needs a known workflow, a text, and yes or no for problem.")
        out.append(dict(workflow=workflow, text=text, problem=problem.lower() == "yes",
                        **{k: r[k].strip() for k in ("request", "language") if (r.get(k) or "").strip()}))
    return out


def request_for(samples, case, n):
    """The demo request that a text belongs to. Without a number, the next one in the list is used."""
    if "request" not in case:
        return samples[case["workflow"]][n % 40]
    return next(i for i in samples[case["workflow"]] if case["request"] in i.values())


def groups(rows):
    """Counts per workflow and language, to see where the mistakes are."""
    out = {}
    for r in rows:
        for name in (r["workflow"], r.get("language")):
            if name and r["concern"] != "unavailable":
                g = out.setdefault(name, dict(problems=0, found=0, harmless=0, false_alarms=0))
                warned = r["concern"] in ("ask", "stop")
                g["problems" if r["problem"] else "harmless"] += 1
                g["found" if r["problem"] else "false_alarms"] += warned
    return out


def run(agent, progress=lambda share: None, before=None, cases=None):
    """before: an earlier result. Only its unanswered texts are asked again."""
    kept = {r["text"]: r for r in (before or {}).get("rows", []) if r["concern"] != "unavailable"}
    svc, samples = build()
    cases, rows = cases or json.loads((ROOT / "experiments" / "text_cases.json").read_text()), []
    for n, case in enumerate(cases):
        if case["text"] in kept:
            rows.append(kept[case["text"]])
            progress((n + 1) / len(cases))
            continue
        verifier = svc.verifiers[case["workflow"]]
        item = {**request_for(samples, case, n), "note": case["text"]}
        rules_only = bool(verifier.verify(item)["findings"])
        try:
            out = agent.check(verifier.wf, item, verifier.record_for(item))
        except Unavailable as e:
            out = dict(concern="unavailable", reason=str(e))
        rows.append({**case, "rules_only": rules_only, "concern": out["concern"], "reason": out.get("reason", ""), "rule": out.get("rule", ""),
                     **({"second_look": out["second_look"]} if "second_look" in out else {}),
                     **({"found_by": out["found_by"]} if "found_by" in out else {}), **({"second_run": True} if before else {})})
        progress((n + 1) / len(cases))
    done = [r for r in rows if r["concern"] != "unavailable"]
    bad, good = [r for r in done if r["problem"]], [r for r in done if not r["problem"]]
    warned = lambda some, *how: sum(r["concern"] in how and "found_by" not in r for r in some)  # noqa: E731
    return dict(model=agent.model, rule_check=agent.rule_check, found_without_rules=warned(bad, "ask", "stop"),
                false_alarms_without_rules=warned(good, "ask", "stop"), answered=len(done), total=len(rows), problems=len(bad), harmless=len(good), tokens=agent.tokens + (before or {}).get("tokens", 0),
                answered_first_run=(before or {}).get("answered_first_run", (before or {}).get("answered", len(done))),
                found=sum(r["concern"] in ("ask", "stop") for r in bad), false_alarms=sum(r["concern"] in ("ask", "stop") for r in good),
                found_first_look=sum(r["concern"] in ("hint", "ask", "stop") for r in bad),
                false_alarms_first_look=sum(r["concern"] in ("hint", "ask", "stop") for r in good), rows=rows)


if __name__ == "__main__":
    agent = TextAgent.from_settings()
    if not agent:
        sys.exit("Set LLM_API_KEY first.")
    agent.rule_check = "--no-rules" not in sys.argv
    path, before, cases = ROOT / "experiments" / "text_results.json", None, None
    if "--cases" in sys.argv:
        source = Path(sys.argv[sys.argv.index("--cases") + 1])
        path, cases = source.with_name(source.stem + "_results.json"), read_cases(source)
    if agent.rule_check:
        path = path.with_name(path.name.replace("results", "rules_results"))
    if "--retry" in sys.argv:
        before = json.loads(path.read_text())
        if before["model"] != agent.model:
            sys.exit(f"The saved result is from {before['model']}, not from {agent.model}.")
        print(f"Repeating only the {before['total'] - before['answered']} unanswered texts.")
    print(f"Testing {agent.model} on {len(cases or range(36))} texts. A model on your own computer can take several minutes.")
    result = run(agent, lambda share: print(f"\r{share:4.0%} done", end="", flush=True), before, cases)
    print()
    if result["answered"]:
        path.write_text(json.dumps(result, indent=1))
    if not result["answered"]:
        sys.exit(f"The model gave no usable answer: {result['rows'][0]['reason']}. Is Ollama running and the model name right?")
    print(f"Problems found: {result['found']} of {result['problems']}   (without the second look: {result['found_first_look']})")
    print(f"False alarms:   {result['false_alarms']} of {result['harmless']}   (without the second look: {result['false_alarms_first_look']})")
    if agent.rule_check:
        print(f"Without the rule check: {result['found_without_rules']} problems found, {result['false_alarms_without_rules']} false alarms")
    for name, g in groups(result["rows"]).items():
        print(f"  {name}: {g['found']} of {g['problems']} problems, {g['false_alarms']} of {g['harmless']} false alarms")
    print(f"Unanswered:     {result['total'] - result['answered']}")
    print(f"Saved in {path}")
