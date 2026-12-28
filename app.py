import html
import json
import os
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from vieraugen import einvoice
from vieraugen.demo_data import Demo
from vieraugen.policy import TEXT
from vieraugen.service import DecisionError, Service
from vieraugen.setup import open_service
from vieraugen.text_agent import TextAgent
from vieraugen.workflows import WorkflowError, load_all, parse

ROOT = Path(__file__).parent
SHARED = os.environ.get("VIERAUGEN_DB")      # set: work on the same database as the API

st.set_page_config(page_title="VierAugen", page_icon="👀", layout="wide")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Archivo:wght@400;600;800&display=swap');
html, body, .stApp, .stMarkdown, button, input, textarea {font-family: Archivo, Arial, sans-serif;}
.block-container {padding-top: 3.2rem; max-width: 1180px;}
h1 {font-weight: 800; letter-spacing: -.02em;} h2, h3 {font-weight: 800;}
.eyes {display:grid; grid-template-columns: 1fr 1fr; border: 2px solid #172A3A; margin: .4rem 0 1rem;}
.eyes > div {padding: 1rem 1.2rem;} .eyes > div + div {border-left: 2px solid #172A3A;}
.eyes b {display:block; font-size: 1.5rem; line-height: 1.2;}
.go {background:#CDEBD8;} .warn {background:#F2C230;} .stop {background:#F7C9C2;} .wait {background:#DCE8F0;}
table.cmp {width:100%; border-collapse: collapse; font-size: 1rem;}
table.cmp th {text-align:left; border-bottom: 2px solid #172A3A; padding:.45rem .6rem;}
table.cmp td {border-bottom: 1px solid #C9D5DD; padding:.5rem .6rem; overflow-wrap:anywhere;}
table.cmp tr.hit td {background:#F2C230; font-weight:600;}
@media (max-width: 640px) {.eyes {grid-template-columns:1fr;} .eyes > div + div {border-left:0; border-top:2px solid #172A3A;}}
</style>""", unsafe_allow_html=True)

S = st.session_state


def show(v):
    return "" if v is None else f"{v:,.2f}" if isinstance(v, float) else str(v)


def ESC(v):
    return html.escape(show(v))


def show_choice(text):
    """Check-question choices are stored as text; show amounts the same way as in the table."""
    try:
        return f"{float(text):,.2f}" if "." in text else text
    except ValueError:
        return text


STATUS = {"approved": "Approved", "rejected": "Rejected", "waiting": "Waiting", "waiting_second": "Waiting for a second person",
          "test_caught": "Test caught", "test_missed": "Test missed"}



def setting(name):
    if os.environ.get(name):
        return os.environ[name]
    try:
        return st.secrets.get(name)
    except Exception:  # noqa: BLE001  no secrets file
        return None


@st.cache_resource
def text_agent():
    return TextAgent.from_settings(setting)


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
    st.title("VierAugen")
    st.caption("Four eyes for AI automations")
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
        with col, st.container(border=True):
            st.caption(wf["department"])
            st.subheader(wf["name"])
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
    st.markdown("""| | Reviewer alert | Reviewer tired or unclear |
|---|---|---|
| **Low risk** | One approval | One approval and a check question |
| **High risk** | One approval with evidence | A second person must approve |""")


def compare(row):
    wf, verifier = svc.verifiers[row["workflow"]].wf, svc.verifiers[row["workflow"]]
    record = verifier.record_for(row["item"]) or {}
    marked = {f["field"] for f in row["result"]["findings"]}
    label = (wf.get("reference") or {}).get("label")
    body = "".join(
        f"<tr class='{'hit' if f in marked else ''}'><td>{ESC(name)}</td><td>{ESC(row['item'][f])}</td>"
        + (f"<td>{ESC(record.get(f, ', '.join(record.get('allowed_systems', [])) if f == 'system' else ''))}</td>" if label else "")
        + "</tr>" for f, name in wf["fields"].items())
    head = "<tr><th>Detail</th><th>Requested</th>" + (f"<th>{ESC(label)}</th>" if label else "") + "</tr>"
    st.markdown(f"<table class='cmp'>{head}{body}</table>", unsafe_allow_html=True)


def page_review():
    st.title("Review desk")
    if not reviewer:
        st.info("Enter your name on the left to start.")
        return
    if S.get("feedback"):
        kind, text = S.pop("feedback")
        getattr(st, kind)(text)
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
    state = {"alert": ("go", "You seem alert"), "tired": ("warn", "You seem tired"), "unclear": ("wait", "Not enough data yet")}[reading.state]
    st.markdown(f"<div class='eyes'><div class='{'stop' if res['risk'] == 'high' else 'go'}'>The action<b>"
                f"{'High' if res['risk'] == 'high' else 'Low'} risk</b>{ESC(risk_note)}</div>"
                f"<div class='{state[0]}'>The reviewer<b>{state[1]}</b>{ESC('. '.join(reading.reasons))}</div></div>",
                unsafe_allow_html=True)
    left, right = st.columns([3, 2], gap="large")
    with left:
        compare(row)
    with right:
        for f in res["findings"]:
            st.markdown(f"<b>{dict(high='Stop', medium='Look').get(f['severity'], 'Hint')}:</b> {ESC(f['message'])}"
                        + (" <i>(language model)</i>" if f.get("source") else ""), unsafe_allow_html=True)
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
                S.feedback = ("error", str(e))
                return
            if out["is_test"]:
                S.feedback = (("error", "That was an attention test with a planted mistake, and it was approved. Nothing was executed.")
                              if ok else ("success", "Well spotted. That was an attention test."))
            elif out["answer_wrong"]:
                S.feedback = ("warning", "The answer was wrong, so a second person will check this action.")
            else:
                S.feedback = ("success" if ok else "info", STATUS[out["status"]] + ".")

        a, b = st.columns(2)
        a.button("Approve", type="primary", width="stretch", on_click=act, args=(True,),
                 disabled=rule == "check_question" and answer is None)
        b.button("Reject", width="stretch", on_click=act, args=(False,))


def page_invoice():
    st.title("Can you trust this e-invoice?")
    st.markdown("A ZUGFeRD invoice has two parts: a PDF that you see, and hidden data that your software books. "
                "If the two do not match, that is easy to miss. This page compares both, checks the sums and the bank account.")
    up = st.file_uploader("XRechnung (XML) or ZUGFeRD (PDF)", ["pdf", "xml"], max_upload_size=15)
    a, b, _ = st.columns([1, 1, 1])
    for col, name, label in ((a, "correct", "Try a correct invoice"), (b, "manipulated", "Try a manipulated invoice")):
        if col.button(label, width="stretch"):
            S.invoice = (ROOT / "examples" / "einvoices" / f"{name}.pdf").read_bytes()
    st.caption("The file is only read in this session and not saved. This is a public demo, so please do not upload confidential invoices. "
               "On your own computer: python -m vieraugen invoice FILE")
    if up is not None and S.get("uploaded") != up.file_id:
        S.uploaded, S.invoice = up.file_id, up.getvalue()
    if not S.get("invoice"):
        return
    try:
        inv = einvoice.read(S.invoice)
    except einvoice.NotAnInvoice as e:
        st.error(str(e))
        return
    found, item = einvoice.check(inv), einvoice.to_item(inv)
    bad = any(f["severity"] == "high" for f in found)
    head = ("stop", "Do not pay yet") if bad else ("warn", "Please look at this") if found else ("go", "No problem found")
    st.markdown(f"<div class='eyes'><div class='{head[0]}'>Result<b>{head[1]}</b>{len(found)} finding(s)</div>"
                f"<div class='wait'>Amount to pay<b>{ESC(item['amount'])} {ESC(item['currency'])}</b>{ESC(item['supplier'])}</div></div>",
                unsafe_allow_html=True)
    for f in found:
        st.markdown(f"<b>{'Stop' if f['severity'] == 'high' else 'Look'}:</b> {ESC(f['message'])}", unsafe_allow_html=True)
    marked = {f["field"] for f in found}
    wf = svc.verifiers.get("e_invoice")
    names = wf.wf["fields"] if wf else {k: k for k in item}
    rows = "".join(f"<tr class='{'hit' if k in marked else ''}'><td>{ESC(names.get(k, k))}</td><td>{ESC(v)}</td></tr>" for k, v in item.items())
    st.markdown(f"<table class='cmp'><tr><th>Detail</th><th>Machine data, which your software books</th></tr>{rows}</table>", unsafe_allow_html=True)
    if wf and st.button("Send to the review desk", type="primary"):
        svc.submit("e_invoice", item, findings=found)
        st.success("Sent. A person has to approve it before it can be paid.")
    st.caption("This is no full validation against the norm EN 16931 and no tax advice. The official KoSIT validator does the formal check.")
    invoice_results()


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
    sim["group"] = ["VierAugen" if r == "vieraugen" else "Simple rule" for r in sim.rule]
    y = alt.Y("name:N", sort=None, title=None, axis=alt.Axis(labelLimit=380, labelFontSize=13))
    base = alt.Chart(sim).encode(y=y, x=alt.X("slipped:Q", title="Bad actions that were approved", axis=alt.Axis(format="%"),
                                                      scale=alt.Scale(domain=[0, 0.23])))
    st.altair_chart((base.mark_bar(size=22).encode(
        color=alt.Color("group:N", title=None, scale=alt.Scale(domain=["VierAugen", "Simple rule"], range=["#1F5F8B", "#9FB3C1"])),
        tooltip=["name", alt.Tooltip("slipped:Q", format=".1%"), alt.Tooltip("reviews_per_item:Q", format=".2f")])
        + base.mark_text(align="left", dx=5, fontSize=13, color="#172A3A").encode(text=alt.Text("slipped:Q", format=".1%"))
    ).properties(height=250), width="stretch")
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
    st.altair_chart((base.mark_line(color="#9FB3C1").encode(x=x, y=y) + base.mark_circle(size=70, opacity=1).encode(
        x=x, y=y, color=alt.Color("Reaction time says:N", scale=alt.Scale(domain=["Alert", "Tired"], range=["#1F5F8B", "#E8A400"])),
        tooltip=["minute", alt.Tooltip("tired:Q", format=".0%"), "Reaction time says"])
        + alt.Chart(pd.DataFrame({"y": [0.5]})).mark_rule(strokeDash=[5, 4], color="#172A3A").encode(y="y:Q")).properties(height=300), width="stretch")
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
