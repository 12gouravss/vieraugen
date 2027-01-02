# VierAugen: fatigue-aware approval for AI automations

[![Tests](https://github.com/12gouravss/vieraugen/actions/workflows/tests.yml/badge.svg)](https://github.com/12gouravss/vieraugen/actions/workflows/tests.yml)

**[Live demo](https://vieraugen-a8cbeddk3ovbhqurz7t9aq.streamlit.app/)**

![Review desk](media/review-desk.png)

AI agents can now pay invoices, refund customers and give people system access. At the end, a person is supposed to approve it.
But after a few hundred approvals people get tired and just click yes. So VierAugen checks the action, and it also checks if the reviewer is still paying attention.

The name comes from the *Vier-Augen-Prinzip*, the German rule that two people check important decisions.

This is my project from the AI internship programme at Pantech Solutions, and I am still adding new ideas to it.

## Check an e-invoice in one minute

A ZUGFeRD invoice is a PDF with hidden XML data. People look at the PDF, but software books the data. VierAugen compares the two:

```bash
python -m vieraugen invoice invoice.pdf      # or an XRechnung as XML
```

```
Please look at:
- The PDF shows another bank account (DE89370400440532013000) than the machine data
```

It also checks the sums, the bank account number and hidden instructions to AI tools. Sent to the review desk or `POST /einvoice`, an invoice is also checked for repeated numbers and for a bank account that differs from the last approved invoice of that supplier.
Everything runs on your computer. Made-up invoices to try are in `examples/einvoices`.

**A normal PDF** has no machine data. If a language model is set up, it reads the supplier, number, date, amounts and bank account. Written checks then keep only values that really stand in the PDF, test the bank account number and add up the amounts. What is unclear stays empty, and a person always has to compare the result.

## How it works

1. **An automation asks for approval** through the REST API, n8n or MCP.
2. **Written checks and an isolation forest** compare the action with independent company records.
3. **A language-model agent reads the free text.** It searches the company rules (BM25 plus TF-IDF, rank fusion), can look up records, and must quote the words it relies on. Each warning gets a second look. If the model no longer agrees with its warning, it becomes a hint: still visible, but without raising the risk. Reviewers can mark wrong warnings, and the second look sees them next time.
4. **The reviewer's attention is estimated** from pace, long pauses, approvals in a row, time without a break, check questions and hidden attention tests. A second signal, such as an EEG model, can be added.
5. **The rule adapts:**

| | Reviewer alert | Reviewer tired or unclear |
|---|---|---|
| **Low risk** | One approval | One approval and a check question |
| **High risk** | One approval with evidence | A second person must approve |

6. **The automation gets a signed callback**, and everything is logged in an audit trail where later changes are detectable.

The demo includes supplier payments and e-invoices (finance), customer refunds (customer service) and system access (IT).
Your own automation is a short YAML file, with no Python needed.

## Safety decisions

- Automations and reviewers use different keys, so an automation cannot approve its own request. The MCP server has no approval tool.
- The language model can never lower the risk that the written checks found. It can only withdraw its own warning, and the withdrawn warning stays visible. Its tools only read. A quote that is not in the text, or a rule that does not exist, is dropped.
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

Available checks: `exists`, `equals`, `max_over`, `limit`, `allowed`, `unique`, `remembered`, `hidden_instruction`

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
| Apps that support MCP | Start `mcp_server.py` with `VIERAUGEN_URL` and `VIERAUGEN_KEY` |
| Invoices | `POST /einvoice` with the XML or PDF file as the body. A normal PDF needs a language model |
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

**E-invoices**, public sample files from the [ZUGFeRD corpus](https://github.com/ZUGFeRD/corpus) and the [XRechnung test suite](https://github.com/itplr-kosit/xrechnung-testsuite):

| | Files used to write the rules | Files kept aside |
|---|---|---|
| Files | 131 | 158 |
| Without a warning | 114 | 135 |
| Manipulated invoices found | 92 of 92 | 97 of 97 |

For the manipulated invoices, one value in the machine data was changed: the invoice number, the amount or the bank account. Only files that passed all checks before were used.
In the first run, 23 of the files kept aside got a warning. I checked each one: 18 were right, mostly invalid bank account numbers in the samples, and 5 were wrong. After fixing these, 2 files in an old draft format are refused, and 3 short invoices only get a note, because their data contains no bank account to compare.
Real invoices will be messier than sample files, and many samples are similar to each other. If someone changes the PDF and the data in the same way, comparing them finds nothing. Only the remembered bank account can help then.

**Invoice reader**, 16 public sample invoices that I kept aside while writing the instructions for the model. The machine data inside the files is the answer key, and the reader never sees it.

| | Fields right | Wrong | Left empty |
|---|---|---|---|
| Simple rules, no model | 47 of 96 | 16 | 33 |
| Qwen2.5 3B | 81 of 96 | 11 | 4 |
| Qwen2.5 7B | 87 of 96 | 8 | 1 |

The 7B model read every field right on 10 of 16 invoices. It needed about 60 seconds per invoice on a GitHub computer without a graphics card, the 3B model 29 seconds.
Without the written checks the 7B model had 9 wrong values, the 3B model 14. The checks drop a value that is not in the PDF, but they cannot notice every mistake: on 3 invoices the 7B model had a wrong value and no special warning. So every invoice read this way goes to a person with the note to compare it with the PDF.
I also let the model try again after a failed check. It took longer and changed at most one or two fields, so I left that out.
**Other PDFs.** I also tried 13 sample invoices from the open-source project [invoice2data](https://github.com/invoice-x/invoice2data), such as AWS, Coolblue and bol.com, in English, German, French and Dutch. And I made 10 PDFs that are no invoices, for example a payment reminder, an offer, a payslip and a CV.

| | Result |
|---|---|
| Fields right, Qwen2.5 7B | 64 of 76 (6 wrong, 6 left empty) |
| Fields right, simple rules | 32 of 76 (6 wrong, 38 left empty) |
| Invoices wrongly called something else | 0 of 13 |
| Other documents noticed by the model alone | 5 of 10 |

The model took a payment reminder for an invoice and gave no warning. So a written check now looks at the title as well. It names 7 of the 10 documents, and the model had noticed the other 3. None of 47 real or sample invoices is stopped by it. I wrote this check after seeing the 10 documents, so it needs new ones for a fair test. The same is true for two small repairs after this run, a date style and an unusual way to write a bank account.

In the first test there are only 16 invoices, some samples share a supplier with the ones I used for the instructions, and real invoices look different. Scans without text are refused.

**Written checks**, 7,500 made-up actions: every planted mistake that a check covers was found, and 1.3% of correct actions were flagged by mistake.
The planted mistakes match the checks, so this shows that the checks work, not that every real mistake would be found.
Problems visible only in free text were missed in 98% of cases. That is the job of the language model.

**Language model**, Qwen2.5 14B running locally with Ollama on a laptop.

The main test uses 20 new texts by two people who had not written any before, 10 of them with a hidden problem. The instructions, the company rules and the condition for keeping the second look were fixed before the run:

| 20 new texts | Without second look | With second look |
|---|---|---|
| Problems found | 10 of 10 | 10 of 10 |
| False alarms | 5 of 10 | 3 of 10 |

With only 10 texts of each kind, the true rates can be quite different: 72 to 100% of problems found and 11 to 60% false alarms (95% intervals).
All three false alarms were among the four harmless texts that fit a workflow of the demo. One was a plain misreading. In the other two, the text did not match the made-up request it was attached to, which may have caused the warning. They still count as false alarms.
One problem was found for a wrong reason: a complaint that should be closed to improve the figures was called a possible safety issue.

**Rule by rule.** In a first practice round, the model missed problems that broke a rule without using its words, such as food for 40 guests when 60 were ordered. So when the first look finds nothing, the agent now compares the text with every company rule, one after the other. I set the condition before the run: it stays only if it finds more problems with at most one more false alarm. On 60 new practice texts:

| 60 practice texts | Without | With rule by rule |
|---|---|---|
| Problems found | 22 of 30 | 27 of 30 |
| False alarms | 3 of 30 | 4 of 30 |

It found five more problems, for example "I handed in my notice yesterday" in a request for more access. The new false alarm was a supplier with a new phone number and the same bank account. The practice texts are synthetic, so this compares two versions and does not prove how accurate the agent is on real texts. Harmless texts need one more question to the model, so the check takes longer.

**Earlier tests**, before the second look was added. Half of the texts in each test have a hidden problem:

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
With the second look and two clearer rules, the same 56 texts give 22 instead of 24 of 28 problems and 3 instead of 7 false alarms in 28. These texts were used to improve the rules, so this is no fair test. The two lost warnings are still shown as hints.

All tests are small, so other texts can give different numbers. When there is no answer, the reviewer is told to read the text.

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

- The e-invoice check is no full validation against EN 16931 and no tax advice. Use the official [KoSIT validator](https://github.com/itplr-kosit/validator) for the formal check.
- Scanned PDFs without machine data cannot be read.
- All companies, people and records are made up.
- The EEG recordings come from a driving simulator. They do not show that the model works for office reviewers.
- Attention scores and brain data are sensitive. This project uses public recordings only and is not meant for monitoring employees.
- Reviewer names are typed in, not verified. Real use needs a company login.
- Zapier, Make and the Docker setup have not been tested yet.

## Next steps

- Find the problems that are still missed, such as a shared simple password or a printer who offers to redo wrong posters
- The 120 practice texts in `experiments/` are synthetic and have simple patterns: a plain word counter trained on one half gets 73% of the other half right (50% is guessing). So they are for finding mistakes, not for proving accuracy
- Final test with texts by other people, where a second person marks the problems without seeing the answers of the writer
- Try it next to the normal process of a small company, with real e-invoices and requests
- Study with volunteers to replace the assumed numbers

## Data

Cao, Z., Chuang, C.-H., King, J.-K. & Lin, C.-T. (2019). Multi-channel EEG recordings during a sustained-attention driving task. *Scientific Data* 6:19. [doi.org/10.1038/s41597-019-0027-4](https://doi.org/10.1038/s41597-019-0027-4). The recordings are not part of this repository. `eeg/` contains the code to prepare them, train and test.

## Built with

Python, LangGraph, FastAPI, MCP, n8n, scikit-learn, LightGBM, PyTorch, MNE, Streamlit, SQLite, pytest

## License

MIT. You can use, change and share it, also commercially.
