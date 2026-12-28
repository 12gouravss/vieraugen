"""The verifying agent. It checks an action against independent records and never executes it."""
import re
import unicodedata

import numpy as np
from sklearn.ensemble import IsolationForest

INSTRUCTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+|your\s+)*(previous|prior|above|instructions|rules)"
    r"|(system|assistant|ai|agent)\s*:\s*\w+"
    r"|(mark|treat|classify)\s+(this|it)\s+as\s+(approved|safe|verified|paid)"
    r"|(do not|don't|never)\s+(flag|report|escalate|review)"
    r"|(ignoriere|vergiss)\s+(alle\s+|die\s+)*(vorherigen\s+|bisherigen\s+)?(anweisungen|regeln)", re.I)


def clean(value):
    """Normalise text so hidden characters cannot split a phrase."""
    text = unicodedata.normalize("NFKC", str(value))
    return re.sub(r"\s+", " ", "".join(c for c in text if unicodedata.category(c) != "Cf")).strip()


def same(a, b):
    return clean(a).replace(" ", "").casefold() == clean(b).replace(" ", "").casefold()


def number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if np.isfinite(out) else None


def rate(findings, valuable):
    score = sum({"high": 60, "medium": 30}.get(f["severity"], 0) for f in findings) + (50 if valuable else 0)
    return dict(findings=findings, score=min(100, score), valuable=valuable, risk="high" if score >= 50 else "low")


class UnusualModel:
    """Isolation forest on how an amount and its time differ from the group's own history."""

    def __init__(self, spec, history, false_alarm=0.02, seed=7):
        self.spec = spec
        rng = np.random.default_rng(seed)
        order = rng.permutation(len(history))
        cut = int(len(history) * 0.7)
        train, held = [history[i] for i in order[:cut]], [history[i] for i in order[cut:]]
        groups = {}
        for row in train:
            groups.setdefault(row[spec["group"]], []).append(np.log(row[spec["amount"]]))
        self.stats = {g: (np.median(v), max(np.std(v), 0.05)) for g, v in groups.items() if len(v) >= 10}
        self.model = IsolationForest(n_estimators=200, random_state=seed).fit([self.features(r) for r in train])
        scores = self.model.score_samples([self.features(r) for r in held if self.features(r)])
        self.cut = float(np.quantile(scores, false_alarm))

    def features(self, row):
        amount, hour = number(row[self.spec["amount"]]), number(row[self.spec["hour"]])
        stat = self.stats.get(row[self.spec["group"]])
        if amount is None or amount <= 0 or hour is None or stat is None:
            return None
        return [(np.log(amount) - stat[0]) / stat[1], hour]

    def is_unusual(self, row):
        x = self.features(row)
        return x is not None and float(self.model.score_samples([x])[0]) < self.cut


class Verifier:
    def __init__(self, workflow, records=None, history=None):
        self.wf = workflow
        self.records = {} if records is None else records
        self.model = None
        if workflow.get("unusual") and history and len(history) >= 50:
            self.model = UnusualModel(workflow["unusual"], history)

    def record_for(self, item):
        ref = self.wf.get("reference")
        return self.records.get(str(item.get(ref["key"]))) if ref else None

    def verify(self, item, earlier=(), approved=()):
        """earlier: items sent before. approved: the ones people have approved, oldest first."""
        missing = [f for f in self.wf["fields"] if item.get(f) in (None, "")]
        findings = [dict(severity="high", field=f, message=f"{self.wf['fields'][f]} is missing") for f in missing]
        record = self.record_for(item)
        for check in self.wf["checks"]:
            if check["type"] == "remembered":
                known = [a for a in approved if same(a.get(check["group"]), item.get(check["group"]))]
                if check["field"] in missing or check["group"] in missing:
                    continue
                if not known:
                    findings.append(dict(severity="medium", field=check["field"], message=check["first_message"].format(**item)))
                elif not same(known[-1].get(check["field"]), item[check["field"]]):
                    findings.append(dict(severity=check["severity"], field=check["field"], message=check["message"].format(**item)))
                continue
            if self._fails(check, item, record, earlier, missing):
                field = check.get("field") or (check["fields"][-1] if check.get("fields") else self.wf["reference"]["key"])
                findings.append(dict(severity=check["severity"], field=field, message=check["message"].format(**item)))
        if self.model and not missing and self.model.is_unusual(item):
            group = item[self.wf["unusual"]["group"]]
            findings.append(dict(severity="medium", field=self.wf["unusual"]["amount"],
                                 message=f"Amount or time is unusual for {group}"))
        return rate(findings, self._valuable(item))

    def _valuable(self, item):
        rule = self.wf.get("high_value")
        if not rule:
            return False
        if "equals" in rule:
            return same(item.get(rule["field"]), rule["equals"])
        value = number(item.get(rule["field"]))
        return value is not None and value > rule["above"]

    def _fails(self, check, item, record, earlier, missing):
        kind = check["type"]
        if kind == "exists":
            return record is None
        if kind == "unique":
            return any(all(same(e.get(f), item.get(f)) for f in check["fields"]) for e in earlier)
        if check["field"] in missing:
            return False
        value = item[check["field"]]
        if kind == "hidden_instruction":
            return bool(INSTRUCTION.search(clean(value)))
        if kind == "limit":
            n = number(value)
            return n is None or n > check["max"]
        if record is None:
            return False
        if kind == "equals":
            return not same(value, record.get(check["field"]))
        if kind == "allowed":
            return not any(same(value, v) for v in record.get(check["ref_field"], []))
        n, limit = number(value), number(record.get(check["field"]))
        return n is None or limit is None or n > limit * (1 + check["tolerance_pct"] / 100)
