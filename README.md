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

Three automations are included: supplier payments (finance), customer refunds (customer service) and system access (IT).
A new one is a short YAML file in `workflows/`, with no Python needed.

## Safety decisions

- Automations and reviewers use different keys, so an automation cannot approve its own request. The MCP server has no approval tool.
- The language model can raise the risk of an action but never lower it. Its tools only read. A quote that is not in the text, or a rule that does not exist, is dropped.
- Callbacks go only to addresses on an allowed list, are signed with HMAC and retried. The automation confirms the decision with a second call before acting.
- Repeated requests with the same `Idempotency-Key` create one approval.
- A poor or missing tiredness signal never relaxes the rules.

## Run it

Demo app: `pip install -r requirements.txt`, then `streamlit run app.py`

API, app and n8n together: put `VIERAUGEN_KEY`, `VIERAUGEN_REVIEW_KEY` and `VIERAUGEN_SECRET` (three different long random values) in `.env`, then `docker compose up`.
The API documentation is at `localhost:8000/docs`.

For n8n, import `connect/n8n_workflow.json`, add a *Header Auth* credential with the name `x-api-key` and your automation key, and set the address in the *Settings* step (`http://api:8000` with Docker).

The language model is optional. Any OpenAI-compatible service works: `LLM_API_KEY`, `LLM_BASE_URL` (default Groq) and `LLM_MODEL` (default `openai/gpt-oss-120b`).

Tests: `pip install -r requirements-dev.txt`, then `pytest`

## Results so far

**Written checks**, 7,500 made-up actions: every planted mistake that a check covers was found, and 1.3% of correct actions were flagged by mistake.
The planted mistakes match the checks, so this shows that the checks work, not that every real mistake would be found.
Problems visible only in free text were missed in 98% of cases. That is the job of the language model.

**Language model:** not measured yet. The test set is ready: 36 hand-written texts, half of them with a hidden problem (`experiments/text_check.py`).

**EEG tiredness model**, tested on a person it had never seen (4 people, 7 sessions, 1,244 examples):

| Model | Balanced accuracy | Correct for the driver who stayed alert |
|---|---|---|
| EEG, linear model, 90 s average | 76% | 100% |
| Only a clock | 74% | 39% |
| EEG, boosted trees, 90 s average | 66% | 100% |
| EEG, neural network (EEGNet), 3 s | 50% | 93% |

The EEG model is hardly better than a clock overall, but it does not call alert people tired just because time has passed.
The average covers three people, because the fourth was never tired. With so few people these numbers are uncertain.

**Simulation of review rules.** How often tired people miss mistakes is assumed, not measured:

| Rule | Bad actions approved | Reviews per action |
|---|---|---|
| One approval | 19.8% | 1.00 |
| Second person for every high-risk action | 9.6% | 1.05 |
| VierAugen, tiredness detected correctly 80% of the time | 9.4% | 1.03 |
| VierAugen, perfect detection | 7.8% | 1.03 |
| Two approvals for everything | 2.7% | 1.92 |

Below about 80% accuracy, the simple high-risk rule is better. The EEG model does not reach that yet.

**n8n:** tested with n8n 2.50. A rejected payment stopped. An approved one continued only after the second person.

## Limits

- All companies, people and records are made up.
- The EEG recordings come from a driving simulator. They do not show that the model works for office reviewers.
- Attention scores and brain data are sensitive. This project uses public recordings only and is not meant for monitoring employees.
- Reviewer names are typed in, not verified. Real use needs a company login.
- Zapier, Make and the Docker setup have not been tested yet.

## Next steps

- Measure the language model, and train the EEG model on all 27 people in the dataset
- Study with volunteers to replace the assumed numbers

## Data

Cao, Z., Chuang, C.-H., King, J.-K. & Lin, C.-T. (2019). Multi-channel EEG recordings during a sustained-attention driving task. *Scientific Data* 6:19. [doi.org/10.1038/s41597-019-0027-4](https://doi.org/10.1038/s41597-019-0027-4). The recordings are not part of this repository. `eeg/` contains the code to prepare them, train and test.

## Built with

Python, LangGraph, FastAPI, MCP, n8n, scikit-learn, LightGBM, PyTorch, MNE, Streamlit, SQLite, pytest
