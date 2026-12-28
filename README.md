# VierAugen: fatigue-aware approval for AI automations

**[Live demo](https://vieraugen-a8cbeddk3ovbhqurz7t9aq.streamlit.app/)**

![Review desk](media/review-desk.png)

AI agents now pay invoices, refund customers and grant system access. Most of them end with "a person approves it".
But people who approve hundreds of actions get tired and start clicking. VierAugen checks the action **and** protects the review.

The name comes from the *Vier-Augen-Prinzip*, the German rule that two people check important decisions.

## How it works

1. **An automation asks for approval** through the REST API, n8n or MCP.
2. **Written checks and an isolation forest** compare the action with independent company records.
3. **A language-model agent reads the free text.** It searches the company rules (BM25 plus TF-IDF, rank fusion), can look up records, and must quote the words it relies on.
4. **The reviewer's attention is estimated** from pace, long pauses, approvals in a row, time without a break, check questions and hidden attention tests. A second signal, such as an EEG model, can be added.
5. **The rule adapts:**

| | Reviewer alert | Reviewer tired or unclear |
|---|---|---|
| **Low risk** | One approval | One approval and a check question |
| **High risk** | One approval with evidence | A second person must approve |

6. **The automation gets a signed callback**, and everything is logged in an audit trail where later changes are detectable.

The demo includes supplier payments (finance), customer refunds (customer service) and system access (IT).
Your own automation is a short YAML file, with no Python needed.

## Safety decisions

- Automations and reviewers use different keys, so an automation cannot approve its own request. The MCP server has no approval tool.
- The language model can raise the risk of an action but never lower it. Its tools only read. A quote that is not in the text, or a rule that does not exist, is dropped.
- Callbacks go only to addresses on an allowed list, are signed with HMAC and retried. The automation confirms the decision with a second call before acting.
- Repeated requests with the same `Idempotency-Key` create one approval.
- A poor or missing tiredness signal never relaxes the rules.

## Use it in your own project

You need three small things: a workflow, your trusted records and a key.

You also need Python 3.10 or newer. Check with `python3 --version`. With conda: `conda create -y -n vieraugen python=3.12`, then `conda activate vieraugen`.

**1. Create your folder and change the files**

```bash
git clone https://github.com/12gouravss/vieraugen && cd vieraugen
pip install -r requirements.txt -r requirements-api.txt
python -m vieraugen new my_company
python -m vieraugen check my_company      # explains every mistake in your files
```

| File | What it is |
|---|---|
| `workflows/NAME.yaml` | What can be approved and what to check |
| `records/ID.csv` | Your trusted records. A new export can replace the file while VierAugen is running |
| `history/ID.csv` | Past amounts, at least 50 rows. Optional, finds unusual amounts |
| `policies/ID.md` | Your rules for the language model. Optional |

Available checks: `exists`, `equals`, `max_over`, `limit`, `allowed`, `unique`, `hidden_instruction`

**2. Start the API and the review desk**

```bash
export VIERAUGEN_HOME=my_company VIERAUGEN_DB=approvals.sqlite
export VIERAUGEN_KEY=long-random-value-1 VIERAUGEN_REVIEW_KEY=long-random-value-2
uvicorn api:app --port 8000 &
streamlit run app.py
```

**3. Protect any function**

```bash
pip install "git+https://github.com/12gouravss/vieraugen"      # small client, only needs httpx
```

```python
from vieraugen_client import VierAugen

va = VierAugen("http://localhost:8000", "long-random-value-1")

@va.requires_approval("discount_request")
def give_discount(request_no, customer_id, customer, discount, reason):
    ...     # runs only after people have approved, with exactly the values they saw
```

The function can be a tool of any AI agent, such as LangChain, CrewAI or your own. If people reject it or nobody decides in time, it raises `NotApproved` and does nothing. `examples/agent_tool.py` is a complete example.

**Other ways to connect**

| From | How |
|---|---|
| n8n | Import `connect/n8n_workflow.json`, add a *Header Auth* credential (`x-api-key` and your automation key) and set the address in the *Settings* step |
| Claude and other MCP apps | Start `mcp_server.py` with `VIERAUGEN_URL` and `VIERAUGEN_KEY` |
| Anything else | `POST /actions/{workflow}`, then `GET /actions/{id}?wait=30`. Documentation at `/docs` |

**Language model (optional).** Free on your own computer with [Ollama](https://ollama.com), so no text leaves it:

```bash
export LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=qwen2.5:14b
python experiments/text_check.py      # add --retry to repeat unanswered texts. Tests the model on 36 texts and saves experiments/text_results.json
```

Or any OpenAI-compatible service with `LLM_API_KEY`, `LLM_BASE_URL` (default Groq) and `LLM_MODEL` (default `openai/gpt-oss-120b`).

**Demo and Docker.** `streamlit run app.py` without settings starts the made-up demo company. `docker compose up` starts the API, the app and n8n together. It needs a `.env` file with `VIERAUGEN_KEY`, `VIERAUGEN_REVIEW_KEY` and `VIERAUGEN_SECRET`.

Questions or ideas? Please open an issue. Tests: `pip install -r requirements-dev.txt`, then `pytest`

## Results so far

**Written checks**, 7,500 made-up actions: every planted mistake that a check covers was found, and 1.3% of correct actions were flagged by mistake.
The planted mistakes match the checks, so this shows that the checks work, not that every real mistake would be found.
Problems visible only in free text were missed in 98% of cases. That is the job of the language model.

**Language model**, Qwen2.5 14B running locally with Ollama on a laptop. Half of the texts in each test have a hidden problem:

| | Own test, 36 texts | Texts by two other people, 20 texts |
|---|---|---|
| Problems found | 14 of 18 | 10 of 10 |
| False alarms | 3 of 18 | 4 of 10 |
| Found by the written checks alone | 0 of 18 | 0 of 10 |

The instructions to the model were not changed between the tests. The problems from the other people were often stated more openly, which makes them easier to find.
Two of their four false alarms confused shared folders or calendars with a shared login. The other two were tasks that the demo has no workflow for.

In the first run of the own test, 7 texts got no answer, because of timeouts, crashes and a model that got stuck with its tools. After technical fixes, only those texts were asked again.
Five of them were answered only by a last, simple question without tools. The model said "no problem" to all five, and two of these were wrong. So the app does not trust such an answer and tells the reviewer to read the text.

The problems missed in the own test were a replaced invoice, a request to skip the approval, an item still in daily use and an own repair.
Its three false alarms were misread company rules, such as treating every mention of a discount as a problem.
Both tests are small, so other texts can give different numbers. When there is no answer, the reviewer is told to read the text.

**EEG tiredness model**, always tested on a person it had never seen (15 people, 25 sessions, 5,248 examples):

| Model, 90 s average | Balanced accuracy | 95% interval | AUC |
|---|---|---|---|
| Boosted trees | 79% | 74–85% | 0.88 |
| Linear model | 78% | 72–83% | 0.87 |
| Neural network (EEGNet) | 76% | 69–83% | 0.89 |
| Input chosen automatically in a nested test | 76% | 68–83% | 0.87 |
| Only a clock, no average | 37% | 28–45% | 0.32 |

50% is guessing. The accuracy is the mean over the 14 people who had both alert and tired moments. It ranges widely between people.
A first test with four people gave 76% and suggested that a clock is almost as good. More people showed that this was wrong.
The settings of the trees, the linear model and the clock were fixed in that first test and not changed afterwards.

**Simulation of review rules.** How often tired people miss mistakes is assumed, not measured:

| Rule | Bad actions approved | Reviews per action |
|---|---|---|
| One approval | 19.8% | 1.00 |
| Second person for every high-risk action | 9.6% | 1.05 |
| VierAugen, tiredness detected correctly 80% of the time | 9.4% | 1.03 |
| VierAugen, perfect detection | 7.8% | 1.03 |
| Two approvals for everything | 2.7% | 1.92 |

Below about 80% accuracy, the simple high-risk rule is better. The EEG model is close to that, at 79%.

**n8n:** tested with n8n 2.50. A rejected payment stopped. An approved one continued only after the second person.

## Limits

- All companies, people and records are made up.
- The EEG recordings come from a driving simulator. They do not show that the model works for office reviewers.
- Attention scores and brain data are sensitive. This project uses public recordings only and is not meant for monitoring employees.
- Reviewer names are typed in, not verified. Real use needs a company login.
- Zapier, Make and the Docker setup have not been tested yet.

## Next steps

- Fewer false alarms, measured with new texts that nobody has seen yet
- Study with volunteers to replace the assumed numbers

## Data

Cao, Z., Chuang, C.-H., King, J.-K. & Lin, C.-T. (2019). Multi-channel EEG recordings during a sustained-attention driving task. *Scientific Data* 6:19. [doi.org/10.1038/s41597-019-0027-4](https://doi.org/10.1038/s41597-019-0027-4). The recordings are not part of this repository. `eeg/` contains the code to prepare them, train and test.

## Built with

Python, LangGraph, FastAPI, MCP, n8n, scikit-learn, LightGBM, PyTorch, MNE, Streamlit, SQLite, pytest

## License

MIT. You can use, change and share it, also commercially.
