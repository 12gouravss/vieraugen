import html
import json
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from vieraugen.demo_data import Demo
from vieraugen.policy import TEXT
from vieraugen.service import DecisionError, Service
from vieraugen.workflows import WorkflowError, load_all, parse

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

if "svc" not in S:
    with st.spinner("Preparing the demo company"):
        S.demo, S.flows = Demo(int(time.time())), load_all()
        S.svc = Service(S.flows, {w: dict(records=S.demo.records[w], history=S.demo.history(w)) for w in S.flows})
        S.custom = set()
svc = S.svc


def load_batch(workflow, size=12):
    for item, kind in S.demo.batch(workflow, size, tests=max(1, size // 10)):
        svc.submit(workflow, item, is_test=kind == "test")


with st.sidebar:
    st.title("VierAugen")
    st.caption("Four eyes for AI automations")
    page = st.radio("Go to", ["Choose an automation", "Review desk", "Results and log", "Add your own"], key="page")
    st.divider()
    reviewer = st.radio("You are reviewing as", ["Reviewer 1", "Reviewer 2"], horizontal=True,
                        help="Switch to give a second approval as another person.")
    demo_signal = st.toggle("Demo: pretend I am tired",
                            help="Sends a made-up tiredness signal. An EEG model can be connected at this point later.")
    signal = (0.9, 1.0) if demo_signal else None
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
    second, res = row["status"] == "waiting_second", row["result"]
    reading, rule = svc.alertness(reviewer, signal), svc.rule_for(row["id"], reviewer, signal)
    wf = svc.verifiers[row["workflow"]].wf

    st.caption(f"{len(queue)} waiting for you. Some items are attention tests: the agent stays silent and you should spot the mistake.")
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
            st.markdown(f"**{'Stop' if f['severity'] == 'high' else 'Look'}:** {f['message']}".replace("$", "\\$"))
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

    data = json.loads((Path(__file__).parent / "experiments" / "results.json").read_text())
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
               "Problems that are only visible in the text are almost always missed. A person has to catch those.")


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


{"Choose an automation": page_choose, "Review desk": page_review, "Results and log": page_results, "Add your own": page_add}[page]()
