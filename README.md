# VierAugen: fatigue-aware approval for AI automations

![Review desk](media/review-desk.png)

AI agents now pay invoices, refund customers and grant system access. Most of them end with "a person approves it".
But people who approve hundreds of actions get tired and start clicking. VierAugen checks the action **and** protects the review.

The name comes from the *Vier-Augen-Prinzip*, the German rule that two people check important decisions.

## How it works

1. **An automation asks for approval** through the REST API or the demo app.
2. **A verifying agent** compares the action with independent company records. It uses written checks plus an isolation forest for unusual amounts.
3. **The reviewer's attention is estimated** from pace, long pauses, approvals in a row, time without a break, check questions and hidden attention tests.
4. **The rule adapts:**

| | Reviewer alert | Reviewer tired or unclear |
|---|---|---|
| **Low risk** | One approval | One approval and a check question |
| **High risk** | One approval with evidence | A second person must approve |

5. **Everything is logged** in an audit trail where later changes are detectable.

Three automations are included: supplier payments (finance), customer refunds (customer service) and system access (IT).
A new one is a short YAML file in `workflows/`, with no Python needed.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

REST API and tests:

```bash
pip install -r requirements-dev.txt
VIERAUGEN_KEY=choose-a-key uvicorn api:app      # documentation at /docs
pytest
python experiments/evaluate.py
```

An automation sends `POST /actions/{workflow}` and may act only when `GET /actions/{id}` returns `"may_execute": true`.

## Results so far

**Verifying agent**, 7,500 made-up actions: every planted mistake that a check covers was found, and 1.3% of correct actions were flagged by mistake.
The planted mistakes match the checks, so this shows that the checks work, not that every real mistake would be found.
Problems visible only in free text ("my last working day is Friday") were missed in 98% of cases. A person has to catch those.

**Simulation of review rules.** How often tired people miss mistakes is assumed, not measured:

| Rule | Bad actions approved | Reviews per action |
|---|---|---|
| One approval | 19.8% | 1.00 |
| Second person for every high-risk action | 9.6% | 1.05 |
| VierAugen, tiredness detected correctly 80% of the time | 9.4% | 1.03 |
| VierAugen, perfect detection | 7.8% | 1.03 |
| Two approvals for everything | 2.7% | 1.92 |

Below about 80% accuracy, the simple high-risk rule is better. That is the target for the tiredness model.

## Limits

- All companies, people and records are made up.
- The attention score uses hand-set limits. They still have to be tested with real reviewers.
- The verifying agent follows rules and a statistical model. It does not use a language model yet.
- Attention scores are personal data. A real company would need consent, a legal check and the works council.

## Next steps

- EEG tiredness model trained on public recordings, connected through `combine()` in `vieraugen/alertness.py`
- Study with volunteers to replace the assumed numbers
- Language model that reads free text, tested against hidden instructions

## Built with

Python, LangGraph, scikit-learn, FastAPI, Streamlit, SQLite, pytest
