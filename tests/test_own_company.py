import shutil
import threading
import time

import pytest
from fastapi.testclient import TestClient

from api import create_app
from vieraugen.setup import from_folder
from vieraugen.workflows import ROOT, WorkflowError
from vieraugen_client import NotApproved, VierAugen


@pytest.fixture
def folder(tmp_path):
    return shutil.copytree(ROOT / "starter", tmp_path / "company")


GOOD = dict(request_no="R-1", customer_id="C-1", customer="Beispiel GmbH", discount=8, reason="Large order")


def test_starter_folder_checks_own_records(folder):
    svc = from_folder(folder)
    check = svc.verifiers["discount_request"].verify
    assert check(GOOD)["findings"] == []
    assert "above the limit" in check({**GOOD, "discount": 12})["findings"][0]["message"]
    assert check({**GOOD, "customer": "Other"})["risk"] == "high"
    assert check({**GOOD, "customer_id": "C-9"})["risk"] == "high"


def test_new_export_is_used_without_restart(folder):
    svc = from_folder(folder)
    path = folder / "records" / "discount_request.csv"
    path.write_text(path.read_text().replace("GmbH,10", "GmbH,20"))
    import os
    os.utime(path, ns=(1, 1))
    assert svc.verifiers["discount_request"].verify({**GOOD, "discount": 18})["findings"] == []


@pytest.mark.parametrize("break_it,words", [
    (lambda f: (f / "records" / "discount_request.csv").unlink(), "is missing"),
    (lambda f: (f / "records" / "discount_request.csv").write_text("customer_id,customer\nC-1,A\n"), "discount"),
    (lambda f: (f / "records" / "discount_request.csv").write_text("customer_id,customer,discount\nC-1,A,1\nC-1,B,2\n"), "twice"),
    (lambda f: (f / "workflows" / "discount_request.yaml").unlink(), "No workflow"),
    (lambda f: (f / "workflows" / "x.yaml").write_text("id: x"), "x.yaml")])
def test_mistakes_are_explained(folder, break_it, words):
    break_it(folder)
    with pytest.raises(WorkflowError, match=words):
        from_folder(folder)


def connected(folder):
    svc = from_folder(folder)
    http = TestClient(create_app(svc, None, "auto", "review", [], None))
    return svc, VierAugen("http://testserver", "auto", http)


def decide_soon(svc, *people, approve=True, seen=None):
    def work():
        for who in people:
            for _ in range(200):
                q = svc.queue(who)
                if q:
                    break
                time.sleep(0.02)
            if seen is not None:
                seen.append(svc.store.get(q[0]["id"])["item"])
            svc.decide(q[0]["id"], who, approve, 5, svc.question(q[0]["id"])["right"])
    t = threading.Thread(target=work)
    t.start()
    return t


def test_function_runs_only_after_approval(folder):
    svc, va = connected(folder)
    done, seen = [], []

    @va.requires_approval("discount_request", timeout=20)
    def give(request_no, customer_id, customer, discount, reason="Large order"):
        done.append(discount)
        return "ok"

    t = decide_soon(svc, "Ana", seen=seen)
    assert give("R-1", "C-1", "Beispiel GmbH", 8) == "ok"
    t.join()
    assert done == [8] and seen[0]["reason"] == "Large order"          # default values are shown too
    t = decide_soon(svc, "Ana", approve=False)
    with pytest.raises(NotApproved, match="rejected"):
        give("R-2", "C-1", "Beispiel GmbH", 50)
    t.join()
    assert done == [8]


def test_no_decision_means_no_action(folder):
    _, va = connected(folder)
    ran = []
    f = va.requires_approval("discount_request", timeout=0)(lambda request_no, customer_id, customer, discount, reason: ran.append(1))
    with pytest.raises(NotApproved, match="in time"):
        f(**GOOD)
    assert not ran


def test_hidden_values_are_refused(folder):
    _, va = connected(folder)
    with pytest.raises(TypeError):
        va.requires_approval("discount_request")(lambda **kw: None)
    with pytest.raises(TypeError):
        va.requires_approval("discount_request")(lambda x: None)({"secret": 1})


def test_check_question_always_has_wrong_answers(folder):
    svc = from_folder(folder)
    for n in range(20):
        q = svc.question(svc.submit("discount_request", {**GOOD, "request_no": f"R-{n}", "discount": n + 1}))
        assert len(set(q["choices"])) == len(q["choices"]) >= 3 and q["right"] in q["choices"]


def test_attention_test_over_the_api(folder):
    svc = from_folder(folder)
    c = TestClient(create_app(svc, None, "auto", "review", [], None))
    bad = {**GOOD, "customer": "Somebody else"}
    assert c.post("/review/attention-test/discount_request", headers={"x-api-key": "auto"}, json=bad).status_code == 401
    i = c.post("/review/attention-test/discount_request", headers={"x-api-key": "review"}, json=bad).json()["id"]
    assert svc.store.get(i)["result"]["findings"] == []
    svc.decide(i, "Ana", True, 3, svc.question(i)["right"])
    assert c.get(f"/actions/{i}", headers={"x-api-key": "auto"}).json()["may_execute"] is False


def test_readme_example_matches_the_starter_folder(folder):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    fields = from_folder(folder).verifiers["discount_request"].wf["fields"]
    assert f"def give_discount({', '.join(fields)}):" in readme
