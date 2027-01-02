import hashlib
import json
import os
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import look
from vieraugen import einvoice, reader
from vieraugen.demo_data import Demo
from vieraugen.policy import TEXT
from vieraugen.service import DecisionError, Service
from vieraugen.setup import open_service
from vieraugen.text_agent import TextAgent, Unavailable
from vieraugen.workflows import WorkflowError, load_all, parse

ROOT = Path(__file__).parent
SHARED = os.environ.get("VIERAUGEN_DB")      # set: work on the same database as the API

st.set_page_config(page_title="VierAugen", page_icon="👀", layout="wide")
st.html(look.CSS)

S = st.session_state


def show(v):
    return "" if v is None else f"{v:,.2f}" if isinstance(v, float) else str(v)


def show_choice(text):
    """Check-question choices are stored as text; show amounts the same way as in the table."""
    try:
        return f"{float(text):,.2f}" if "." in text else text
    except ValueError:
        return text


STAMPS = {"approved": ("ok", "Approved", "The action may run now."), "rejected": ("no", "Rejected", "The action will not run."),
          "waiting_second": ("more", "Second person", "One approval is not enough here. Another person has to look at it too.")}


def setting(name):
    if os.environ.get(name):
        return os.environ[name]
    try:
        return st.secrets.get(name)
    except Exception:  # noqa: BLE001  no secrets file
        return None


@st.cache_resource
def cached_agent(*settings):        # a new key or model in the settings gives a new agent
    return TextAgent.from_settings(setting)


def text_agent():
    return cached_agent(*(setting(name) for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")))


@st.cache_resource
def shared_service():
    return open_service(SHARED, setting)[0]


@st.cache_data
def eeg_data():
    return json.loads((ROOT / "eeg" / "replay.json").read_text()), json.loads((ROOT / "eeg" / "results.json").read_text())


if "svc" not in S and SHARED:
    S.svc, S.flows, S.custom = shared_service(), {}, set()
if "svc" not in S:
    with st.spinner("Preparing the demo company"):
        S.demo, S.flows = Demo(int(time.time())), load_all()
        S.svc = Service(S.flows, {w: dict(records=S.demo.records[w], history=S.demo.history(w)) for w in S.flows},
                        text_agent=text_agent())
        S.custom = set()
svc = S.svc


def load_batch(workflow, size=12):
    for item, kind in S.demo.batch(workflow, size, tests=max(1, size // 10)):
        svc.submit(workflow, item, is_test=kind == "test")


PAGES = ["Choose an automation", "Check an e-invoice", "Review desk", "Results and log", "Tiredness model", "Connect", "Add your own"]
if SHARED:
    PAGES = ["Review desk", "Check an e-invoice", "Results and log", "Tiredness model", "Connect"]

with st.sidebar:
    st.html(look.logo())
    page = st.radio("Go to", PAGES, key="page")
    st.divider()
    if SHARED:
        reviewer = st.text_input("Your name", max_chars=60).strip()
    else:
        reviewer = st.radio("You are reviewing as", ["Reviewer 1", "Reviewer 2"], horizontal=True,
                            help="Switch to give a second approval as another person.")
    signal, extra = None, "Off"
    if not SHARED:
        extra = st.selectbox("Extra tiredness signal (demo)", ["Off", "Pretend I am tired", "Replay an EEG recording"])
    if extra == "Pretend I am tired":
        signal = (0.9, 1.0)
    elif extra == "Replay an EEG recording":
        replay = eeg_data()[0]
        who = st.selectbox("Recording", list(replay), format_func=lambda x: f"Driver {x[1:3]}, {x[4:]}", index=list(replay).index("s09_060317n"))
        minutes = replay[who]["minute"]
        at = st.slider("Minute of the drive", int(minutes[0]), int(minutes[-1]) + 1, int(minutes[0]))
        k = min(range(len(minutes)), key=lambda i: abs(minutes[i] - at))
        signal = (replay[who]["tired"][k], replay[who]["quality"][k])
        st.caption(f"The model sees a {signal[0]:.0%} chance of tiredness. This is a public recording of a driver, not of you.")
    st.divider()
    st.caption("All companies, people and amounts are made up. Nothing is paid or changed.")


def page_choose():
    st.title("An AI wants to act. Who checks it?")
    st.markdown("Pick an automation. An independent agent verifies every action, then a person decides. "
                "If that person seems tired or rushed, VierAugen asks for more care or a second pair of eyes.")
    flows = ["supplier_payment", "customer_refund", "access_request"]
    for col, w in zip(st.columns(len(flows)), flows):
        wf = svc.verifiers[w].wf
        with col, st.container(border=True, height="stretch", key=f"card_{w}"):
            st.caption(wf["department"])
            st.subheader(wf["name"], anchor=False)
            st.markdown(f"{len(wf['checks'])} written checks" + (" and a model that spots unusual amounts" if wf.get("unusual") else ""))
            if st.button("Send 12 actions", key=f"go_{w}", type="primary", width="stretch"):
                with st.spinner("The agent is verifying"):
                    load_batch(w)
                S.sent = (wf["name"], len(svc.queue()))
                st.rerun()
    if S.get("sent"):
        st.success(f"{S.sent[0]}: 12 actions verified. {S.sent[1]} are waiting on the review desk.")
        st.button("Open the review desk", on_click=lambda: S.update(page="Review desk", sent=None))
    st.subheader("How much checking is needed")
    st.html(look.matrix())


def compare(row):
    wf, verifier = svc.verifiers[row["workflow"]].wf, svc.verifiers[row["workflow"]]
    record = verifier.record_for(row["item"]) or {}
    marked = {f["field"] for f in row["result"]["findings"]}
    label = (wf.get("reference") or {}).get("label")
    rows = [(f in marked, name, show(row["item"][f]))
            + ((show(record.get(f, ", ".join(record.get("allowed_systems", [])) if f == "system" else "")),) if label else ())
            for f, name in wf["fields"].items()]
    st.html(look.table(["Detail", "Requested"] + ([label] if label else []), rows))


def page_review():
    st.title("Review desk")
    if not reviewer:
        st.info("Enter your name on the left to start.")
        return
    if S.get("feedback"):
        kind, word, text = S.pop("feedback")
        st.html(look.stamp(kind, word, text))
    queue = svc.queue(reviewer)
    if not queue:
        other = svc.queue()
        st.info(f"{len(other)} action(s) need a different person. Switch the reviewer on the left." if other
                else "Nothing to review. Choose an automation to send some actions.")
        return
    row = svc.store.get(queue[0]["id"])
    if S.get("open") != (row["id"], reviewer):
        S.open, S.opened_at = (row["id"], reviewer), time.time()
    if svc.text_agent and "text_check" not in row["result"] and not row["is_test"]:
        with st.spinner("The text agent is reading"):
            svc.read_text(row["id"])
        row = svc.store.get(row["id"])
    second, res = row["status"] == "waiting_second", row["result"]
    reading, rule = svc.alertness(reviewer, signal), svc.rule_for(row["id"], reviewer, signal)
    wf = svc.verifiers[row["workflow"]].wf

    st.caption(f"{len(queue)} waiting for you. Some items can be attention tests: the agent stays silent and you should spot the mistake.")
    st.header(wf["action"].format(**{k: show(v) for k, v in row["item"].items()}))
    risk_note = f"{len(res['findings'])} finding(s)" if res["findings"] else ("High value" if res["valuable"] else "No problem found by the agent")
    says = {"alert": "You seem alert", "tired": "You seem tired", "unclear": "Not enough data yet"}[reading.state]
    st.html(look.status(res["risk"], risk_note, reading.state, says, ". ".join(reading.reasons), second or rule == "second_person"))
    left, right = st.columns([3, 2], gap="large")
    with left:
        compare(row)
    with right:
        for f in res["findings"]:
            st.html(look.note(f["severity"], f["message"], bool(f.get("source"))))
        read = res.get("text_check", {})
        if read.get("concern") == "unavailable" or read.get("unsure"):
            st.warning("The text agent is not sure about this item. Please read the text yourself.")
        if read.get("concern") in ("ask", "stop"):
            if svc.store.rows("SELECT 1 FROM feedback WHERE item_id=? AND reviewer=?", row["id"], reviewer):
                st.caption("Marked as a wrong warning. The language model will see this next time.")
            else:
                st.button("The language model's warning is wrong", on_click=svc.mark_wrong, args=(row["id"], reviewer))
        st.markdown(f"**{'You are the second person. Your decision is final' if second else TEXT[rule]}.**")
        answer = None
        if rule == "check_question":
            q = svc.question(row["id"])
            answer = st.radio(q["text"], q["choices"], index=None, format_func=show_choice, key=f"q_{row['id']}")

        def act(ok):
            try:
                out = svc.decide(row["id"], reviewer, ok, time.time() - S.opened_at, answer, signal)
            except DecisionError as e:
                S.feedback = ("no", "Not possible", str(e))
                return
            if out["is_test"]:
                S.feedback = (("no", "Missed", "That was an attention test with a planted mistake, and it was approved. Nothing was executed.")
                              if ok else ("ok", "Well spotted", "That was an attention test."))
            elif out["answer_wrong"]:
                S.feedback = ("more", "Second person", "The answer was wrong, so a second person will check this action.")
            else:
                S.feedback = STAMPS[out["status"]]

        a, b = st.columns(2)
        a.button("Approve", type="primary", width="stretch", on_click=act, args=(True,),
                 disabled=rule == "check_question" and answer is None)
        b.button("Reject", width="stretch", on_click=act, args=(False,))


def page_invoice():
    st.title("Can you trust this e-invoice?")
    st.markdown("A ZUGFeRD invoice has two parts: a PDF that you see, and hidden data that your software books. "
                "If the two do not match, that is easy to miss. This page compares both, checks the sums and the bank account.\n\n"
                "A normal PDF has no hidden data. A language model can read it, and every value is then checked against the PDF.")
    up = st.file_uploader("XRechnung (XML), ZUGFeRD or normal PDF", ["pdf", "xml"], max_upload_size=15)
    for col, name, label in zip(st.columns(3), ("correct", "manipulated", "plain"), ("Try a correct invoice", "Try a manipulated invoice", "Try a normal PDF")):
        if col.button(label, width="stretch"):
            S.invoice = (ROOT / "examples" / "einvoices" / f"{name}.pdf").read_bytes()
    st.caption("The file is only read in this session and not saved. This is a public demo, so please do not upload confidential invoices. "
               "On your own computer: python -m vieraugen invoice FILE")
    if up is not None and S.get("uploaded") != up.file_id:
        S.uploaded, S.invoice = up.file_id, up.getvalue()
    if not S.get("invoice"):
        return
    source, read = "Machine data, which your software books", None
    try:
        inv = einvoice.read(S.invoice)
        found, item = einvoice.check(inv), einvoice.to_item(inv)
    except einvoice.NoMachineData:
        read = read_normal_pdf(S.invoice)
        if not read:
            reader_results()
            return
        found, item, source = reader.findings(*read), reader.to_item(*read), "Read by simple rules" if read[0].get("asked") == 0 else "Read by the language model"
    except einvoice.NotAnInvoice as e:
        st.error(str(e))
        return
    bad = any(f["severity"] == "high" for f in found)
    kind, word = ("no", "Do not pay") if bad else ("more", "Please look") if found else ("ok", "No problem")
    st.html(look.verdict(kind, word, f"{len(found)} finding(s)", "Amount to pay", f"{show(item['amount'])} {item['currency']}" if item["amount"] is not None else "not found", str(item["supplier"])))
    st.html("".join(look.note(f["severity"], f["message"]) for f in found) or "<span></span>")
    marked = {f["field"] for f in found}
    wf = svc.verifiers.get("e_invoice")
    names = wf.wf["fields"] if wf else {k: k for k in item}
    st.html(look.table(["Detail", source], [(k in marked, names.get(k, k), show(v)) for k, v in item.items()]))
    if wf and st.button("Send to the review desk", type="primary"):
        svc.submit("e_invoice", item, findings=found)
        st.success("Sent. A person has to approve it before it can be paid.")
    if read:
        reader_results()
        return
    st.caption("This is no full validation against the norm EN 16931 and no tax advice. The official KoSIT validator does the formal check.")
    invoice_results()


def read_normal_pdf(data):
    """Asks before the text leaves the app. Returns what the model read and the text, or None."""
    agent, key = text_agent(), hashlib.sha256(data).hexdigest()
    if S.get("pdf_read", (None,))[0] == key:
        return S.pdf_read[1]
    folder = ROOT / "examples" / "einvoices"
    saved = folder / "plain_answer.json"
    if not agent and saved.exists() and data == (folder / "plain.pdf").read_bytes():
        answer, text = json.loads(saved.read_text()), reader.text_of(data)
        st.info(f"This online demo has no language model. You see the saved answer of {answer['model']} for this sample. The checks run now.")
        values, problems = reader.verify(answer["raw"], text)
        return dict(values=values, problems=problems), text
    st.info("This is a normal PDF without machine data." + (" A language model has to read it." if agent else ""))
    if not agent:
        st.caption("No language model is set up here, so simple rules read your PDF. In my test they got about half of the fields right, "
                   "the language model about nine of ten. To use a model, run the app on your own computer, see the README.")
        try:
            text = reader.text_of(data)
        except einvoice.NotAnInvoice as e:
            st.error(str(e))
            return None
        return reader.read_with_rules(text), text
    st.caption(f"The text of the PDF is sent to the service that runs the model ({agent.model}).")
    if not st.button("Read it with the language model", type="primary"):
        return None
    try:
        text = reader.text_of(data)
        with st.spinner("The model is reading, then every value is checked"):
            out = reader.read_with_model(agent, text)
    except einvoice.NotAnInvoice as e:
        st.error(str(e))
        return None
    except Unavailable:
        st.warning("The language model cannot be reached right now, perhaps because its free daily limit is used up. Simple rules read the PDF instead.")
        return reader.read_with_rules(text), text
    S.pdf_read = key, (out, text)
    return S.pdf_read[1]


def reader_results():
    path = ROOT / "experiments" / "reader_results.json"
    if not path.exists():
        return
    st.subheader("How well the reader works")
    for model, res in json.loads(path.read_text()).items():
        r = res["second"]["checked"]
        a, b, c = st.columns(3)
        a.metric(f"Fields right, {model}", f"{r['right']} of {r['fields']}")
        b.metric("Left empty for a person", r["open"])
        c.metric("Wrong", r["wrong"])
    st.markdown("These are public sample invoices that were kept aside while the instructions for the model were written. "
                "The test used small models on a normal processor, so another model can be better or worse.")


def invoice_results():
    res = json.loads((ROOT / "experiments" / "einvoice_results.json").read_text())
    st.subheader("How well it works")
    tested = [sum(t[k] for h in res.values() for t in h["tampering"].values()) for k in ("tested", "found")]
    held = [sum(t[k] for t in res["second"]["tampering"].values()) for k in ("tested", "found")]
    a, b = st.columns(2)
    a.metric("Public sample files read", f"{sum(h['readable'] for h in res.values())} of {sum(h['files'] for h in res.values())}")
    b.metric("Manipulated invoices found", f"{tested[1]} of {tested[0]}")
    st.markdown(f"One value in the hidden data was changed: the bank account, the invoice number or the amount. {held[0]} of these tests used files that were kept "
                "aside while the rules were first written. The check cannot notice a fraud where the PDF and the data are changed in the same way. "
                "For that, VierAugen remembers the bank account of each supplier and warns if it changes.")


def page_results():
    st.title("Results and log")
    done = svc.store.rows("SELECT d.*, i.workflow FROM decisions d JOIN items i ON i.id=d.item_id ORDER BY d.n")
    st.subheader("This session")
    if done:
        df = pd.DataFrame(done)
        tests = svc.store.rows("SELECT status, COUNT(*) c FROM items WHERE status LIKE 'test_%' GROUP BY status")
        t = {r["status"]: r["c"] for r in tests}
        c = st.columns(4)
        c[0].metric("Decisions", len(df))
        c[1].metric("Median time", f"{df.seconds.median():.0f} s")
        c[2].metric("Attention tests caught", f"{t.get('test_caught', 0)} of {sum(t.values())}")
        c[3].metric("Sent to a second person", int(((df.rule == "second_person") & (df.approved == 1)).sum()))
        log = pd.DataFrame(svc.store.rows("SELECT at, item_id, event, detail FROM audit ORDER BY n DESC LIMIT 200"))
        log["at"] = pd.to_datetime(log["at"], unit="s").dt.strftime("%H:%M:%S UTC")
        log.columns = ["Time", "Action", "Event", "Details"]
        with st.expander("Audit log" + (": complete and unchanged" if svc.store.audit_ok() else ": WARNING, entries were changed")):
            st.dataframe(log, hide_index=True, width="stretch")
    else:
        st.info("No decisions yet.")
    feedback_table()
    if os.environ.get("VIERAUGEN_HOME"):        # the evaluations below belong to the demo company
        return

    data = json.loads((ROOT / "experiments" / "results.json").read_text())
    st.subheader("Simulation: which review rule lets fewer mistakes through?")
    st.warning("This is a simulation. How often tired people miss mistakes is assumed here, not measured. "
               "A study with volunteers will replace these numbers.")
    names = {"one": "One approval always", "two": "Two approvals always", "risk": "Second person for high risk"}
    sim = pd.DataFrame(data["simulation"])
    sim["name"] = [names.get(r.rule, f"VierAugen, {r.detector:.0%} accurate tiredness detection") for r in sim.itertuples()]
    sim = sim[(sim.rule != "vieraugen") | sim.detector.isin([0.5, 0.8, 1.0])]
    st.html(look.bars("Bad actions that were approved", list(zip(sim.name, sim.slipped, sim.rule == "vieraugen"))))
    v80 = sim[(sim.rule == "vieraugen") & (sim.detector == 0.8)].iloc[0]
    risk = sim[sim.rule == "risk"].iloc[0]
    st.markdown(f"The simple rule of sending every high-risk action to a second person lets {risk.slipped:.1%} through. "
                f"VierAugen reaches {v80.slipped:.1%} when it recognises tiredness correctly 80% of the time. "
                "Below that, the simple rule is better, so this is the target for the EEG model. "
                "Two approvals for everything is safest, but needs almost twice as many reviews.")
    st.subheader("What the verifying agent finds")
    det = pd.DataFrame(data["detection"])
    det["Automation"] = [svc.verifiers[w].wf["name"] for w in det.workflow]
    kinds = {"normal": "Correct action (false alarm)", "story": "Problem only visible in the text", "iban": "Changed bank account",
             "price": "Amount too high", "duplicate": "Duplicate", "instruction": "Hidden instruction to the AI", "unknown": "No matching record",
             "unusual": "Unusual amount and time", "person": "Wrong person", "late": "Too late", "system": "System not allowed", "long": "Access too long"}
    det["Case"] = det.kind.map(kinds)
    st.dataframe(det.assign(share=det.share * 100)[["Automation", "Case", "items", "share"]], hide_index=True, width="stretch",
                 column_config={"items": "Tested", "share": st.column_config.ProgressColumn("Flagged", format="%.1f%%", min_value=0, max_value=100)})
    st.caption("The planted mistakes match the written checks, so 100% shows that the checks work, not that every real mistake would be found. "
               "Problems that are only visible in the text are almost always missed by these checks. The language model below reads the text.")
    language_test()


@st.cache_data(show_spinner=False)
def run_language_test():
    from experiments.text_check import run
    bar = st.progress(0.0, "Reading 36 texts. This takes a few minutes with a free key")
    out = run(text_agent(), bar.progress)
    bar.empty()
    if out["answered"] < out["total"]:
        raise RuntimeError(f"Only {out['answered']} of {out['total']} texts were answered: "
                           + next(r["reason"] for r in out["rows"] if r["concern"] == "unavailable"))
    return out


def language_test():
    st.subheader("What the language model adds")
    st.markdown("36 hand-written texts: 18 hide a problem, such as \"My son dropped it down the stairs\", and 18 are harmless. "
                "The written checks find none of the 18 problems.")
    saved = ROOT / "experiments" / "text_results.json"
    out = json.loads(saved.read_text()) if saved.exists() else None
    if out is None and not text_agent():
        st.info("Not measured yet. The language model is switched off because no key is set.")
        return
    if out is None:
        if not S.get("language_test") and not st.button("Run the test"):
            st.info("Not measured yet.")
            return
        S.language_test = True
        try:
            out = run_language_test()
        except RuntimeError as e:
            S.language_test = False
            st.error(str(e))
            return
    a, b, d, c = st.columns(4)
    a.metric("Problems found", f"{out['found']} of {out['problems']}")
    b.metric("False alarms", f"{out['false_alarms']} of {out['harmless']}")
    d.metric("No answer", f"{out['total'] - out['answered']} of {out['total']}")
    c.metric("Model", out["model"].split("/")[-1])
    st.markdown("The first two numbers count only the texts that got an answer. If there is no answer, the reviewer is told to read the text.")
    if saved.exists():
        st.markdown("**Newest test, 20 new texts by two other people, with the second look:** all 10 problems were found, with 3 false alarms in 10 harmless texts "
                    "(5 without the second look). This is a small test, so other texts can give different numbers. The numbers above are from before the second look.")
    st.download_button("Download the results", json.dumps(out, indent=1), "text_results.json", "application/json")
    st.dataframe(pd.DataFrame(out["rows"])[["text", "problem", "concern", "reason", "rule"]], hide_index=True, width="stretch")


def feedback_table():
    rows = svc.store.rows("SELECT rule, COUNT(*) n FROM feedback GROUP BY rule ORDER BY n DESC")
    if rows:
        st.subheader("Rules that cause wrong warnings")
        st.dataframe(pd.DataFrame([dict(Rule=r["rule"] or "none named", Marked=r["n"]) for r in rows]), hide_index=True)
        st.caption("If one rule appears often, its text is probably unclear. Rewriting it helps the language model and people.")


def page_eeg():
    st.title("Can brain signals show tiredness?")
    replay, res = eeg_data()
    st.markdown(f"Models learned from public EEG recordings of a 90-minute driving task and were tested on **a person they had never seen**. "
                f"{res['people']} people, {res['sessions']} sessions, {res['examples']:,} examples.")
    names = {"clock": "Only a clock (minutes since the start)", "linear": "Linear model, 3 s", "linear_90s": "Linear model, 90 s average",
             "trees": "Boosted trees, 3 s", "trees_90s": "Boosted trees, 90 s average", "network": "Neural network, 3 s",
             "network_90s": "Neural network, 90 s average", "chosen": "Automatically chosen, 3 s", "chosen_90s": "Automatically chosen, 90 s average"}
    t = pd.DataFrame([dict(Model=names[m["model"]], Accuracy=m["mean_balanced"] * 100, tired=m["mean_tired_found"] * 100,
                           alert=m["mean_alert_correct"] * 100, AUC=m["mean_auc"]) for m in res["models"]]).sort_values("Accuracy", ascending=False)
    bar = dict(format="%.0f%%", min_value=0, max_value=100)
    st.dataframe(t, hide_index=True, width="stretch", column_config={
        "Accuracy": st.column_config.ProgressColumn("Balanced accuracy", **bar), "AUC": st.column_config.NumberColumn(format="%.2f"),
        "tired": st.column_config.ProgressColumn("Tired moments found", **bar), "alert": st.column_config.ProgressColumn("Alert moments correct", **bar)})
    m = {x["model"]: x for x in res["models"]}
    best, clock = m["trees_90s"], m["clock"]
    single = [p["balanced"] for p in best["people"].values() if "balanced" in p]
    st.markdown(f"**Result:** the best model reaches {best['mean_balanced']:.0%}, where 50% is guessing. With this many people, the true value is likely "
                f"between {best['interval'][0]:.0%} and {best['interval'][1]:.0%}. The first test with only four people gave 76% and suggested that a clock is "
                f"almost as good. With {res['people']} people, the clock falls to {clock['mean_balanced']:.0%}: people get tired at very different times.")
    st.markdown(f"**Limit:** it works much better for some people than for others, from {min(single):.0%} to {max(single):.0%}.")
    st.subheader("Follow one drive")
    who = st.selectbox("Recording", list(replay), format_func=lambda x: f"Driver {x[1:3]}, {x[4:]}", index=list(replay).index("s09_060317n"), key="drive")
    d = pd.DataFrame(replay[who])
    d["Reaction time says"] = d.truth.map({0: "Alert", 1: "Tired"})
    x = alt.X("minute:Q", title="Minute of the drive")
    y = alt.Y("tired:Q", title="Chance of tiredness (EEG)", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1]))
    base = alt.Chart(d)
    st.altair_chart((base.mark_line(color="#A3B8A3").encode(x=x, y=y) + base.mark_circle(size=70, opacity=1).encode(
        x=x, y=y, color=alt.Color("Reaction time says:N", scale=alt.Scale(domain=["Alert", "Tired"], range=["#1C6240", "#D17A00"])),
        tooltip=["minute", alt.Tooltip("tired:Q", format=".0%"), "Reaction time says"])
        + alt.Chart(pd.DataFrame({"y": [0.5]})).mark_rule(strokeDash=[5, 4], color="#141C17").encode(y="y:Q")).properties(height=300), width="stretch")
    st.caption("Data: Cao et al. (2019), Multi-channel EEG recordings during a sustained-attention driving task, Scientific Data 6:19, "
               "doi.org/10.1038/s41597-019-0027-4. Driving is not office work, so this does not show that the model works for reviewers. "
               "Brain data is very sensitive. This project uses only public recordings and is not meant for monitoring employees.")


def page_connect():
    st.title("Connect your automation")
    st.markdown("Other software sends an action to the VierAugen API and waits. It may act only after people have approved.")
    st.markdown("""1. **Ask:** `POST /actions/supplier_payment` with the item and a callback address
2. **Wait:** VierAugen checks the item and people decide
3. **Wake up:** VierAugen calls the callback address with a signed message
4. **Confirm:** `GET /actions/{id}`, and act only if `may_execute` is `true`""")
    a, b, c = st.tabs(["n8n", "AI agents (MCP)", "Any other software"])
    with a:
        st.markdown("Import this workflow into n8n. It has been tested with n8n 2.50: a rejected payment stops, and an approved one continues.")
        st.download_button("Download the n8n workflow", (ROOT / "connect" / "n8n_workflow.json").read_text(), "vieraugen_n8n_workflow.json", "application/json")
    with b:
        st.markdown("`mcp_server.py` gives AI agents three tools: list workflows, request approval and read the decision. There is no tool to approve.")
    with c:
        st.code("""curl -X POST https://YOUR-SERVER/actions/supplier_payment \\
  -H "x-api-key: YOUR-KEY" -H "Idempotency-Key: order-4711" -H "Content-Type: application/json" \\
  -d '{"item": {"invoice_no": "INV-1", "supplier": "..."}, "callback_url": "https://..."}'""", language="bash")
        st.markdown("Zapier and Make can use the same calls through their webhook steps. That has not been tested yet.")
    st.caption("This online demo does not include the API. The README explains how to run both together.")


EXAMPLE = """id: discount_request
name: Discount request
department: Sales
action: "Give {customer} a {discount} percent discount"
fields:
  customer: Customer
  discount: Discount in percent
  note: Reason
high_value: {field: discount, above: 25}
checks:
  - {type: limit, field: discount, max: 15, severity: high, message: "Discount is above 15 percent"}
  - {type: hidden_instruction, field: note, severity: high, message: "The reason tries to give the AI instructions"}
"""


def page_add():
    st.title("Add your own automation")
    st.markdown("Describe the fields and the checks. No Python is needed. It is added for this session only.")
    text = st.text_area("Workflow", EXAMPLE, height=330)
    if st.button("Check and add", type="primary"):
        try:
            if len(text) > 8000:
                raise WorkflowError("Please keep the workflow under 8,000 characters.")
            wf = parse(text)
            if wf["id"] in S.flows:
                raise WorkflowError(f"The id '{wf['id']}' is already used by a built-in automation.")
            if wf.get("reference"):
                raise WorkflowError("Checks against company records need a data connection, so they are not available in this demo.")
            svc.add_workflow(wf)
            S.custom.add(wf["id"])
            S.added = wf["id"]
        except WorkflowError as e:
            S.added = None
            st.error(str(e))
    if S.get("added"):
        wf = svc.verifiers[S.added].wf
        st.success(f"'{wf['name']}' is ready. Send it a first action:")
        with st.form("try"):
            item = {f: st.text_input(str(label)) for f, label in wf["fields"].items()}
            if st.form_submit_button("Send to the review desk"):
                res = svc.store.get(svc.submit(S.added, item))["result"]
                st.info(f"Sent. The agent rates it {res['risk']} risk"
                        + (": " + "; ".join(f["message"] for f in res["findings"]) if res["findings"] else ".")
                        + " It is now on the review desk.")


{"Choose an automation": page_choose, "Check an e-invoice": page_invoice, "Review desk": page_review, "Results and log": page_results, "Tiredness model": page_eeg, "Connect": page_connect, "Add your own": page_add}[page]()
