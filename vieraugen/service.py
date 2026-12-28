"""The approval flow as a LangGraph graph. It pauses for a person and can be resumed later, even after a restart."""
import json
import random
import sqlite3
import time
import uuid
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .alertness import combine, from_behaviour
from .policy import required
from .store import Store
from .text_agent import Unavailable
from .verifier import Verifier, clean, number, rate, same


class DecisionError(ValueError):
    pass


class State(TypedDict, total=False):
    item_id: str
    result: dict
    decision: dict
    status: str


class Service:
    def __init__(self, workflows, data, path=None, clock=time.time, seed=None, text_agent=None):
        self.text_agent = text_agent
        self.clock, self.random = clock, random.Random(seed)
        self.store = Store(path or ":memory:")
        self.verifiers = {}
        for wid, wf in workflows.items():
            self.add_workflow(wf, **data.get(wid, {}))
        if path:
            from langgraph.checkpoint.sqlite import SqliteSaver
            saver = SqliteSaver(sqlite3.connect(f"{path}.flow", check_same_thread=False))
        else:
            saver = InMemorySaver()
        g = StateGraph(State)
        g.add_node("verify", self._verify)
        g.add_node("review", self._review)
        g.add_node("second_review", self._second_review)
        g.add_node("finish", self._finish)
        g.add_edge(START, "verify")
        g.add_edge("verify", "review")
        g.add_conditional_edges("review", lambda s: "second_review" if s["status"] == "waiting_second" else "finish")
        g.add_edge("second_review", "finish")
        g.add_edge("finish", END)
        self.graph = g.compile(checkpointer=saver)

    def add_workflow(self, wf, records=None, history=None, **_):
        self.verifiers[wf["id"]] = Verifier(wf, records, history)

    # graph steps
    def _verify(self, s):
        row = self.store.get(s["item_id"])
        earlier = [json.loads(r["item"]) for r in self.store.rows(
            "SELECT item FROM items WHERE workflow=? AND id!=? AND is_test=0 AND status!='rejected' AND created<=?",
            row["workflow"], row["id"], row["created"])]
        approved = [json.loads(r["item"]) for r in self.store.rows(
            "SELECT item FROM items WHERE workflow=? AND status='approved' AND is_test=0 ORDER BY created", row["workflow"])]
        result = self.verifiers[row["workflow"]].verify(row["item"], earlier, approved)
        extra = json.loads(row["extra"] or "[]")
        if extra:
            result = rate([*extra, *result["findings"]], result["valuable"])
        if row["is_test"]:      # an attention test shows what the agent would have missed
            result = dict(findings=[], score=0, valuable=False, risk="low")
        return {"result": result}

    def _review(self, s):
        d = interrupt("first review")
        waiting = d["approved"] and d["rule"] == "second_person"
        return {"decision": d, "status": "waiting_second" if waiting else "approved" if d["approved"] else "rejected"}

    def _second_review(self, s):
        d = interrupt("second review")
        return {"decision": d, "status": "approved" if d["approved"] else "rejected"}

    def _finish(self, s):
        return {}

    def _config(self, item_id):
        return {"configurable": {"thread_id": item_id}}

    # public actions
    def submit(self, workflow, item, is_test=False, callback_url=None, request_key=None, findings=()):
        """findings: results of a check that ran before, such as the e-invoice check. They can only add risk."""
        if workflow not in self.verifiers:
            raise DecisionError(f"Unknown workflow '{workflow}'.")
        item = {f: item.get(f) for f in self.verifiers[workflow].wf["fields"]}
        item_id, now = uuid.uuid4().hex[:12], self.clock()
        try:
            self.store.run("INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?)", item_id, workflow, json.dumps(item), None,
                           "checking", int(is_test), None, now, request_key, json.dumps(list(findings)))
        except sqlite3.IntegrityError as e:       # the same request was sent twice, for example after a timeout
            first = self.store.rows("SELECT id, workflow, item FROM items WHERE request_key=?", request_key)[0]
            if first["workflow"] != workflow or json.loads(first["item"]) != item:
                raise DecisionError("This request key was already used for a different request.") from e
            return first["id"]
        if callback_url:
            self.store.run("INSERT INTO callbacks(item_id, url) VALUES(?,?)", item_id, callback_url)
        result = self.graph.invoke({"item_id": item_id}, self._config(item_id))["result"]
        self.store.run("UPDATE items SET result=?, status='waiting' WHERE id=?", json.dumps(result), item_id)
        self.store.log(now, item_id, "submitted", {"workflow": workflow, "risk": result["risk"],
                                                   "findings": [f["message"] for f in result["findings"]]})
        return item_id

    def read_text(self, item_id):
        """Let the language model read the free text once. It can add a finding, never remove one."""
        row = self.store.get(item_id)
        verifier, res = self.verifiers[row["workflow"]], row["result"]
        field = verifier.wf.get("text")
        if not self.text_agent or not field or not row["item"].get(field) or "text_check" in res \
                or row["is_test"] or row["status"] not in ("waiting", "waiting_second"):
            return res
        earlier = [json.loads(r["item"]) for r in self.store.rows(
            "SELECT item FROM items WHERE workflow=? AND id!=? AND is_test=0 ORDER BY created DESC LIMIT 5", row["workflow"], item_id)]
        try:
            found = self.text_agent.check(verifier.wf, row["item"], verifier.record_for(row["item"]), earlier[::-1],
                                          self.wrong_warnings(row["workflow"], row["item"][field]))
        except Unavailable as e:
            found = dict(concern="unavailable", reason=str(e))
        if found["concern"] in ("ask", "stop", "hint"):
            note = found["reason"] + (f" ({found['rule']})" if found["rule"] else "")
            res = rate([*res["findings"], dict(severity={"stop": "high", "ask": "medium"}.get(found["concern"], "low"), field=field,
                                              message=note, source="language model")], res["valuable"])
        res["text_check"] = found
        self.store.run("UPDATE items SET result=? WHERE id=?", json.dumps(res), item_id)
        self.store.log(self.clock(), item_id, "text read", {k: found.get(k) for k in ("concern", "reason", "rule")})
        return res

    def wrong_warnings(self, workflow, text, top=3):
        """Warnings of the language model that reviewers marked as wrong, most similar texts first."""
        words = set(clean(text).casefold().split())
        rows = self.store.rows("SELECT text, reason, rule FROM feedback WHERE workflow=? ORDER BY n DESC LIMIT 200", workflow)
        rows = [(len(words & set(r["text"].casefold().split())), r) for r in rows]
        return [r for n, r in sorted(rows, key=lambda x: -x[0]) if n >= 2][:top]

    def mark_wrong(self, item_id, reviewer):
        """A reviewer says that the language model's warning was wrong. The model sees such cases next time."""
        row = self.store.get(item_id)
        read = (row["result"] or {}).get("text_check", {})
        if read.get("concern") not in ("ask", "stop") or not reviewer.strip():
            raise DecisionError("There is no warning of the language model to mark.")
        text = clean(row["item"][self.verifiers[row["workflow"]].wf["text"]])[:500]
        self.store.run("INSERT OR IGNORE INTO feedback(item_id,workflow,rule,text,reason,reviewer,at) VALUES(?,?,?,?,?,?,?)",
                       item_id, row["workflow"], read["rule"], text, read["reason"], reviewer, self.clock())
        self.store.log(self.clock(), item_id, "warning marked as wrong", {"reviewer": reviewer, "rule": read["rule"]})

    def alertness(self, reviewer, signal=None):
        return combine(from_behaviour(self.store.rows(
            "SELECT * FROM decisions WHERE reviewer=? ORDER BY n", reviewer)), signal)

    def rule_for(self, item_id, reviewer, signal=None):
        row = self.store.get(item_id)
        if row["status"] == "waiting_second":
            return "single"
        return required(row["result"]["risk"], self.alertness(reviewer, signal).state)

    def question(self, item_id):
        """A question that can only be answered by looking at the item."""
        row = self.store.get(item_id)
        wf = self.verifiers[row["workflow"]].wf
        rnd = random.Random(item_id)
        fields = [f for f in wf["fields"] if row["item"][f] not in (None, "") and len(str(row["item"][f])) <= 34]
        rnd.shuffle(fields)
        items = [json.loads(r["item"]) for r in self.store.rows("SELECT item FROM items WHERE workflow=? ORDER BY id", row["workflow"])]
        records = list(getattr(self.verifiers[row["workflow"]].records, "rows", {}).values())[:200]
        best = None
        for field in fields:        # use the first field with enough believable wrong answers
            right = str(row["item"][field])
            others = {str(x.get(field)) for x in items + records if x.get(field) not in (None, "")}
            n = number(right)
            if len(others) < 4 and n is not None:
                others |= {str(type(row["item"][field])(v)) if isinstance(row["item"][field], (int, float)) else f"{v:g}"
                           for v in (n + 1, n + 5, n * 2 + 3)}
            others = sorted(o for o in others if not same(o, right))
            if best is None or len(others) > len(best[2]):
                best = (field, right, others)
            if len(others) >= 3:
                break
        if best is None:
            best = (wf["reference"]["key"] if wf.get("reference") else next(iter(wf["fields"])), "empty", [])
        field, right, others = best
        choices = rnd.sample(others, min(3, len(others))) + [right] + (["None of these"] if len(others) < 3 else [])
        rnd.shuffle(choices)
        return {"text": f"What does this item say for '{wf['fields'][field]}'?", "choices": choices, "right": right}

    def decide(self, item_id, reviewer, approved, seconds, answer=None, signal=None):
        reviewer = " ".join(reviewer.split())
        if not reviewer:
            raise DecisionError("A reviewer name is needed.")
        with self.store.lock:
            row = self.store.get(item_id)
            if row["status"] not in ("waiting", "waiting_second"):
                raise DecisionError("This item has already been decided.")
            second = row["status"] == "waiting_second"
            if second and same(reviewer, row["first_reviewer"]):
                raise DecisionError("The second approval must come from a different person.")
            reading = self.alertness(reviewer, signal)
            rule = "single" if second else required(row["result"]["risk"], reading.state)
            wrong = False
            if approved and rule == "check_question":
                if answer is None:
                    raise DecisionError("Answer the check question before approving.")
                wrong = not same(answer, self.question(item_id)["right"])
                if wrong:           # a wrong answer means the item was not read properly
                    rule = "second_person"
            missed = bool(row["is_test"] and approved)
            now = self.clock()
            if not self.store.run("UPDATE items SET status='deciding' WHERE id=? AND status=?", item_id, row["status"]):
                raise DecisionError("This item was decided by someone else a moment ago.")
            if row["is_test"]:      # test cases end here and can never be executed
                status = "test_missed" if approved else "test_caught"
            else:
                try:
                    out = self.graph.invoke(Command(resume={"approved": approved, "rule": rule}), self._config(item_id))
                except Exception:
                    self.store.run("UPDATE items SET status=? WHERE id=?", row["status"], item_id)
                    raise
                status = out["status"]
            self.store.run("UPDATE items SET status=?, first_reviewer=COALESCE(first_reviewer,?) WHERE id=?",
                           status, reviewer, item_id)
            self.store.run("INSERT INTO decisions(item_id,reviewer,approved,seconds,state,rule,test_missed,"
                           "answer_wrong,at) VALUES(?,?,?,?,?,?,?,?,?)", item_id, reviewer, int(approved),
                           max(0.0, float(seconds)), reading.state, rule, int(missed), int(wrong), now)
            if status in ("approved", "rejected"):
                self.store.run("UPDATE callbacks SET done=0, next=0 WHERE item_id=? AND done=-1", item_id)
            self.store.log(now, item_id, "approved" if approved else "rejected",
                           {"reviewer": reviewer, "alertness": reading.state, "rule": rule, "status": status})
            return {"status": status, "rule": rule, "answer_wrong": wrong, "is_test": bool(row["is_test"])}

    def queue(self, reviewer=None):
        rows = self.store.rows("SELECT id,workflow,status,first_reviewer FROM items "
                               "WHERE status IN ('waiting','waiting_second') ORDER BY created, rowid")
        return [r for r in rows if not (reviewer and r["status"] == "waiting_second"
                                        and same(r["first_reviewer"], reviewer))]
