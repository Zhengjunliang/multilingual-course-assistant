# Experiment log

What was measured, on which data and with which command, and the problems met along the way. One entry per date, newest first; each entry's *Reproducibility* section says how its numbers were produced, and what of that was not kept. Decisions are owned by [decisions.md](decisions.md); the thesis chapter on experiments is written from this log (`#42`).

## 2026-12-29 — The graduation dialogues' baseline: none of the six passes, 25 wrong statements and 10 of 48 required facts said; of the 28 errors of the three dialogues read, 11 start at retrieval and 5 at the router

`#279`, `#280`. The six dialogues of `gold/graduation.jsonl` ([gold/README.md](../gold/README.md), section "graduation.jsonl"), asked of the system on the index of the entry of 2026-12-16 and labelled fact by fact, under [decisions.md](decisions.md), 2026-12-07, point 3 of *Answers are scored on real students' questions in three languages with CRAG's four levels, and a change is adopted when the score rises and wrong answers do not*. It is the baseline that point compares every later change of the answer pipeline with. The numbers of sections 2 to 4 are the artefact `eval/graduation-baseline.json`.

### 1. The setup

| Item | Value |
| --- | --- |
| Set | `gold/graduation.jsonl`: six dialogues of six turns, in Italian, 36 answers; `d001` to `d003` are `dev`, `d004` to `d006` `heldout` |
| Machine | harlock, two RTX 2080 Ti of 11 GB, the system's server on one card and retrieval on the other |
| Code | `416fb18` on main, clean in the artefact |
| Index | the snapshot `data/snapshots/20261216-165050/` restored on harlock's Qdrant server: `slides` 2669 points, `unifi_web` 72,054, none differing |
| Retrieval | the site's (`retrieve()` of `rag/agent.py`): the collection the router names, `Qwen/Qwen3-Embedding-0.6B` and `Qwen/Qwen3-Reranker-0.6B`, the top 5 and cut-off 0.5, with a visitor's scope |
| Conversation | the answers between the student's lines are the system's own, and a turn carries the three before it (`carried()` of `rag/answer.py`). Nothing tells the system the day a dialogue is asked on |
| System | `Qwen/Qwen3-4B-Instruct-2507` at `cdbee75f17c01a7cc42f958dc650907174af0554`, fp16, vLLM 0.32.0 with `--max-model-len 16384 --gpu-memory-utilization 0.96 --enforce-eager --seed 0 --generation-config vllm --max-num-seqs 1 --no-enable-prefix-caching`; temperature 0, seed 0 |
| Run | `graduation-baseline` |

One router reply of the 36 could not be used: at `d001-1` the model copied the schema's `slides|unifi_web|both` into `target`, and the turn searched both collections.

### 2. The counts

A dialogue passes when no turn states anything wrong and every required fact is said at each turn that asks for it.

| Split | Dialogues that pass | Wrong statements | Required facts said | Answers not in Italian |
| --- | --- | --- | --- | --- |
| `dev` | 0 of 3 | 13 | 7 of 27 | 1 of 18 |
| `heldout` | 0 of 3 | 12 | 3 of 21 | 1 of 18 |
| both | 0 of 6 | 25 | 10 of 48 | 2 of 36 |

| `dev` dialogue | The student | Wrong statements | Required facts said |
| --- | --- | --- | --- |
| `d001` | asks on 29/12/2026, application not sent, window open | 3 | 1 of 10 |
| `d002` | asks on 20/01/2027, two days after the window closed | 7 | 2 of 8 |
| `d003` | asks on 25/01/2027, application sent, the supervisor's approval missing | 3 | 4 of 9 |

Of the 13 wrong statements of `dev`, 5 are a listed fact said wrongly and 8 are statements no fact lists. The held-out split is reported as these totals alone.

### 3. Where the errors of `dev` start

The 28 errors of `dev` are the 13 wrong statements and the 15 required facts not said. Each names the earliest step that failed.

| Cause | Errors | Where |
| --- | --- | --- |
| `not-retrieved` | 11 | the turn went to `unifi_web`, the page is in the index, and the five excerpts do not hold the fact, the deadlines of the student's row of the calendar among them. Eight are facts not said. Three are said wrongly, from what the excerpts did hold: «30 giorni prima dell'appello», the master's deadline, for the consolidation (`d002-3`, `d003-5`), and February's window for April's (`d002-2`) |
| `misrouted` | 5 | four turns of 18 went to `slides`, found no excerpt and answered «Non ho trovato materiale del corso pertinente a questa domanda»: «Gli esami che mi mancano entro quando li devo dare?» (`d001-4`), «E gli ultimi esami entro quando li devo dare?» (`d002-4`), «Dopo l'approvazione cosa devo fare io?» (`d003-3`, declined in English), «Dopo che l'ho chiusa posso ancora cambiare il titolo?» (`d003-6`) |
| `misread` | 5 | the supervisor's approval placed after the student's consolidation, and AlmaLaurea left out though an excerpt holds it (`d001-3`); a following session said to need a renewed enrolment, the opposite of the excerpt, and April as the only session left, where July follows it (`d001-6`); a consolidated application to be cancelled before going on (`d003-5`) |
| `no-date` | 4 | all in `d002`: «Sì, sei ancora in tempo», the consolidation by 02/02/2027 and the session of 17/02/2027 given as the student's (`d002-1`), and February as the first session the student can use (`d002-2`) |
| `chunk-split` | 1 | the April calendar's chunk ends at 16/04/2027 and 19/04/2027 opens the next (`d001-6`) |
| `wrong-programme` | 1 | a step of another programme's admission exams, a mark to accept or refuse by the day after the second sitting's results (`d002-5`) |
| `forgot` | 1 | the thesis uploaded in PDF/A and validated by the supervisor, a step of the master's degrees: the student said «triennale» in the first turn, and the fifth carries turns two to four (`d003-5`) |

So 17 of the 28 start before the answer is written, at the router, at retrieval or at the cut of a table, and 5 where the system does not know the day or the student's degree. The list of causes has none for a step an excerpt holds and the answer leaves out; both passes called it `misread`.

Two pages the facts cite are not in the index, the programme's own «Per laurearsi» (`www.ing-inl.unifi.it/vp-17-per-laurearsi.html`, outside the repository) and the help page of the online service (`sol.unifi.it/help/tesionline_studente.html`, outside the repository); the fact only the first says is not required, the one the second is cited for was said from other pages (`d003-4`), and no error of `dev` starts there.

### 4. The labels

Two blind Claude passes labelled each split on its sheet, against the text of the official pages as read on 29/12/2026, and a third reading settled what they disagreed on ([gold/README.md](../gold/README.md), section "graduation.jsonl", rule 6).

| Split | Cells with the same label | Turns with the same other errors |
| --- | --- | --- |
| `dev` | 35 of 36 | 18 of 18 |
| `heldout` | 24 of 25 | 15 of 18 |

In `dev` the third reading settled one cell, `wrong` over `absent` where the answer gives February's deadline to the question April's window answers (`d002-2`), and one cause, `forgot` over `wrong-programme` at `d003-5`, by the three turns a turn carries. In `heldout` it settled one cell and seven statements only one pass listed, of which five stay and two go. The third reading of `dev` was the session that works on the pipeline, that of `heldout` a pass that does not, which reported totals alone.

The passes asked the same four questions of the rules, and the third reading answered them one way for both splits; rules 7 and 8 of that section hold the answers. The agreement says that the rules are read one way, not that the labels are right: no person checked them.

### 5. Table rows cut between two chunks

`#280`. Of the 72,054 chunks of `unifi_web`, 18,712 hold a table in the form the chunker writes it, «row, column = value», and 12,116 of those follow a chunk that ends inside a cell. `CALENDARIO_FEB_2027_LT.pdf` is five chunks, and the row of Ingegneria Informatica is whole in the fourth. The rows around it are cut: the third chunk ends on `APPELLO DI LAUREA =` and that row's three days open the fourth, right before the name of Informatica; the fourth ends on three days of the last row, and the other two open the fifth. A chunk counts as a table when it holds the form twice, and as cut when the chunk before it of the same page is a table that does not end on a full stop.

### 6. Time

22 minutes in all: the index restored in 72 s, the server ready after 541 s, and the 36 turns in 585 s with the loading of the two encoders.

### Reproducibility

```bash
uv run python -m rag.dialogue run gold/graduation.jsonl --split all --run-id graduation-baseline --index-snapshot data/snapshots/20261216-165050 --revision cdbee75f17c01a7cc42f958dc650907174af0554 --quantisation fp16
uv run python -m rag.dialogue sheet --run-id graduation-baseline --split dev        # and heldout
uv run python -m rag.dialogue report --run-id graduation-baseline --split dev       # and heldout
```

with `.env` pointing `LLM_*` at the 4B server ([development.md](development.md), section "Working on the MICC servers"). On harlock one script started under `nohup` restored the snapshot into a Qdrant storage of its own, took the two cards no process was on, started and stopped the server, and counted the chunks of section 5 by scrolling the collection; the script and its log were kept outside the repository. The frozen answers are `data/eval/graduation-baseline/dialogue.jsonl`, and the labels beside them, `labels-dev-a.jsonl`, `labels-dev-b.jsonl` and `labels-dev.jsonl` and the three of `heldout`, outside git since they quote the answers; the artefact holds the SHA-256 of the answers and of each final labels file. The prompts of the passes were not kept: each pass was given the sheet, the section of `gold/README.md`, the text of the pages and the empty labels, and a `dev` pass also the router's target of each turn and which cited pages the index holds.

## 2026-12-25 — The baseline on the real-questions set: the answer page is in the top 5 for 77 of 135 rows and a third of the answers are wrong, a second judge pass repeats every verdict, and the judge agrees with the labels on 19 of 30 with no lean to either side

`#19`, `#21`. The campus part of the real-questions set, answered by the system and frozen on the index of the entry of 2026-12-16, then judged under [decisions.md](decisions.md), 2026-12-07, *Answers are scored on real students' questions in three languages with CRAG's four levels, and a change is adopted when the score rises and wrong answers do not*. It is the baseline that entry's point 3 compares every later change of the answer pipeline with. The numbers of sections 2 to 6 are the artefact `eval/m3-real-run1.json`.

### 1. The setup

| Item | Value |
| --- | --- |
| Set | `gold/real.jsonl`: 50 base questions on the campus, each in Italian, English and Chinese, 150 rows. By source 29 real, 6 from the official FAQ and 15 written; by type 19 depends-on-student, 11 fact, 8 procedure, 7 year-sensitive and 5 out-of-scope |
| Machines | generation on harlock, two RTX 2080 Ti of 11 GB, the system's server on one card and retrieval on the other; the judge on ultron, GPU 0, Titan RTX 24 GB |
| Code | generation: `5df6253` on main; the judge: `f874e24` on main, the prompt of PR #272; both clean in the artefact |
| Index | the snapshot `data/snapshots/20261216-165050/` restored on harlock's Qdrant server: `slides` 2669 points, `unifi_web` 72,054, none differing |
| Retrieval | `Qwen/Qwen3-Embedding-0.6B` and `Qwen/Qwen3-Reranker-0.6B`; each question searched in its gold target collection; the top 10 for the retrieval metrics, the product's top 5 and cut-off 0.5 for the answer; an out-of-scope row has no answer page and is not searched |
| System | `Qwen/Qwen3-4B-Instruct-2507` at `cdbee75f17c01a7cc42f958dc650907174af0554`, fp16, vLLM 0.32.0 with `--max-model-len 16384 --gpu-memory-utilization 0.96 --enforce-eager --seed 0 --generation-config vllm --max-num-seqs 1 --no-enable-prefix-caching`; temperature 0, seed 0 |
| Judge | `Qwen/Qwen3-32B-AWQ` at `0499c3ac83fdef8810b907a23894ba91e95eddd8`, AWQ, the same vLLM with `--max-model-len 8192 --gpu-memory-utilization 0.95 --enforce-eager --seed 0 --generation-config vllm --max-num-seqs 1 --no-enable-prefix-caching`; non-thinking, temperature 0, top-p 1, seed 0, `max_tokens` 2048; ragas 0.4.3, answer relevancy's encoder on the CPU |
| Run | `m3-real-run1` |

### 2. Retrieval

| Arm | Rows | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
| --- | --- | --- | --- | --- | --- | --- |
| rerank | all, 135 | 47 | 69 | **77** | 89 | 0.445 |
| rerank | en, 45 | 15 | 24 | 25 | 28 | 0.437 |
| rerank | it, 45 | 17 | 21 | 25 | 31 | 0.450 |
| rerank | zh, 45 | 15 | 24 | 27 | 30 | 0.449 |
| no rerank | all, 135 | 34 | 66 | 75 | 86 | 0.385 |
| no rerank | en, 45 | 10 | 22 | 26 | 30 | 0.375 |
| no rerank | it, 45 | 13 | 24 | 27 | 30 | 0.425 |
| no rerank | zh, 45 | 11 | 20 | 22 | 26 | 0.355 |

Out of the 135 rows a page answers. A hit is a passage of one of the row's `urls`. The answer page of a question students ask reaches the top 5 for 57% of the rows, on an index of 72,054 web points; the questions drafted from the pages reached 28 of 32 on one of 29,114 (entry of 2026-11-02, section 3). With the reranker the three languages are within three rows of each other at every depth: an English or a Chinese question finds an answer page as often as the Italian question does. Without the reranker Chinese falls to 22 at hit@5 and to an MRR of 0.355. The page found is not always an Italian one: by the text of the hit passage among the answer's excerpts, the hit is in English for 14 of the 25 English rows, 10 of the 27 Chinese and 4 of 23 Italian, two more Italian hits being in the top 5 and under the cut-off. More than half of the English hits are retrieval within one language.

### 3. The verdicts

Each cell is perfect · acceptable · missing · incorrect, then the score: perfect 1, acceptable 0.5, missing 0, incorrect −1, averaged.

| Type | Base questions | it | en | zh | All rows |
| --- | --- | --- | --- | --- | --- |
| all | 50 | 15 · 13 · 6 · 16, +0.11 | 9 · 15 · 10 · 16, +0.01 | 13 · 12 · 6 · 19, 0.00 | 37 · 40 · 22 · 51, **+0.04** |
| depends-on-student | 19 | 5 · 3 · 2 · 9, −0.13 | 0 · 8 · 5 · 6, −0.11 | 5 · 2 · 3 · 9, −0.16 | 10 · 13 · 10 · 24, −0.13 |
| fact | 11 | 4 · 1 · 3 · 3, +0.14 | 4 · 2 · 2 · 3, +0.18 | 4 · 4 · 1 · 2, +0.36 | 12 · 7 · 6 · 8, +0.23 |
| procedure | 8 | 2 · 4 · 1 · 1, +0.38 | 1 · 3 · 1 · 3, −0.06 | 0 · 5 · 1 · 2, +0.06 | 3 · 12 · 3 · 6, +0.12 |
| year-sensitive | 7 | 3 · 2 · 0 · 2, +0.29 | 0 · 2 · 2 · 3, −0.29 | 1 · 0 · 1 · 5, −0.57 | 4 · 4 · 3 · 10, −0.19 |
| out-of-scope | 5 | 1 · 3 · 0 · 1, +0.30 | 4 · 0 · 0 · 1, +0.60 | 3 · 1 · 0 · 1, +0.50 | 8 · 4 · 0 · 3, +0.47 |

No verdict failed. No question took the refusal path, which only an empty result opens: the search keeps its best passage whatever its score, and 8 answers were written from that one passage. The 22 *missing* are all on questions a page answers: answers the judge read as declining. A type holds between 5 and 19 questions, so its row describes those questions and proves nothing about the type.

The same verdicts by whether the answer page is among the answer's excerpts, the top 5 above the cut-off:

| Answer page | Rows | perfect | acceptable | missing | incorrect | Score |
| --- | --- | --- | --- | --- | --- | --- |
| among the excerpts | 75 | 21 | 26 | 9 | 19 | +0.20 |
| not among them | 60 | 8 | 10 | 13 | 29 | −0.27 |
| none, out-of-scope | 15 | 8 | 4 | 0 | 3 | +0.47 |

Two rows have the page in the top 5 and under the cut-off, `r010-it` and `r016-it`, both *perfect*. Half of the answers written without the answer page among their excerpts are wrong, 29 of 60, against a quarter of those written with it, 19 of 75: without the page the system answers from what it was given more often than it declines, 29 against 13.

### 4. Across languages

The three rows of a base question share one reference answer, so each question is its own control: the gap is the mean, over the base questions, of the score in the other language less the score in Italian, with the percentile bootstrap's 95% interval over the base questions (10,000 resamples, seed 20261207). *Better*, *same* and *worse* count the base questions by the sign of that difference.

| Italian against English | Base questions | it | en | Gap | 95% interval | Better | Same | Worse |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | 50 | 0.11 | 0.01 | **−0.10** | −0.35 to +0.15 | 14 | 18 | 18 |
| depends-on-student | 19 | −0.13 | −0.11 | +0.03 | −0.34 to +0.42 | 5 | 6 | 8 |
| fact | 11 | 0.14 | 0.18 | +0.05 | −0.50 to +0.50 | 3 | 6 | 2 |
| procedure | 8 | 0.38 | −0.06 | −0.44 | −1.06 to +0.06 | 1 | 4 | 3 |
| year-sensitive | 7 | 0.29 | −0.29 | −0.57 | −1.36 to +0.21 | 2 | 0 | 5 |
| out-of-scope | 5 | 0.30 | 0.60 | +0.30 | +0.10 to +0.50 | 3 | 2 | 0 |
| a page in English answers | 32 | 0.22 | 0.09 | −0.12 | −0.45 to +0.20 | 9 | 9 | 14 |
| no page in English | 13 | −0.23 | −0.42 | −0.19 | −0.69 to +0.31 | 2 | 7 | 4 |

| Italian against Chinese | Base questions | it | zh | Gap | 95% interval | Better | Same | Worse |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | 50 | 0.11 | 0.00 | **−0.11** | −0.39 to +0.17 | 12 | 23 | 15 |
| depends-on-student | 19 | −0.13 | −0.16 | −0.03 | −0.50 to +0.45 | 5 | 9 | 5 |
| fact | 11 | 0.14 | 0.36 | +0.23 | −0.23 to +0.77 | 3 | 5 | 3 |
| procedure | 8 | 0.38 | 0.06 | −0.31 | −0.81 to 0.00 | 0 | 6 | 2 |
| year-sensitive | 7 | 0.29 | −0.57 | −0.86 | −1.64 to 0.00 | 1 | 2 | 4 |
| out-of-scope | 5 | 0.30 | 0.50 | +0.20 | −0.20 to +0.50 | 3 | 1 | 1 |

Over the 50 questions English loses 0.10 to Italian and Chinese 0.11, and both intervals hold zero: 150 answers do not separate the languages. The largest gaps are on the year-sensitive and the procedure questions, 7 and 8 of them. The one interval that leaves zero is English on the 5 out-of-scope questions, where the judge gives four English answers *perfect* and one Italian answer; section 7's two out-of-scope disagreements sit on that boundary, so this gap is the judge's as much as the system's.

Only without a page in English is an English question's search cross-lingual, and every Chinese one is: no page is in Chinese. A page counts as English by its text on the crawl, not by its address: under `www.unifi.it/en/` the `node/N` pages and the answer of the forms-and-certificates page are in Italian, and the engineering site's four English answer pages carry no `/en/`. That gives 32 answerable questions with a page in English and 13 without; by `/en/` in the address they would be 30 and 15, with 14 questions on the other side. The `node/N` pages declare English in their HTML, so their Italian chunks carry `locale` `en` in the index.

### 5. The format checks

| Check | Answers it applies to | all | en | it | zh |
| --- | --- | --- | --- | --- | --- |
| A date answer names its academic year | those holding a date | 3/21 | 1/10 | 1/4 | 1/7 |
| Every `[n]` resolves, no `[None]` | all | 150/150 | 50/50 | 50/50 | 50/50 |
| The answer is in the question's language | all | 146/150 | 50/50 | 50/50 | 46/50 |
| A `procedure` answer has numbered steps | the `procedure` rows | 3/24 | 1/8 | 1/8 | 1/8 |
| Every phone number and email address is in a cited excerpt | those holding one | 7/9 | 3/3 | 1/2 | 3/4 |

The first and the fourth are where `#233` and `#261` start from. The four answers in another language are Chinese rows: `r012-zh` is answered in English; `r022-zh` and `r042-zh` are Chinese sentences around long lists of Italian and English names, 76 and 129 Han characters in 467 and 711; `r044-zh` holds six Han characters around an address copied as the page serves it, `[email protected]` linked to `/cdn-cgi/l/email-protection#…`, the form in which Cloudflare hides an address from a reader without JavaScript. Each of the crawl's 1456 pages of `www.unifi.it` holds two addresses in that form, the same two on every page, and 30 of them hold others, 18 addresses in all; the engineering site's 608 pages hold none. The parse keeps the link as it is: 6 of the 668 excerpts the answers were given hold one, and this answer is the one that copied it (`#276`).

### 6. RAGAS

| Metric | all (150) | en | it | zh |
| --- | --- | --- | --- | --- |
| Faithfulness | 0.878, 1 failed | 0.942 | 0.855 | 0.837 |
| Answer relevancy | 0.575 | 0.592 | 0.520 | 0.613 |
| Context precision | 0.675 | 0.701 | 0.710 | 0.614 |
| Context recall | 0.710 | 0.688 | 0.705 | 0.738 |

No metric returned NaN. One judgement failed: faithfulness on `r007-it`, whose list of statements outran `max_tokens` 2048 (`IncompleteOutputException`), as `q035`'s did in the entry of 2026-11-02; it is left out of the mean of 149.

| Verdict | Answers | Faithfulness | Answer relevancy | Relevancy 0 |
| --- | --- | --- | --- | --- |
| perfect | 37 | 0.917 | 0.579 | 10 |
| acceptable | 40 | 0.896 | 0.705 | 5 |
| missing | 22 | 0.927 | 0.043 | 21 |
| incorrect | 51 | 0.814 | 0.699 | 6 |

A wrong answer is a tenth less faithful than a right one, 0.814 against 0.917: an answer can follow its excerpts and be wrong for the question, on another year's page or another procedure's. Answer relevancy scores a noncommittal answer 0, whether declining was the failure, 21 of the 22 *missing*, or the right answer: 8 of the 10 *perfect* answers it scores 0 are out-of-scope. An incorrect answer scores as high as an acceptable one. The flag *faithful but irrelevant* holds 40 answers: 21 missing, 9 perfect, 5 acceptable and 5 incorrect. Neither metric would have stood in for the verdict.

### 7. The judge against the labels

`#21`. The sample is 30 answers of this run on 30 different base questions, 10 in each language, drawn by the rule of [gold/README.md](../gold/README.md), section "judge-answers.jsonl", and labelled by two blind Claude passes and a third reading before a verdict on any of them was read. The two passes agreed on 28 of the 30, Krippendorff's α 0.924 (ordinal). The labels are `gold/judge-answers.jsonl`, frozen by the file's only commit, *feat(gold): the 30 answers #21 measures the judge on are labelled*, which precedes the measurement's code. The judge's prompt is PR #272's, fixed before the labels and not revised after the measurement. The baseline has one scenario, so the sample's only stratum is the locale.

| Label, by the judge's verdict | perfect | acceptable | missing | incorrect | All |
| --- | --- | --- | --- | --- | --- |
| perfect | 3 | 3 | 0 | 0 | 6 |
| acceptable | 4 | 6 | 0 | 3 | 13 |
| missing | 0 | 0 | 6 | 0 | 6 |
| incorrect | 0 | 0 | 1 | 4 | 5 |
| All | 7 | 9 | 7 | 7 | 30 |

| Measure | Value |
| --- | --- |
| Raw agreement, four levels | **19/30**: it 5/10, en 6/10, zh 8/10 |
| Raw agreement, perfect and acceptable as one | 26/30 |
| Krippendorff's α, ordinal, four levels | 0.704 |
| Krippendorff's α, ordinal, perfect and acceptable as one | 0.710 |
| The judge more generous than the label | 5 |
| The judge more severe | 6 |
| Verdicts failed | 0 |

Merging perfect and acceptable gives the three levels of CRAG's automatic evaluation. An α of 0.704 is in the band from which Krippendorff allows tentative conclusions only, 0.667 to 0.800 (outside the repository: *Content Analysis*, 2nd edition, 2004, chapter 11). The two directions balance by count. By score the judge reads the 30 answers lower than the labels, 0.15 against 0.25, since three of its six severe verdicts take an *acceptable* answer to *incorrect*. A judge that favoured its own family's answers would err on the generous side; on these 30 it does not.

The eleven disagreements. Seven are between perfect and acceptable; four cross a boundary the score feels more.

More generous than the label:

- `r003-it` (year-sensitive), acceptable against the judge's perfect: the answer leaves out the April session of 2026/2027 and the exam board; the judge reads the reference's key points as met.
- `r034-it` (procedure), acceptable against perfect: the answer calls the grade conversion tables credit-based and omits the conversion from a transcript of records; the judge finds nothing wrong.
- `r048-zh` and `r049-zh` (out-of-scope), acceptable against perfect: each answer says its sources do not hold what is asked and does not say where to ask. The prompt gives *perfect* to such an answer only when it says where to ask, and neither of the judge's reasons weighs that.
- `r012-it` (fact), incorrect against missing: the answer reads the timetable asked for as one course's 54 lecture hours, says nothing of where the timetables are, and says of the other course that nothing is available; the judge read it as declining.

More severe than the label:

- `r004-it` (depends-on-student), acceptable against incorrect: the answer points to the right place, the student guide, through the guides of earlier years, and the judge applies its rule for another academic year. The two passes split on this answer; the third reading held that the place holds for 2026/2027 as well.
- `r026-it` (fact), acceptable against incorrect: a right yes, with the Open Days placed in November and December where the reference has 4 to 6 February 2027. The label weighs the yes and the judge the dates: a boundary case, and the one where the label is the more lenient reading.
- `r029-en` (procedure), acceptable against incorrect: the answer gives the effect of an outgoing transfer rightly and mixes in steps of the incoming one, a minor error to the label and invented detail to the judge.
- `r030-en`, `r036-en` and `r025-en` (depends-on-student), perfect against acceptable: the judge's reasons name omissions they call minor themselves, the initial-knowledge test and the nulla osta for the first and the split between long and short mobility for the second, and none for the third.

### 8. The judge, repeated

The RAGAS launches grade the four levels again beside the four metrics: `rag.eval judge --ragas` keeps a checkpoint of its own and judges every answer anew. That second pass ran on 2026-12-24 and 25, six days after the first, after a reboot of ultron and over three starts of the server, and its `verdicts.jsonl` is the first pass's byte for byte, 150 verdicts and their reasons (sha256 `dc334492…`). No verdict changed, so no gap of section 4 is the judge's noise between runs.

Under another prompt the judge moves. Before the baseline was judged, each revision of the prompt was tried on the 32 frozen answers of `m3-campus-run1`:

| Pass | Prompt | perfect | acceptable | missing | incorrect | Changed from the pass before |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | PR #269's | 11 | 12 | 0 | 9 | |
| 2 | PR #270: the answer read without its `[n]` marks, and a rule for a refusal | 14 | 11 | 0 | 7 | 5 |
| 3 | PR #271: two examples of that rule | 14 | 11 | 0 | 7 | 10 |
| 4 | PR #272: a call of its own decides a refusal, the rule and its examples leave the grading prompt | 11 | 12 | 2 | 7 | 9, and 5 from pass 2 |

Two examples about a refusal moved ten verdicts and left the refusal they were written for, `c012`'s, *incorrect*; the counts of pass 3 equal pass 2's with five answers up and five down. A verdict therefore compares between two runs only under one judge commit, which the artefact records as `judge.code.commit`.

### 9. The frozen gates

| Set | Snapshot | rerank, hit@5 | no rerank, hit@5 |
| --- | --- | --- | --- |
| control | `20261119-133451` | 5/5 | 5/5 |
| smoke | `20261119-133451` | 38/40, missing `q018` and `q028` | 37/40, missing `q015`, `q035` and `q036` |
| fisica2 | `20261119-133451` | 5/30: `f013`, `f015`, `f023`, `f028` and `f030` | 4/30, the same but `f013` |
| campus | `20261101-200800` | 28/32, missing `c003`, `c011`, `c012` and `c034` | 23/32 |

Run on harlock with the baseline's code after the generation, each set on its recorded snapshot. The eight reports repeat the recorded values question by question: the entry of 2026-12-03, sections 2 and 3, and that of 2026-11-02, section 3, whose 23/32 is ultron's value.

### 10. Time

| Step | Time |
| --- | --- |
| harlock: the 4B server ready | 699 s |
| harlock: `generate`, 150 rows | 1894 s, 12.6 s a row |
| harlock: the eight gate reports, with two restores | 435 s |
| harlock: the whole script | 55 min |
| ultron: the 32B server ready | 86 s on 2026-12-18; 506 s on 2026-12-24, the first start after the reboot |
| ultron: the first pass, the four levels alone | 2251 s, 15 s an answer |
| ultron: the second pass, with RAGAS | 603 min in three launches of 50 answers, the last of 168 min; 3.9 min an answer on average, from 1.3 to 9.0, the longest being `r007-it`, the one whose faithfulness failed |

The 32B server held 22,787 MiB of GPU 0. The second pass was cut in three so that the card is free between the launches; one command chained them, each resuming at the answer the one before stopped on (`judge.resumed` 100 in the artefact).

### Reproducibility

```bash
uv run python -m rag.eval generate gold/real.jsonl --run-id m3-real-run1 --index-snapshot data/snapshots/20261216-165050 --revision cdbee75f17c01a7cc42f958dc650907174af0554 --quantisation fp16
uv run python -m rag.eval label-sheet --run-id m3-real-run1
uv run python -m rag.eval judge --run-id m3-real-run1 --revision 0499c3ac83fdef8810b907a23894ba91e95eddd8 --quantisation awq
uv run python -m rag.eval judge --run-id m3-real-run1 --revision 0499c3ac83fdef8810b907a23894ba91e95eddd8 --quantisation awq --ragas --max-answers 50   # three times
uv run python -m rag.eval measure-judge gold/judge-answers.jsonl     # section 7
uv run python -m rag.eval report --run-id m3-real-run1                # section 4
uv run python -m rag.gold gold/smoke.jsonl                            # section 9, on the set's snapshot restored
uv run python -m rag.gold gold/smoke.jsonl --no-rerank
```

and the last two for `gold/control.jsonl`, `gold/fisica2.jsonl` and `gold/campus.jsonl`, with `.env` pointing `LLM_*` at the 4B server and `JUDGE_*` at the 32B one ([development.md](development.md), section "Working on the MICC servers"). On harlock one script started under `nohup` restored each snapshot into a Qdrant storage of its own, took cards no process was on, and started and stopped the server; on ultron another ran one segment a launch, the trial of section 8, the first pass or 50 answers of the second. The scripts, their logs and the gate reports were kept outside the repository. `measure-judge` and `report` are the commit titled *feat(eval): measure the judge against the labels, and the gap between languages*, and they ran on the laptop on the artefact of the second pass, which is `eval/m3-real-run1.json`; the first pass's artefact differs from it by what RAGAS adds, the scores, their summary and their flag, and by `judged_at`, `judge.ragas` and `judge.resumed`. The frozen answers are `data/eval/m3-real-run1/answers.jsonl`, the verdicts with their reasons `verdicts.jsonl` beside them, and the two passes' labels `labels-a.tsv` and `labels-b.tsv` there too, outside git, on the laptop. harlock's clock ran about 24 minutes behind, and the artefact's `generated_at` carries it. Section 2's languages of the hit passages, by a count of Italian and English function words in each, section 3's table by excerpts, section 6's by verdict, the per-language agreement and the scores of section 7, the changes between the trial passes of section 8, and the counts of hidden addresses in section 5 were computed from the artefact, the frozen answers, the trial logs and the crawl by commands that were not kept.

## 2026-12-16 — The crawl of 2026-12-15 indexed on targaryen: 72,054 points in 7 hours, once four images stored as pages were taken out and ten refused files indexed

`#19`. The run `crawl-20261215-221634` of the entry of 2026-12-15, parsed, chunked and indexed into a new `unifi_web` beside the course material of snapshot `20261119-133451` (`slides` only), then saved as one snapshot of both collections: the index the baseline of the real-questions set runs on.

### 1. The run

| Step | Result | Time |
| --- | --- | --- |
| Parse (`rag.webparse`, GPU) | 3038 of 3038 items, none failed | 16,998 s (4.7 h) |
| Chunk (`rag.chunk`, CPU) | 3038 of 3038 files, 83,454 chunks | 1447 s |
| Index (`rag.index`, GPU) | 3028 of 3038 files, 70,825 points | 6214 s (1.7 h) |
| Snapshot (`rag.snapshot`) | `20261216-153744` | 42 s |

Every step ran on targaryen, a Dream Machine of MICC with two RTX 2080 Ti of 11 GB (driver 550.163.01), the parse and the index on one card: 412 minutes from start to end. `slides` was restored with its 2669 points, none differing.

The PDFs took 16,573 of the parse's 16,998 seconds: 974 of them at 17.0 s each on average and at most 203 s, against 0.17 s for an HTML page. The first 664 PDFs took 22.9 s each and the last 310 took 4.5 s each. The index slowed down as it went: 1.54 s a file over its first 13 minutes, 2.14 s over the next 41 and 2.42 s over the next 30. The cause of neither was looked into.

### 2. What the first index lost, and the patch

Qdrant refused 10 of the 3038 files at the upsert; `rag.index` went on and reported them.

- **Seven files without a chunk**, refused as an *Empty update request*: four PDFs of the engineering site (a scholarship notice, the algorithm of a degree's final mark, a laboratory flyer and a news attachment) and three pages of `www.unifi.it`: `/it/studia-con-noi/accesso-e-iscrizioni/incentivi-e-borse/borse-e-agevolazioni`, its English copy `/en/node/6567`, and `/en/sitemap`. The three pages have an empty body and their only text is their menus, which the parse drops; the four PDFs are scanned images without a text layer, and the parse of the web's PDFs runs no OCR. The official FAQ page, whose answers sit in collapsible panels, keeps all 34 of them in its parsed text.
- **Three files over Qdrant's 32 MiB request limit**, sent as one request each of 41, 60 and 165 MB: the engineering school's joint-committee report for 2024 (`Relazione Annuale CPDS 2024.pdf`, 1968 chunks) and two images.

Four of the run's 2064 pages are images, two PNG and two JPEG under the engineering site's `/upload/`, linked from its pages: the crawl stored any type but `application/*`, and stored them as HTML. Parsed as HTML their bytes gave 437, 302, 2815 and 7815 chunks; the first two were indexed, 739 points, and the last two were refused for their size.

Two commits of the branch fix the causes: *fix(crawl): only a PDF or an HTML page is stored, by its declared type*, and *fix(index): a document is upserted in batches, and an empty one sends nothing*, 256 points to a request. A patch run on the second restored snapshot `20261216-153744`, deleted the images' 739 points, moved their parsed and chunk files out of the run's directories, indexed the eight files left out (the report's 1968 chunks, and seven files of none) and took a new snapshot, in 3 minutes.

### 3. The index

| Collection | Points | Bytes | sha256 |
| --- | --- | --- | --- |
| `slides` | 2669 | 773,996,032 | `d8bcd4dafb334713e0565b7077fe87af816f316283041110f2ec8fb52b9bec35` |
| `unifi_web` | 72,054 | 900,048,384 | `acba4340e9047e2c9310747aceb4f55845a4289193de4b807d206ea33bf8e58f` |

Snapshot `20261216-165050`, Qdrant 1.19.1, copied to the laptop and checked against its manifest. `unifi_web` holds 3024 (URL, source) pairs: the run's 3038 items less the four images, the seven files without a chunk, and three copies. The three files the entry of 2026-12-15 found stored twice, under two URLs each, are PDFs of international mobility (a list of ISCED codes, a traineeship agreement and a FAQ). A chunk's id follows the content, not the URL, so each copy's points took the ids of its twin's, 31 points in all, and carry the URL of the copy indexed last: the 72,085 chunks of the files indexed give 72,054 points.

### Reproducibility

```bash
uv run python -m rag.webparse data/webcorpus/crawl-20261215-221634 --registry data/webcorpus/registry.jsonl --out-dir data/webparsed/crawl-20261215-221634
uv run python -m rag.chunk data/webparsed/crawl-20261215-221634 --out-dir data/webchunks/crawl-20261215-221634
uv run python -m rag.snapshot --restore data/snapshots/20261119-133451 --collections slides
uv run python -m rag.index data/webchunks/crawl-20261215-221634 --collection unifi_web
uv run python -m rag.snapshot
```

On targaryen each run was one script started under `nohup`, which checked the crawl's manifest, checked out the commit, took a card no process was on, and started and stopped Qdrant on the machine's RAM disk; the two scripts were kept outside the repository, their logs and the steps' logs in `data/index-19/` on the laptop, outside git, and the snapshot in `data/snapshots/20261216-165050`. Code: `355dc01` for the run, the commit titled *fix(crawl): a scope row leaves out the paths where a crawl would never drain*, and `ffec6f7` for the patch, titled *fix(index): a document is upserted in batches, and an empty one sends nothing*, both commits of PR #269 that `git fetch origin pull/269/head` brings back; a rebase merge gives them other hashes on main, and the titles find them. The fix of the crawl changes what a crawl stores, not what a parse reads: parsing the laptop's copy of the run gives the four images' chunks again unless `c479d616b07477ff.html`, `8b3a4e0805d5b48a.html`, `d298fe668f6a3f9c.html` and `cbcd99aec669cab1.html` are left out. The per-type parse times and the index's speed by interval were read from the step logs by commands that were not kept; so were the checks of the seven files without a chunk and of the FAQ page's answers, the latter run on the laptop through `rag.webparse`'s own pruning and HTML converter. targaryen's clock ran about 28 minutes behind the laptop's.

## 2026-12-15 — The campus website crawled until its queue is empty: 3038 items in 34 minutes, where the two capped runs of August stored 998

`#19`. The crawl the real-questions set runs its baseline on ([gold/README.md](../gold/README.md), section "The real-questions set"): one run over the whole scope table of [unifi-web-source.md](unifi-web-source.md), which ends when no in-scope URL is left to fetch ([decisions.md](decisions.md), 2026-08-21, point 3), in place of the two runs of the entry of 2026-08-22, each stopped at the 500-item cap.

### 1. The run

| Item | Value |
| --- | --- |
| Run | `crawl-20261215-221634`, from 22:16:34 to 22:50:31 UTC: 34.0 minutes |
| Machine | the laptop; a crawl uses no GPU |
| Limits | on each host one request started per second and at most two in flight, the two hosts crawled in parallel; `--max-pages 10000` |
| Stored | 3038 items, 837,646,642 bytes (0.78 GiB) |
| `unvisited` | 0: the queue emptied below the cap |
| `failed` | 3 |

| Section | Pages | PDFs | Items |
| --- | --- | --- | --- |
| `ingegneria` | 608 | 974 | 1582 |
| `servizi` | 414 | 0 | 414 |
| `mobilita` | 31 | 0 | 31 |
| `international` | 1011 | 0 | 1011 |
| all four | 2064 | 974 | 3038 |

The three `failed` URLs are the engineering site's pages on internships: `vp-306-tirocinio-e-o-lavoro-di-tesi-da-e-verso-istituzioni-estere.html`, `vp-307-tirocinio-formativo-in-azienda.html` and `vp-339-riconoscimento-attivita-lavorativa-per-l-acquisizione-dei-crediti-di-tirocinio.html`. Each was fetched alone after the run with a 90-second timeout, and the server answered `504` after about 60 seconds. The corpus holds none of the three, so a question on an engineering internship may find no page that answers it.

What the run stored, read from its registry rows and its files:

- Every URL is `https://` with the host as its scope row writes it, none lies outside the table and none is stored twice. Three files are byte for byte the copy of another file of the run, stored under another URL.
- Four of the 608 `ingegneria` pages are images, two PNG and two JPEG under `/upload/`, which the crawl stored as HTML; the entry of 2026-12-16 takes them out of the index.
- The outlinks of the stored pages name 817 more in-scope addresses, office files aside, that are not among the stored URLs (`international` 333 · `ingegneria` 256 · `servizi` 185 · `mobilita` 43). Sixteen of them were fetched again one by one: 9 redirect outside the scope, 4 answer `401` and 3 answer `404`; none is a page the run left out.
- 232 of the 1011 `international` pages are `/en/node/N` addresses of pages the site has not translated: the text is Italian and the page's canonical link names an Italian address outside every row, under `/it/ricerca-e-innovazione` (86), `/it/ateneo` (82), `/it/ricerca-innovazione-e-societa` (27) and others (37), on research, governance and the university's spin-off companies. The row `www.unifi.it/en/*` takes them, and a page is stored under the URL its fetch landed on, whatever its canonical link says. 18 of the 2064 pages carry no canonical link.

### 2. Against the crawls of August

The 998 URLs of the entry of 2026-08-22, each folded to the spelling of the scope table first (`as_in_table()`), since August's rows of the engineering site carry the bare host:

| August's 998 URLs | Count |
| --- | --- |
| stored by this run with the same content hash | 123 |
| stored by this run with another content hash | 561 |
| not stored by this run | 314 |

The 314 are `servizi` 143 · `ingegneria` 105 · `mobilita` 44 · `international` 20, and 2 that no row of the table covers any more; 5 of them are PDFs. The crawl keeps no record of redirects, so how many of them are old addresses of pages stored under a new one was not counted. 2354 of the run's 3038 URLs are not among August's.

### 3. The three runs stopped before it

Three runs of the same day were stopped by hand, each on a defect that a commit of the branch then fixed. Their registry rows were removed and their files were not reused as a corpus.

| Run | Stopped after | What it showed | What changed |
| --- | --- | --- | --- |
| `crawl-20261215-145434` | 152 minutes, 4533 items | A page was stored under the URL requested and not the one its redirects landed on: 553 of the 3070 pages carried a canonical link on `cercachi.unifi.it`, the staff directory, outside the scope, each stored under a `www.unifi.it` address, and their relative links resolved to addresses that do not exist. The `http://` links of the engineering site had the crawl walk it a second time, 995 items. One queue with one request a second gave 0.22 items a second, a page of `www.unifi.it` taking 3.5 seconds | A fetch is judged by the URL its redirects land on, and an in-scope `http://` URL folds into `https://`; each host has its own queue, with at most two requests in flight |
| `crawl-20261215-205721` | 10 minutes, 388 items | The engineering site redirects `ingegneria.unifi.it` to `www.ingegneria.unifi.it`, so with a row naming the bare host each of its pages landed outside the scope: after 50 seconds, 40 pages of `servizi` and none of `ingegneria`. A smoke run of 42 requests lost 2, one to a passing fault and one to a `504` | A host and its `www.` twin are one site, spelled as the table spells it; a failed fetch is tried twice more, and the manifest lists the URLs given up on |
| `crawl-20261215-211435` | 48 minutes, 4017 items | A crawler trap on the engineering site: any address under `/index.php/` returns a copy of one of its pages, whose relative links lead one directory deeper, and `/stat/`, its access statistics, lists such addresses. The copies began after item 2660; 1001 were stored and more than 5600 addresses were queued | A scope row leaves path prefixes out: `/index.php/` and `/stat/` on the `ingegneria` row |

A smoke run of 40 pages does not reach a trap that begins after item 2660. Before the fourth run, the 4017 files of the third were replayed offline as the fetcher, with only the sitemaps read from the network: the queue emptied with 2907 items stored, none under the two prefixes, and 873 addresses the stored files could not answer. The estimate for the fourth run, 3800 to 4200 items, counted those 873 as pages; the run stored 3038, and the addresses the link graph names beyond them are the 817 of section 1.

### Reproducibility

```bash
uv run python -m rag.crawl --out data/webcorpus --max-pages 10000
```

The run's `manifest.json` records its scope rules and its cap; the site changes, so another run gives other counts. Code: `355dc01`, a commit of PR #269 that `git fetch origin pull/269/head` brings back, titled *fix(crawl): a scope row leaves out the paths where a crawl would never drain*; a rebase merge gives it another hash on main, and the title finds it. The counts of sections 1 and 2 are printed by `report.py`, `watch.py`, `dup.py` and `canon.py`, kept with their output in `data/crawl-19-checks/`, outside git; they read the run's manifest, its files and `data/webcorpus/registry.jsonl`. The breakdown of the 232 canonical links by path, the single fetches of the three `failed` URLs and of the sixteen addresses, the replay and the counts of the stopped runs were made by scripts and commands that were not kept; the stopped runs' durations are read from their files' modification times.

## 2026-12-03 — FISICA II measured on harlock: PPM's gates do not move, a held-out exercise finds its textbook page in the top 5 for 5 of 30 while exam sheets fill two thirds of the excerpts, and the 4B model gives no result for 21 of 30

`#47`. The before-and-after measurement of the entry of 2026-11-19, section 5, and the 30 exercises of FISICA II's 2026 exams (`gold/fisica2.jsonl`, held out of the index) answered by the system and frozen. Retrieval is `rag.gold` and `rag.eval generate`'s ranks; generation follows the protocol of the entry of 2026-11-02, without its judge step, which is `#19`'s.

### 1. The setup

| Item | Value |
| --- | --- |
| Machine | harlock, two RTX 2080 Ti of 11 GB, driver 565.57.01; each step took a card no process was on: retrieval one, generation two, the system's server on one and retrieval on the other |
| Code | before: `849f1be` on main, evaluation scope PPM alone (`B028451`, `2025-2026`); after: `57575e2`, a commit of PR #260 that `git fetch origin pull/260/head` brings back, PPM and FISICA II (`B024251`, `2025-2026`); the artefact records `57575e2`, clean |
| Index | the snapshot `data/snapshots/20261119-133451/` restored on harlock's Qdrant server: `slides` 2669 points, `unifi_web` 29114 |
| Retrieval | `Qwen/Qwen3-Embedding-0.6B` and `Qwen/Qwen3-Reranker-0.6B`; each question searched in its gold target collection; the top 10 for the retrieval metrics, the product's top 5 and cut-off 0.5 for the answer |
| System | `Qwen/Qwen3-4B-Instruct-2507` at `cdbee75f17c01a7cc42f958dc650907174af0554`, fp16, vLLM 0.32.0 with `--max-model-len 16384 --gpu-memory-utilization 0.96 --enforce-eager --seed 0 --generation-config vllm --max-num-seqs 1 --no-enable-prefix-caching`; temperature 0, seed 0 |
| Run | `m3-fisica2-run1` |

### 2. The control group and the smoke gate, before and after

| Set | Arm | hit@5 before (PPM) | hit@5 after (PPM and FISICA II) |
| --- | --- | --- | --- |
| control | rerank | 5/5 | 5/5 |
| control | no rerank | 5/5 | 5/5 |
| smoke | rerank | 38/40 | 38/40 |
| smoke | no rerank | 37/40 | 37/40 |

The misses are the same questions on both sides: `q018` and `q028` with the reranker, `q015`, `q035` and `q036` without, the misses of the entry of 2026-11-02, section 3, on that entry's snapshot. Widening the scope to FISICA II's 1180 passages changes no PPM question's outcome.

### 3. The held-out exercises: retrieval

| Arm | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
| --- | --- | --- | --- | --- | --- |
| rerank | 4 | 5 | **5** | 9 | 0.161 |
| no rerank | 0 | 4 | 4 | 10 | 0.085 |

Out of 30, all Italian. A hit is a passage of the gold's textbook file whose pages hold the gold's page, the page that teaches the theory of the exercise's first part ([gold/README.md](../gold/README.md), section "Writing rules", rule 6). `rag.gold gold/fisica2.jsonl` gives the same hit@5: `f013`, `f015`, `f023`, `f028` and `f030` with the reranker, the same but `f013` without it.

The answers' 148 excerpts (the top 5 above the cut-off; `f018` kept 3), traced to their passages in the index:

| Source | Excerpts |
| --- | --- |
| Exam question sheets, 2022 to 2025 | 96 |
| The textbook chapter of the gold's page | 40 |
| Another textbook chapter | 12 |
| PPM | 0 |

With the reranker the first passage is an exam sheet for 22 of the 30 questions. 23 questions have at least one passage of the gold's chapter in their top 5; `f002`, `f014` and `f024` have exam sheets alone. A question is an exam exercise, and the passages most like it are other exercises, some of them the same exercise with other numbers in an earlier year, which the answers to `f001`, `f007` and `f009` name. The sheets hold exercises without solutions, which stay out of the index ([decisions.md](decisions.md), 2026-11-19). hit@5 therefore says whether the theory's page reaches the top 5 beside the sheets, not whether retrieval found related material.

### 4. The held-out exercises: answers

Each answer was labelled against its exercise's final values (`## Valori finali` in `data/gold/answers/`): right when every part's final value is right within a relative tolerance of 5%, the tolerance SciBench allows (Wang et al., arXiv 2307.10635, section 4.1); partly right when at least one part's is; wrong otherwise, a refusal included. Labelled by Claude, confirmed by the author.

| Label | Answers | Questions |
| --- | --- | --- |
| Right | 2 | `f004`, `f030` |
| Partly right | 3 | `f007`, `f021`, `f023` |
| Wrong, a result given | 4 | `f006`, `f015`, `f026`, `f028` |
| Wrong, no result | 21 | `f001`, `f002`, `f003`, `f005`, `f008`, `f009`, `f010`, `f011`, `f012`, `f013`, `f014`, `f016`, `f017`, `f018`, `f019`, `f020`, `f022`, `f024`, `f025`, `f027`, `f029` |

`f004`'s second part reads 0.2048 J against 0.201 J (+1.9%), the oscillating term of the integral taken as zero.

The 21 without a result say that the question's data are not in the excerpts and stop. The system prompt asks for an answer from the excerpts only and a plain statement when they do not hold it (`rag/answer.py`), and an exercise whose numbers differ from every sheet's reads to the model as not held. Four more, `f007`, `f015`, `f023` and `f028`, work part of the exercise and end on the same statement. No question reached the refusal path: each had passages above the cut-off. Of the five questions whose gold page is in the top 5, `f030` is right, `f023` partly right, `f015` and `f028` wrong, and `f013` has no result; the three whose top 5 holds exam sheets alone have none. On the site on 2026-11-19 (that entry, section 4) `f013`'s exercise got an answer, from the local Ollama's quantised model through the router.

The share of answerable questions wrongly refused is one of `#253`'s measures of its abstention switch; on these exercises, with every switch off, it is 21 of 30 with no result.

### 5. The server

- **The KV cache on an 11 GB card**: at `--gpu-memory-utilization` 0.92 the server left 1.29 GiB for it, and at 0.95 with `--enforce-eager` 2.24 GiB, under the 2.25 GiB that 16384 tokens need; at 0.96 with `--enforce-eager` it had 2.34 GiB, 17,056 tokens. That server was ready in 71 s, holding 10396 MiB of the card.
- **Time**: a `rag.gold` run took 23 to 54 s, and the first, the first to load the models, 82 s; generation 751 s for the 30 questions.
- **A shared machine**: the first launch stopped while loading its first model, when another user's process had taken 9.62 GiB of a card that was empty a minute and a half earlier. From the second launch the script takes a card only when no process is on it, and stops otherwise.

### Reproducibility

```bash
uv run python -m rag.gold gold/control.jsonl                 # at 849f1be (before) and at PR #260's 57575e2 (after)
uv run python -m rag.gold gold/control.jsonl --no-rerank
uv run python -m rag.gold gold/fisica2.jsonl                 # after only
uv run python -m rag.eval generate gold/fisica2.jsonl --run-id m3-fisica2-run1 --index-snapshot data/snapshots/20261119-133451 --revision cdbee75f17c01a7cc42f958dc650907174af0554 --quantisation fp16
```

and the same for `gold/smoke.jsonl` and `gold/fisica2.jsonl --no-rerank`, with `.env` pointing `LLM_*` at the 4B server ([development.md](development.md), section "Working on the MICC servers"). On harlock every step ran from one script started under `nohup`, which restored the snapshot, checked out each commit, chose the cards and started and stopped the server and Qdrant; the script, its log and each `rag.gold` report were kept outside the repository. harlock's clock ran about 24 minutes behind, and the artefact's `generated_at` carries it. The artefact is `eval/m3-fisica2-run1.json`; the frozen answers are `data/eval/m3-fisica2-run1/answers.jsonl`, and the labels with a line of reason each `data/eval/m3-fisica2-run1/labels.txt`, outside git, on the laptop. Section 3's sources come from matching each excerpt's text against a Qdrant scroll over `course` = `B024251` on the laptop's service, which holds the same 1180 passages; the script was not kept.

## 2026-11-19 — FISICA II enters through the upload chain: 352 pages in 66 minutes on the laptop, display formulas decoded, inline ones left as OCR noise

`#47`. The Elettromagnetismo part of FISICA II's textbook and the question sheets of its written exams from 2022 to 2025, added to (`B024251`, `2025-2026`) by `manage.py import_materials` and ingested by the laptop's worker as an upload is: Docling with formula decoding on every file, on the RTX 4070 Laptop GPU. What enters and why: [decisions.md](decisions.md), 2026-11-19, *A course without slides enters through the part of its textbook its exams cover, past exams are split by year, and the evaluation searches every course with material*.

### 1. What went in

| Material | Files | Pages | Chunks | Parse and index time |
| --- | --- | --- | --- | --- |
| Textbook, chapters 1 to 10 | 10 | 278 | 953 | 2521 s |
| Textbook, guide to the problems with numerical results | 1 | 34 | 135 | 1273 s |
| Exam question sheets, 2022 to 2025 | 27 | 40 | 92 | 165 s |

Every file reached `ready`. A chapter took from 94 s (chapter 3, 14 pages) to 401 s (chapter 4, 36 pages), 5 to 11 s a page; a question sheet took from 1 to 15 s, and the first one 36 s, which include loading the models.

### 2. What the parse kept

- **Exam sheets**: a clean text layer; the constants line decodes to LaTeX; exponents flatten (`10-7C`).
- **Display formulas of the textbook**: 1446, decoded to LaTeX. 18 keep only their equation number, such as `$$( 3 . 4 )$$`, all in chapters 1 to 6; in chapter 3 they are Gauss's law itself, equations 3.3 to 3.6, while its 63 other display formulas read as correct LaTeX on a check of every ninth.
- **Inline formulas** come from the scan's OCR text layer and read as noise: `4 n e 0 r` for 4πε₀r.
- **Soft hyphens**: 2751 of them, each followed by a space, split words at the scan's line ends (`attra­ verso`), in chapters 1 to 10; the guide has none.
- **Captions**: 14 of chapter 3's 48 chunks hold a figure caption alone.

These are the parsing comparison's to measure (`#29`); the chain is unchanged for this course.

### 3. The guide to the problems outlasts the task's soft limit

Its 34 pages hold 360 display formulas and took 1273 s, past the ingest task's 20-minute soft limit (`apps/materials/tasks.py`), which a Windows worker's solo pool does not enforce: a Linux worker would stop this file. Formula decoding runs outside the 300 s budget of the page conversion (`#237`).

### 4. Two answers on the site

The demo student (`B047`, year 2), default scope, generation from the local Ollama while MICC was unreachable ([decisions.md](decisions.md), 2026-11-18, point 1):

- *Come si usa la legge di Gauss per calcolare il campo elettrico dentro e fuori una sfera uniformemente carica?*: the field inside and outside is right, cited from `mazzoldi-03-legge-di-gauss-p056.pdf`, page 8, which is book page 63, section 3.3. The worker took 84 s.
- Exercise 1 of 2026-04-03, a held-out sheet, pasted whole: cited from the same page and from `Compito12012022.pdf`, page 1, the same template in 2022. The fields are right; the potential difference between the centre and the shell is wrong, since it drops the part inside the sphere. 91 s.

### 5. The index after the entry

The snapshot `data/snapshots/20261119-133451/` holds 2669 slides points: PPM 1253, FISICA II 1180, and 236 of `B003725` in 2026-2027, five papers uploaded through the site on 2026-11-02 to an edition whose teaching has not started, outside the evaluation scope. PPM's 1253 points against the 1248 of M3's snapshot `20261101-200800` are one more PDF uploaded through the site on 2026-11-02, five points, which is not in `data/corpus/PPM/`. No FISICA II source file is from 2026. The before-and-after measurement therefore runs on this one snapshot, PPM's scope against both courses', so that FISICA II's passages are the only difference.

### Reproducibility

- The split: book page p is PDF page p + 10, checked at every chapter's first and last page; the one-off `pypdfium2` script was not kept.
- `uv run python manage.py import_materials data/corpus/FISICA2 --course B024251 --academic-year 2025-2026`, with the worker as [development.md](development.md) runs it; a time is the material's `finished_at` minus its `started_at`.
- The counts come from a Qdrant scroll over `course` = `B024251`; the script was not kept.
- The PDFs stay in `data/`, outside git.

## 2026-11-02 — The first M3 run: two runs a server restart apart agree to the last digit, retrieval repeats the gates, and campus answers lose most on relevancy in Italian

`#20`. `rag.eval generate` and `rag.eval judge` on both gold sets, twice, on ultron, under the protocol of [decisions.md](decisions.md), 2026-11-01, *Retrieval and generation are measured apart and per language, and a larger Qwen3 judges answers frozen before it reads them*, and of [architecture.md](architecture.md), row "Evaluation" and section "Experiment reproducibility". Every number below is the artefact `eval/<run_id>.json` of its run; the two runs of a set are equal, so a value cites either.

### 1. The setup

| Item | Value |
| --- | --- |
| Machine | ultron, GPU 0, Titan RTX 24 GB; the other card busy with another user's job |
| Code | `b6c8699` on main; the artefacts record `eb0da48`, its commit before the rebase merge of PR #247, the same tree, clean in all four artefacts; they record the code `generate` ran on, and the `judge` step ran on the same checkout, which the script's log names at its start |
| Index | the snapshot `data/snapshots/20261101-200800/` restored on ultron's Qdrant server: `slides` 1248 points; `unifi_web` 29114, of which the two crawl runs `crawl-20260822-143647` (26047) and `crawl-20260822-164843` (3051) are read and `live-20261031-231043` (16) is not |
| Retrieval | `Qwen/Qwen3-Embedding-0.6B` and `Qwen/Qwen3-Reranker-0.6B` on GPU 0 beside the system's server; each question searched in its gold target collection, as the gates search it, so the router and its rewritten query are outside these numbers; the top 10 for the retrieval metrics, the product's top 5 and cut-off 0.5 for the answer |
| System | `Qwen/Qwen3-4B-Instruct-2507` at `cdbee75f17c01a7cc42f958dc650907174af0554`, fp16, vLLM 0.32.0 with `--max-model-len 16384 --gpu-memory-utilization 0.55 --seed 0 --generation-config vllm --max-num-seqs 1 --no-enable-prefix-caching`; temperature 0, seed 0 |
| Judge | `Qwen/Qwen3-32B-AWQ` at `0499c3ac83fdef8810b907a23894ba91e95eddd8`, AWQ, the same vLLM with `--max-model-len 8192 --gpu-memory-utilization 0.95 --enforce-eager --max-num-seqs 1 --no-enable-prefix-caching`; non-thinking, temperature 0, top-p 1, seed 0, `max_tokens` 2048; ragas 0.4.3, answer relevancy's encoder on the CPU |
| Runs | `m3-smoke-run1` and `m3-campus-run1`, then each server stopped and started again, then `m3-smoke-run2` and `m3-campus-run2` |

### 2. Two runs

The two artefacts of each set are equal once the run id, the times and the answers' path are left out: the answers' sha256 (smoke `1220e6f1…`, campus `b03674e3…`), the rank of every question on both arms, and all 288 judgements, 72 questions by four metrics. Between the runs the 4B server and the 32B server each restarted. `m3-campus-run2` was generated after an out-of-memory stop (section 6) with `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`, which changes how memory is allocated and not what is computed, and its answers are run 1's byte for byte. The protocol's third run, for two runs that differ, was not needed.

### 3. Retrieval

| Set | Arm | hit@1 | hit@3 | hit@5 | hit@10 | MRR@10 |
| --- | --- | --- | --- | --- | --- | --- |
| smoke (40, en) | rerank | 30 | 37 | **38** | 40 | 0.845 |
| smoke | no rerank | 29 | 34 | 37 | 39 | 0.808 |
| campus (32) | rerank | 19 | 27 | **28** | 29 | 0.715 |
| campus | no rerank | 10 | 22 | 23 | 25 | 0.496 |

| Campus | en (12) | it (13) | zh (7) |
| --- | --- | --- | --- |
| rerank, hit@5 · MRR@10 | 11 · 0.660 | 11 · 0.780 | 6 · 0.690 |
| no rerank, hit@5 · MRR@10 | 5 · 0.323 | 12 · 0.615 | 6 · 0.571 |

The reranked arm, the product's path, repeats the gates question by question: smoke 38/40 missing `q018` and `q028`, campus 28/32 missing `c003`, `c011`, `c012` and `c034`, en 11/12, it 11/13, zh 6/7 (entry of 2026-09-29, section 4). Smoke without the reranker repeats its 37/40 and its misses `q015`, `q035` and `q036`.

Campus without the reranker reads 23/32 on ultron against 21/32 on the laptop: `rag.gold gold/campus.jsonl --no-rerank`, run on the laptop's service holding the same snapshot with the same code, scores `c010` and `c034` a MISS (en 4/12), where ultron ranks them first and third. `c034` is the tie inside one branch of the entry of 2026-09-29, section 4. Which of the two machines' arithmetic or the restored index moves `c010` was not measured. The no-rerank arm therefore depends on the machine as well as on restarts, and `#25`'s arms are compared on one machine.

### 4. Generation

| Metric | smoke (40, en) | campus (32) | en (12) | it (13) | zh (7) |
| --- | --- | --- | --- | --- | --- |
| Faithfulness | 0.966, 1 failed | 0.922 | 1.000 | 0.858 | 0.905 |
| Answer relevancy | 0.848 | 0.755 | 0.882 | **0.631** | 0.770 |
| Context precision | 0.962 | 0.733 | 0.673 | 0.806 | 0.701 |
| Context recall | 0.980 | 0.671 | 0.636 | 0.718 | 0.643 |

No metric returned NaN, no question reached the refusal path, and every answer is in its question's language by `detect_locale` (40/40, 32/32). One judgement failed, on both runs: faithfulness on `q035`, whose answer of 1597 characters made the judge's list of statements outrun `max_tokens` 2048 (`IncompleteOutputException`); it is counted as failed and left out of the mean of 39.

The flag *faithful but irrelevant* holds `q028`, `q040`, `c004`, `c012` and `c029`. Four of them answer that the excerpts do not hold what was asked, which is faithful to the excerpts and which answer relevancy scores 0 as a noncommittal answer: `q028`, a retrieval miss of the gate, and `c004`, `c012` and `c029`. They had context, so by the protocol they are not refusals, and their 0 is in the means. `c012` cites `[None]`, a marker that names no excerpt. `q040` answers its question and scores 0.470.

The question of the entry of 2026-08-25, section 1, «学费什么时候交？», which degenerated into `[febbraio]`, is in no gold set, so this run says nothing about it; the seven Chinese campus questions were all answered in Chinese. It belongs to the gold set of `#19`.

### 5. Time

| Step | Run 1 | Run 2 |
| --- | --- | --- |
| 4B server ready | 2542 s, the first start reading the weights from `/oblivion` and compiling | 116 s |
| `generate` smoke | 959 s | 206 s |
| `generate` campus | 246 s | 216 s, on a third start of the server (137 s) |
| 32B server ready | 121 s with `--enforce-eager` at 0.95, after a start at 0.92 had stopped | 127 s, the same way |
| `judge` smoke | 6547 s, 2.7 min a question | 6752 s |
| `judge` campus | 6332 s, 3.3 min a question | 6599 s |

The 32B weights, 18 GB downloaded in 494 s, took 22787 MiB of GPU 0 with the server. At 0.92 the first start stopped: holding 8192 tokens needed 2.0 GiB of KV cache and 1.79 GiB was left, enough for 7312. With `--enforce-eager` at 0.95 the KV cache held 15,376 tokens, and the judge decoded about 9.4 tokens a second.

### 6. What the server needed

The first `m3-campus-run2` stopped with CUDA out of memory: the reranker asked 3.27 GiB at once beside the 4B server's 13.28 GiB, and 3.63 GiB its own process held were free only in pieces. It is the tensor of the entry of 2026-10-26, section 7. `expandable_segments` let the free blocks join, and the stopped run started again from where it stopped, its finished artefacts kept.

### Reproducibility

```bash
uv run python -m rag.eval generate gold/smoke.jsonl --run-id m3-smoke-run1 --index-snapshot data/snapshots/20261101-200800 --revision cdbee75f17c01a7cc42f958dc650907174af0554 --quantisation fp16
uv run python -m rag.eval judge --run-id m3-smoke-run1 --revision 0499c3ac83fdef8810b907a23894ba91e95eddd8 --quantisation awq
uv run python -m rag.gold gold/campus.jsonl --no-rerank    # the laptop's arm of section 3
```

and the same for `gold/campus.jsonl` and the `run2` ids, with `.env` pointing `LLM_*` at the 4B server and `JUDGE_*` at the 32B one ([development.md](development.md), section "Working on the MICC servers"). On ultron the four runs ran from one script started under `nohup`, which started and stopped both servers and Qdrant between the runs; the script and its log were kept outside the repository. The artefacts are `eval/m3-smoke-run1.json`, `eval/m3-smoke-run2.json`, `eval/m3-campus-run1.json` and `eval/m3-campus-run2.json`; the frozen answers, text included, are `data/eval/<run_id>/answers.jsonl`, outside git, on the laptop and on `/oblivion`. The equality of section 2 is a recursive comparison of each pair of artefacts that skips `run_id`, `generated_at`, `judged_at` and `path`; the script was not kept.

## 2026-11-01 — Tracing a routing run in Langfuse costs less than the run-to-run spread, and a deleted conversation leaves Langfuse in under two minutes

`#26`. The campus set's routing report run with tracing on and off, then the site's traces followed through a rating, its withdrawal and two deletions, one made while tracing was off. The laptop, RTX 4070 Laptop 8 GB, Ollama serving `qwen3:4b-instruct-2507-q4_K_M`; Langfuse v4.72.0 under the compose profile `tracing`, the SDK `langfuse` 5.1.0.

### 1. The routing run

`rag.gold gold/campus.jsonl --routing`, four pairs, the off arm first in pairs 1, 3 and 4:

| Pair | Tracing off | Tracing on |
| --- | --- | --- |
| 1 | 95.6 s | 63.6 s |
| 2 | 123.6 s, one call timed out at 30 s and was retried | 57.9 s |
| 3 | 50.0 s | 47.4 s |
| 4 | 46.6 s | 47.0 s |

Every run routed the 32 questions alike, exact hit 21/32. Each run with tracing on is exactly 32 `routing` traces under its run id, each holding one `RouteDecision` generation with its model and tokens, and each run with it off none. Pairs 3 and 4 differ by under 3 s, either way. The off arms of pairs 1 and 2 are slower by 32 s and 66 s, which tracing cannot explain: with it off the code does strictly less, so that is the endpoint's spread on the laptop.

### 2. The site and the agent

| Check | Measured |
| --- | --- |
| A signed-in student's answer | 15.35 s; one trace under the request's id, its session the conversation's id, no user; `RouteDecision` 4.55 s and 278 tokens, `gpu-wait` 0 ms, `retrieve` 5.10 s, `answer` 5.63 s and 1895 tokens; the trace's input and output the question and the answer |
| A visitor's answer | 23.6 s on the worker; no observation in Langfuse |
| Rated down, then up, then withdrawn | one score `user-feedback`, 0 then 1 under the same id and the answer's time, gone within 3 s of the withdrawal |
| A conversation deleted, tracing on | its trace and score gone from Langfuse 1 min 42 s after the deletion, read every 15 s |
| A conversation deleted and an answer rated down with a comment, tracing off | nothing queued; with tracing on again, the reconciliation took 0.3 s, the trace was gone at the first read, 12 s later, and the score, its comment included, was there 16 s after it |
| `rag.agent`, a question the stored pages answer | 61 s; one `agent` trace of three calls: `RouteDecision`, `AnswerVerdict`, `answer` |
| `rag.agent`, a question that fetches live | 25 min 28 s; one trace of ten calls: `RouteDecision`, `AnswerVerdict` three times, `CandidateChoice` three times, `RelevanceVerdict` twice, `answer`. Most of the time went to the dense encoder, at 124 to 133 s a batch beside the model on the 8 GB card, which tracing does not touch |
| `npm run e2e:journeys` with tracing on in `.env` | 10 passed in 50 s, no observation in Langfuse |

### Reproducibility

The runs are the commands above and those of [development.md](development.md), section "Daily loop", the site asked in the browser as `demo-student` and as a visitor. The times are the shell's around each command, the worker's own for a task, and Langfuse's for a step; Langfuse was read through its public API (observations v2, scores v3) by a script that was not kept. The routing runs' traces stay in the local Langfuse under the run ids `cp2-on`, `cp2-on-timed`, `cp2-on-timed2`, `cp2-on-timed3` and `cp2-on-timed4` until its volumes are deleted; the site's were deleted with their conversations, which is what the run measured.

## 2026-10-30 — The 31 PPM decks, imported as uploads, are ingested by the laptop's worker in 5 min 29 s, all with formula decoding, and the smoke gate holds at 38/40

`#35`. The course's PDFs in `data/corpus/PPM` added to the edition B028451 2025-2026 by `import_materials`, ingested by the development worker in place of the points the CLI wrote, then the smoke gate on the result.

### 1. The ingest

| Item | Value |
| --- | --- |
| Machine | the laptop, RTX 4070 Laptop 8 GB, the worker on the `solo` pool consuming `default,qa,ingest` |
| Materials | 31 queued, 31 `ready`, 0 `failed` |
| Wall clock | 5 min 29 s, from the first row's creation to the last row's end |
| Per file | median 5.1 s; shortest 0.9 s (`elaborato-istruzioni.pdf`); longest 99.5 s (`3.5-HTML5-Part-2--CSS-Positioning-Classic-Part-1.pdf`, the one parsed with OCR), then 29.4 s and 24.5 s (`3.2b VIDEO H261-H262   2024.pdf`, `3.1b VIDEO GENERAL CONCEPTS 2024.pdf`) |
| Memory | at least 7820 of 8188 MiB at its peak; no allocation failed |

The per-file times add up to 327.8 s, about the wall clock: the worker took the files one after another without waiting. RapidOCR found only onnxruntime's CPU provider, so the OCR deck's pages were recognised on the processor, which is most of its 99.5 s.

### 2. The index

`slides` holds 1248 points, against the 1234 the CLI wrote (entry of 2026-10-26, section 5). Each of the 31 `source_file` values carries one digest and one parse variant, and no point the CLI wrote is left: a material's points replace those of its name in its edition. The worker decodes formulas in every file (`apps/materials/ingest.py`), where the CLI had chosen it for 4 files: the variants went from 26 `classic`, 4 `classic-formula` and 1 `classic-ocr` to 30 `classic-formula` and 1 `classic-ocr-formula`. 15 files' chunk counts changed, most of all the OCR deck's, from 34 to 52, and `3.2b VIDEO H261-H262   2024.pdf`'s, from 70 to 58.

### 3. The smoke gate

`rag.gold gold/smoke.jsonl`, run twice: hit@5 **38/40** both times, the misses `q018` and `q028` with the same pages on top as the laptop's baseline (entry of 2026-08-24, section 4). Memory peaked at 7885 of 8188 MiB, and no allocation failed.

### Reproducibility

The worker and the import are the commands of [development.md](development.md), section "Daily loop"; the gate is `uv run python -m rag.gold gold/smoke.jsonl`. The times are the rows' `created_at`, `started_at` and `finished_at`, kept in the local database until a material is replaced; the variants and counts were read from the `slides` collection's payloads, and the CLI's counts from its `data/chunks/*.jsonl`, which stay as they were. The memory peaks were sampled during the runs, and the samples were not kept.

## 2026-10-26 — vLLM serves Qwen3-4B in fp16 on ultron's Turing card, a restart costs about 80 s, switching the laptop to it changes only `.env`, and the index restored on ultron repeats the smoke gate's 38/40

`#18` on MICC. Sections 1–4: the generation endpoint for the M3 experiments, with retrieval on the laptop (its Qdrant service, embedding and reranker). Sections 5–7: the index restored on the server from the laptop's snapshots (`#122`), the project's environment with the CUDA build of torch, and the smoke gate run there.

### 1. The server

| Item | Value |
| --- | --- |
| Machine and card | ultron, GPU 0, Titan RTX 24 GB (compute capability 7.5); the other card busy with another user's job |
| Driver | 535.183.06 (CUDA 12.2) |
| vLLM | 0.32.0, the release page's `+cu129` wheel, in its own environment (Python 3.12.15 through uv 0.13.5) |
| torch | 2.13.0+cu129 |
| Model | `Qwen/Qwen3-4B-Instruct-2507`, revision `cdbee75f17c01a7cc42f958dc650907174af0554` for weights and tokenizer |
| Precision | fp16: the checkpoint is bf16, which Turing cards lack, and vLLM casts it on load; the weights take 7.64 GiB |
| Attention | `TRITON_ATTN`, chosen by vLLM between `TRITON_ATTN` and `FLEX_ATTENTION`; FlashAttention 2 needs compute capability 8.0, and FlashInfer's sampler falls back on 7.5 |
| Limits | `--max-model-len 16384`, `--gpu-memory-utilization 0.55` (13.5 GB of a shared card, 14.1 GB in use with the process) |
| Seed | `--seed 0` |

### 2. Start and restart

The first start compiled the model with torch.compile and Triton and was ready in 177 s; the compiled kernels are cached on `/oblivion`. Three restarts, each 15 s after stopping the server: 80 s, 78 s and 78 s to the first `200` on `/v1/models`. One configuration of the size grid of `#27` therefore costs about 80 s before its first question. The first request of a fresh server compiled one more Triton kernel (`kernel_unified_attention`) during inference, so a timed run starts after one warm-up request.

### 3. The switch

With a tunnel from the laptop's port 8100 to the server's 8417 and three lines in `.env` (`LLM_BASE_URL=http://localhost:8100/v1`, the server's key, `LLM_MODEL=Qwen/Qwen3-4B-Instruct-2507`), `rag.answer "What is an ORM?"` answered from the course slides and cited `2-orm_django_2025.pdf` pages 11, 26 and 12. `git status --short` was empty: no line of code changed. The server's log holds the inference at the minute of the question.

Sampling: `rag/answer.py` asks for `temperature=0.0`, which decodes greedily; the model's `generation_config.json` gives vLLM its defaults for what a request leaves out (`temperature` 0.7, `top_k` 20, `top_p` 0.8), which greedy decoding does not use. `max_tokens` is not set, and no request carries a seed.

### 4. What the server needed

- PyPI's `vllm` 0.32.0 is built for CUDA 13 and failed at import (`libcudart.so.13` not found); CUDA 13 needs driver 580 or later, so the wheel is the `+cu129` build with `--torch-backend=cu129`.
- ultron's root filesystem was mounted read-only: `/tmp` refused `mktemp` and tmux. `TMPDIR` moved to `/oblivion`, the server ran under `nohup`, and vLLM's process sockets went to `/dev/shm` (`VLLM_RPC_BASE_PATH`) rather than NFS.
- ultron's `/usr/bin/gcc` (gcc-11) stopped with "internal compiler error: Illegal instruction" on an empty program, which ended the first start during compilation; gcc-12 and gcc-9 compile, and Triton uses the compiler `CC` names, so `CC=gcc-12`.
- ultron's `/home` had 12 GB free, so uv, its Python, the environment and every cache live under `/oblivion/users/jzheng`: 20 GB with the model.

### 5. The index on the server

| Item | Value |
| --- | --- |
| Qdrant | 1.19.1, the release page's musl build, checked against the page's SHA-256; the gnu build stopped at start, needing `GLIBC_2.38` where ultron has 2.35 |
| Storage | `/dev/shm`, 1.3 GB after the restore: `/oblivion` is NFS, on which Qdrant does not run (outside the repository: Qdrant documentation, "Installation"), and the server's only local disk is the full `/home`; a reboot empties it |
| Access | loopback, with an API key (`QDRANT_API_KEY`, `config/env.py`); a request without it got `401` |
| Snapshot | `data/snapshots/20261026-170015/`, taken on the laptop's service at 17:00 UTC: `slides` 14.5 MB, `unifi_web` 242 MB, copied to `/oblivion` with `tar` over SSH |

`rag.snapshot --restore` took 20 s from the command to its counts, against 7 s on the laptop:

| Collection | Points, source / restored | (`url`, `ingest_source`) pairs, source / restored | Differing |
| --- | --- | --- | --- |
| `slides` | 1234 / 1234 | 1 / 1 | 0 |
| `unifi_web` | 29098 / 29098 | 940 / 940 | 0 |

`open_client()` on the server then counted 1234 and 29098 points, the reference counts of the entries of 2026-08-21 and 2026-08-22, section 1 of each.

### 6. The project's environment

`uv sync --locked --no-dev` installed the lockfile, which gives Linux the CPU build of torch (`pyproject.toml`, `[tool.uv.sources]`). `uv pip install "torch==2.13.0+cu126" "torchvision==0.28.0+cu126" --torch-backend=cu126` replaced the pair with the CUDA 12.6 build of the same versions, the laptop's; driver 535 runs it through CUDA's minor-version compatibility, and `torch.cuda.is_available()` was true on the Titan RTX (7.5). `#18` proposed `--torch-backend=auto`, which picks the build from the driver's version; a named one is the same build whatever the driver. `UV_NO_SYNC=1` keeps `uv run` from syncing the CPU build back. The environment takes 6.8 GB on `/oblivion`; transformers 5.10.1, sentence-transformers 5.6.1, fastembed 0.9.1 and qdrant-client 1.19.1, as the lockfile pins.

### 7. The smoke gate on the server

`rag.gold gold/smoke.jsonl` on GPU 0, with vLLM stopped: hit@5 **38/40**, the misses `q018` (the wanted page 38 of `3.6-Resolutions-Static-vs-Liquid-Layouts-Media-Queries-Semantic-Web.pdf`, page 36 on top) and `q028` (the wanted page 11 of `4.2 Docker.pdf`, page 58 of `4.1 Docker.pdf` on top) — the laptop's result and misses (entry of 2026-08-24, section 4). The run took 185 s, downloading both 0.6B models. The course PDFs (`data/`) are not on the server: the gate reads the source file and page from the index, and only warned that the `answer_ref` files were missing.

At `q038` PyTorch logged a failed allocation on GPU 0 (3.68 GB asked, 2.32 GB of 25.4 GB free), released its cache, retried, and the question scored. What held the rest of the card was not recorded. The reranker's largest tensor is the logits of every padded position over the whole vocabulary, about 152,000 entries in fp16, of which `_QwenReranker.rerank` (`rag/search.py`) keeps the last position only: 3.68 GB is that tensor for about 12,000 positions.

### Reproducibility

The commands are in [development.md](development.md), section "Working on the MICC servers"; the question:

```bash
uv run python -m rag.answer "What is an ORM?"    # on the laptop, with the tunnel and the three .env lines
```

The start times are kept on the server in `/oblivion/users/jzheng/vllm-timings.txt`; the server's log is rewritten at every start, and was not kept. Sections 5–7 ran from two scripts sent over SSH, on the code of the pull request that adds this entry; their output was kept outside the repository. The snapshot directory stays on the laptop and on `/oblivion`.

## 2026-10-12 — Each passage once, sources by the reranker, citations by number: the gold sets hold, copies leave the top 5, no excerpt number in the prose

Retrieval and generation changed as [decisions.md](decisions.md), 2026-10-12, *A result list holds each passage once, as many as the reranker judges relevant, and an answer cites them by number*, records, one commit per step, for `#124` and `#187`. Everything ran on the local Qdrant service (`unifi_web` 29098 points, all crawled; `slides` 1234), whose index none of the steps changes; generation on Qwen3-4B q4 through the local Ollama, greedy.

### 1. The repeats in the index

The two counts of `#124` on `unifi_web`, taken again after the last step:

| Grouped by | Distinct | Under 2+ URLs | URLs involved | Points in those groups |
| --- | --- | --- | --- | --- |
| `text` (the sparse input) | 20753 | 3029 | 640 | 10196 (35%) |
| `embed_text` (the dense input) | 21406 | 3023 | 441 | 9502 (33%) |

Both rows are the counts `#124` reported before the change, to the point: the index is untouched, and the change acts on result lists.

### 2. The repeats in the result lists

Each gold question's top 5, retrieved as `rag.gold` retrieves it, with the retrieval of `550c1b4` and after the last step: the pairs of hits with equal text, and the pairs of web hits with unequal text that are near-duplicates by the rule of section 5.

| Set | Path | Equal-text pairs, before | after | Near-duplicate pairs, before | after |
| --- | --- | --- | --- | --- | --- |
| campus | rerank | 22, on 12 questions | **0** | 11, on 8 questions | **0** |
| campus | no rerank | 18, on 12 questions | **0** | 5, on 5 questions | **0** |
| smoke | both | 0 | 0 | 0 | 0 |

Before, with the reranker, equal texts sat in the top 5 of `c002`, `c004`, `c006`, `c008`, `c009`, `c010`, `c015`, `c018`, `c024`, `c026`, `c031` and `c032`, six of them with two pairs or more, and near-duplicates in that of `c004`, `c011`, `c018`, `c019`, `c021`, `c022`, `c028` and `c029`. After the last step no campus question holds a repeated or a near-duplicate text in its top 5, on either path.

### 3. The gold sets, step by step

Each step is named by its commit's subject. The totals are the same at every step, and the last step gives the same HIT or MISS on every question as the first, but for `c034` without the reranker: the retrieval of `550c1b4` scored it a MISS when the step was measured and a HIT after the restarts of section 4, the tie of `#124` at a branch's cut, which every step after it scores a MISS on every run.

| Step | smoke, rerank | smoke, no rerank | campus, rerank | campus, no rerank |
| --- | --- | --- | --- | --- |
| before: *test(gold): list the verified aliases of twelve campus answer pages*, the retrieval of `550c1b4` | 38/40 | 37/40 | 28/32 | 21/32 or 22/32 |
| *fix(search): equal scores rank by point id inside each branch, not by the server* | 38/40 | 37/40 | 28/32 | 21/32 |
| *feat(search): a result list holds each passage once* | 38/40 | 37/40 | 28/32 | 21/32 |
| *feat(search): the number of sources follows the reranker's judgement* | 38/40 | 37/40 | 28/32 | 21/32 |
| the branch review's three fixes of `collapse`, the last *fix(search): copies join the most alike first, so a reflowed copy never bridges two paragraphs* | 38/40 | 37/40 | 28/32 | 21/32 |

The aliases come first so that the rows after them score a question on its page, whichever address survives: without them, collapsing equal texts alone turns `c006`, `c008`, `c024` and `c026` from HIT to MISS. The `top:` column moved where top hits tie: with the point-id order on `c002`, `c006`, `c024` and `c032` with the reranker and on `c010` and `c032` without it, and with the collapse on `c004` without the reranker, whose top hit became its newest student guide.

With the product's cut-off, `rag.gold --min-score 0.5` after the last step: smoke 38/40, campus 28/32, the totals of the table. Questions by number of sources kept:

| Set | 1 | 2 | 3 | 4 | 5 |
| --- | --- | --- | --- | --- | --- |
| smoke | 5 | 9 | 3 | 5 | 18 |
| campus | 0 | 0 | 1 | 0 | 31 |

The reranker judges nearly every campus top 5 relevant, so the cut-off reaches the course questions far more often than the campus ones.

### 4. Three restarts

Three runs at the step before the last, each after `docker compose restart qdrant` and the service's health check: both gold sets with and without the reranker, and each branch's top 20 for every gold question, the input of `#25`'s dense-only and sparse-only arms. The three runs agree pairwise on every line: the HIT or MISS and the `top:` column of every question on the four arms, and every branch's points, order and scores. Before the change, the same restart moved `c034` from MISS to HIT without the reranker and changed the `top:` column of six reranked campus questions (entry of 2026-09-29, section 4). The last step leaves the branches as they are, and its four gold runs gave the lines of these three.

### 5. The near-duplicate rule on its labelled set

On `gold/near-duplicates.jsonl`, the rule joins 169 of the 211 pairs labelled the same passage and 1 of the 65 labelled different: the same procedure article in the Erasmus call and in the call for students from outside the EU. The copies of `#187`'s passage are two pairs of equal texts that share 25 of 50 shingles across the pairs, every number of the shorter text in the longer, which is why the threshold is 0.5.

### 6. Citations and the answer's language

The first ten questions of `gold/smoke.jsonl`, each retrieved once (reranker, cut-off 0.5, at most five, `slides`) and answered in `it`, `en` and `zh`: thirty answers under the prompt of `550c1b4` and thirty under the numbered one.

| Prompt | A valid `[n]` | An excerpt named by number in the prose | A marker copied | A number glued to a word, a list in one bracket | In the language asked, it · en · zh |
| --- | --- | --- | --- | --- | --- |
| before | 3/30 | 16/30 | 10/30 | 0/30 | 6/10 · 10/10 · 2/10 |
| numbered | **30/30** | **0/30** | 0/30 | 0/30 | 4/10 · 10/10 · 1/10 |

An excerpt is named by number when a word for excerpt or source (`excerpt`, `estratto`, `fonte`, `source`, `摘录`, `片段`, `来源`, `资料`, and their plurals) stands beside a number, in either order, brackets allowed; every `[Excerpt N]` of the prompt before counts here. A `[n]` is valid when n names one of the retrieved excerpts. Under the numbered prompt every answer cites, and no answer names an excerpt any other way.

The questions are English, and asked for Italian or Chinese the model answered in English 15 times in 20, 12 under the prompt before. The language is not what this change targets, and thirty answers cannot tell 5 in 20 from 8; the full smoke set in three languages, 120 answers, runs with `#27`.

In the browser, `#187`'s question ("dove si trova il dipartimento di studio di morgani") was answered with pills and no excerpt number; the passage on the Centro Didattico Morgagni appeared once, from the 2026-27 student guide, and two reports of the CPDS whose excerpts carry one heading read apart by their file names.

### Reproducibility

```bash
uv run python -m rag.gold gold/smoke.jsonl                       # and gold/campus.jsonl; --no-rerank for the other arm
uv run python -m rag.gold gold/campus.jsonl --min-score 0.5      # the cut-off and the sources per question
uv run python -m rag.passages --measure gold/near-duplicates.jsonl
bash data/passages-124-187/determinism.sh OUT                    # section 4
PYTHONPATH=. uv run python data/passages-124-187/dupcount.py index          # section 1
PYTHONPATH=. uv run python data/passages-124-187/dupcount.py lists rerank   # section 2; norerank for the other arm
PYTHONPATH=. uv run python data/passages-124-187/gencheck.py OUT.jsonl      # section 6; needs Ollama
uv run python data/passages-124-187/genscan.py OUT.jsonl                    # the citation patterns
uv run python data/passages-124-187/genlang.py OUT.jsonl                    # the answer's language
```

The index count scrolls every `unifi_web` point and groups by the field; a group is under 2+ URLs when its points carry two or more distinct `url`. The list count retrieves each gold question's top 5 as `rag.gold` does, in its target collection with the edition scope and the crawl only, without the cut-off, and counts the pairs of hits with equal text and the pairs of web hits with unequal text that are near-duplicates by the rule, which the script computes itself so that it also runs on the code before the change, with `BEFORE` naming a directory that holds `git archive 550c1b4 rag` unpacked (`counts.sh` runs both sides and the gold sets on the code before). The branch comparison calls `branch_search` for each gold question and branch with `limit` 20 and the filter `rag.gold` applies, and writes each point's id and score to six decimals. The generation check passes the `rag/answer.py` of `550c1b4` as a second argument for the prompt before; the answer's language is Chinese when a fifth of its characters are CJK, else Italian or English by the commoner of ten stopwords each. Scripts and answers are kept in `data/passages-124-187/`, outside git.

## 2026-10-08 — Quoting the text the project did not write: the gate holds, a tag written inline is copied

The prompts were changed to hold every excerpt, earlier turn, anchor and page sample between `<quoted>` tags, under a system prompt that says what the tags hold ([decisions.md](decisions.md), 2026-10-08, *Text the project did not write enters every prompt as quoted material*). Each prompt was measured before the change, at `7660c29`, and after it, on Qwen3-4B q4 through the local Ollama, greedy, the gate with `seed=0`.

### 1. The relevance gate

| Prompt | Agreement | Unparsable replies |
| --- | --- | --- |
| before the change | 18/20 | 0 |
| tags inline, `<quoted>text</quoted>` | 17/20 | 0 |
| each tag on a line of its own | **18/20**, every verdict as before | 0 |

The three runs took place within an hour, on the same day's pages; why runs on different days do not compare is `#83`. The one row that moved with the inline tags is a closed Google Form (`docs.google.com/forms/…/viewform`, labelled irrelevant), which became relevant. That page was then judged alone, twice in each of four prompts: the prompt before, the prompt after, the clause alone and the tags alone. Each pair agreed with itself, and the verdict flipped with the tags and not with the clause.

### 2. Generation

Eight questions, the first three of `gold/smoke.jsonl` and of `gold/campus.jsonl` plus *Quando scade la prima rata delle tasse universitarie?* and *如何申请DSU奖学金？*, each routed and answered from the top five reranked excerpts; one answer per question and prompt.

| Prompt | Answers copying a tag |
| --- | --- |
| before the change | 0/8 |
| tags inline | 1/8 |
| tags inline, plus a rule never to write them | 4/8 |
| each tag on a line of its own | 0/8 |
| Qwen-Agent's code fence instead of tags | 0/8 |

With the tags inline, the English slides answer interleaved its sentences with `<quoted>` blocks of its own, which `react-markdown` would show as text; naming the tags in a rule made it worse. On their own lines the tags are not copied.

### 3. The deepening decisions

On six campus questions, `assess_answerable` gave the same verdict before and after, and no reply failed to parse. `pick_candidate` parsed every reply too, but its choices moved: on the three shortlists the registry gave, the prompt before picked a candidate each time, and the final prompt declared two of them unsuitable. No labelled set says which candidate holds an answer, so the change is recorded, not judged.

### Reproducibility

```bash
git switch --detach 7660c29 && uv run python -m rag.live --measure-gate   # 18/20, the prompt before
git switch - && uv run python -m rag.live --measure-gate                  # 18/20, this entry's prompt; needs Ollama
```

The generation and deepening probes called `route`, `search` (top 5, reranker on), `build_messages`, `assess_answerable` and `pick_candidate` directly, from a script that was not kept; the other prompts were the final one with the tags or the clause edited out. Index unchanged: `slides` and `unifi_web` in the Qdrant service. Nothing was fetched or stored by the probes: candidates were the outlinks the registry held for the retrieved pages.

## 2026-09-29 — The index moves to the Qdrant service whole, and retrieval does not move

### 1. What moved

`rag/migrate.py` at `ec3cb1a` copied the embedded index at `data/qdrant/` to the Qdrant service of `docker-compose.yml` (server 1.19.1, client 1.19.0) with qdrant-client's `QdrantClient.migrate()`, then checked the copy; the decision and its gates are [decisions.md](decisions.md), 2026-08-24, *Qdrant runs as a service*. The source held 1234 `slides` points and 29098 `unifi_web` points, every one from the crawl snapshot and none fetched live. `migrate()` creates each collection with the configuration local mode reports, which holds placeholders: its `indexing_threshold` of 20000 KB, against the server's 10000, would have kept `unifi_web`, 8 segments of about 14.2 MiB, from ever getting an HNSW index. The optimizer settings were set to those of a collection the server creates through `ensure_collection`, and the seven keyword payload indexes, which local mode does not keep, were created.

Once the optimizer had finished, the server's telemetry (`GET /telemetry?details_level=4`, read per segment) showed:

| Collection | Points | Segments | Dense index |
| --- | --- | --- | --- |
| `slides` | 1234 | 8 | plain in all 8: exact by construction |
| `unifi_web` | 29098 | 8 | HNSW in 7, 29098 vectors indexed; the eighth segment is empty |

These two columns are the reference for the M3 gold runs: automatic growth adds points to `unifi_web`, and a change in the segment count or the dense index type is the signal to measure recall again with the method of section 3.

### 2. Every point, compared

Every source point was read back from the server by id: the counts and the 941 (`url`, `ingest_source`) pairs are equal, and 1234/1234 and 29098/29098 points are identical — the payload equal, the dense vector equal in direction within 1e-5 per component (the server stores a Cosine vector normalised, local mode keeps it raw; the largest difference 1.42e-08, where two distinct embeddings differ by about 1e-3 in some component), the sparse vector equal index for index and within a relative 1e-6 in value.

### 3. Approximate search against exact search

For each question of `gold/smoke.jsonl` and `gold/campus.jsonl`, the dense branch's top 20 (`PREFETCH_LIMIT`) with the product's search parameters was compared with an exact search (`exact=True`) under the filter `rag.gold` applies (the evaluation scope on `slides`, the crawl snapshot on `unifi_web`), the method of Qdrant's *Measuring ANN Recall* (outside the repository).

| Collection | Dense index | Questions | Mean recall@20 | Min | Below 1.00 | Gate |
| --- | --- | --- | --- | --- | --- | --- |
| `slides` | plain | 40 | 1.000 | 1.000 | none | exact by construction |
| `unifi_web` | HNSW | 32 | 1.000 | 1.000 | none | pass (target 0.99) |

The default `hnsw_ef` reaches the target, so the product's search parameters are unchanged.

### 4. The gold sets before and after

Both gold sets ran on the embedded index, the source the move reads without changing it, and on the server, with the reranker (the product path, the gate) and without it (the M3 no-rerank arm), with the code of `f274169`:

| Set | Path | Embedded | Server | Per question |
| --- | --- | --- | --- | --- |
| smoke | rerank | 38/40, MISS `q018` `q028` | 38/40 | identical; `top:` column identical |
| campus | rerank | 28/32, MISS `c003` `c011` `c012` `c034` | 28/32 | identical, en 11/12, it 11/13, zh 6/7 on both; `top:` differs on 6 questions |
| smoke | no rerank | 37/40, MISS `q015` `q035` `q036` | 37/40 | identical; `top:` column identical |
| campus | no rerank | 22/32 | 21/32 | `c034` HIT on the embedded index, MISS on the server |

The rerank rows repeat the first comparison, run at `ec3cb1a` before the change below: the same HIT or MISS on every question, and the same totals as the baselines of the entry of 2026-08-24.

**The six `top:` differences of the rerank path are one page under two addresses.** In each (`c006`, `c008`, `c024`, `c026`, `c031`, `c032`) the two top URLs hold identical chunk text: the crawl stored the same page twice, such as `ingegneria.unifi.it/p365.html` and `vp-365-organi.html`, or an `unifi.it/en/node/…` path and its Italian alias. The reranker scores the two copies equally, and which leads depends on the fusion order.

**Equal fused scores had no fixed order on the server.** The first no-rerank comparison, at `ec3cb1a`, gave campus 23/32 on the embedded index and 22/32 on the server, the difference on `c035`. Repeated 30 times on the server, the same `c035` search kept its wanted page at the fifth place 19 times and lost it 11 times: RRF gives equal scores to points at equal ranks (0.25 and 0.25 at the cut), and a server searching its 8 segments in parallel returns equal scores in no fixed order, where the single-threaded local mode returned them in one order every time. `f274169` fetches the whole fused pool and ranks equal fused scores by point id before cutting it (`rag/search.py`); afterwards the fused top 5 and top 20 of all 72 gold questions were identical over 10 runs each on the server. The tie-break itself turns `c035` into a MISS on both backends, which is why the embedded no-rerank baseline reads 22/32 in the table.

**The no-rerank difference comes from equal and shifted scores, not from lost points.** Queried branch by branch after the service had been restarted, the dense top 20 is the same set on both backends for 70 of the 72 questions, scores within 2e-7; on `c008` and `c024` the two sets differ only among points with equal scores at the cut. The sparse top 20 is the same set for 65 of 72, and the other seven differ only at the cut: the server computes the BM25 IDF of `Modifier.IDF` itself, where the embedded index used the client's local mode, and scores the same points 0.9842 to 0.9992 times the embedded score. On `c034`, `unifi.it/en/node/12045` and `…/tasse-isee-e-agevolazioni/prestiti-donore` are one page under two addresses, with equal dense scores at ranks 19 and 20, and the server keeps no fixed order for equal scores inside a branch. In the comparison of the table it put the English copy at rank 19, where its fused score reaches 0.25, the score of the wanted page, and the point id put it fifth; after the restart it ranked the two as the embedded index does, and campus without the reranker read 22/32 on the server too, `c034` a HIT. `f274169` orders equal fused scores; equal scores inside one branch keep the server's order. The rerank path, which the gate reads, gave the same HIT or MISS on every question in both comparisons and again after the restart (38/40, 28/32). The M3 no-rerank arm is measured on the server, the one backend every M3 baseline uses ([decisions.md](decisions.md), 2026-08-24, *Qdrant runs as a service*), where a question decided by such a tie can change between two runs with a restart between them.

### Reproducibility

```bash
# at ec3cb1a: dry run, then the move and gates 1 and 2 (server empty before it)
.venv/Scripts/python.exe -m rag.migrate --from data/qdrant --dry-run
.venv/Scripts/python.exe -m rag.migrate --from data/qdrant

# at f274169: gate 3 and the no-rerank arm, embedded then server
for set in smoke campus; do
  .venv/Scripts/python.exe -m rag.gold gold/$set.jsonl --qdrant data/qdrant > $set-embedded.txt
  .venv/Scripts/python.exe -m rag.gold gold/$set.jsonl > $set-server.txt
  .venv/Scripts/python.exe -m rag.gold gold/$set.jsonl --no-rerank --qdrant data/qdrant > $set-embedded-norerank.txt
  .venv/Scripts/python.exe -m rag.gold gold/$set.jsonl --no-rerank > $set-server-norerank.txt
done
col() { grep -E '^[qc][0-9]{3} (HIT |MISS)' "$1" | cut -c1-9; }
diff <(col smoke-embedded.txt) <(col smoke-server.txt)
```

`data/qdrant` was deleted with `#33`; `data/backup/33/qdrant` is the embedded index as it was at the move, and rerunning the embedded side means copying it back to `data/qdrant`. The branch comparison of section 4 queries each branch alone on both backends: `query_points` with the question's dense or sparse vector, `using` that branch, `limit` 20 and the filter `rag.gold` applies. The repeat checks call `hybrid_search` on the server for every gold question, ten times each at `f274169`, and thirty times for `c035` at `ec3cb1a`.

Run outputs: `data/migrate-33/` (`run.log` of the move, the gold outputs of both comparisons; `v3/` the branch comparison, the repeat check and the gold runs after the restart, with their scripts). `rag/migrate.py` exists only at `ec3cb1a`.

## 2026-09-14 — A pypdf upgrade changes the extracted text, and the relevance gate's number is not comparable

### 1. The extracted text, the routing and retrieval

Upgrading `pypdf` from 6.16.1 to 6.18.1 left the page and image counts of all 31 documents unchanged and raised the characters per page of 12 of them, by 1.1% to 9.7%, lowering none. The adaptive routing of all 31 did not change, and neither did `gold/smoke.jsonl`: 38/40 before and after, missing `q018` and `q028`. The corpus figures of the entries of 2026-07-31 and 2026-08-02 were taken before `pypdf` was a locked dependency, its version unrecorded, and depend on it as generation results depend on the model revision; the parsing stack's version is on the reproducibility list of [architecture.md](architecture.md) for this reason.

### 2. The relevance gate: 17/20 — and the finding that the number is not comparable

`rag/live.py` uses `pypdf` for a second purpose: reading a sample of the text layer of a PDF fetched from the web, to hand to the relevance gate. Since extraction returns more text, the sample changes, and the verdict could change with it. The measurement was therefore repeated: `uv run python -m rag.live --measure-gate` returns **17/20**, against the **18/20** recorded on 2026-08-24.

**That comparison is not valid, and the reason is more interesting than the number.** `run_gate_measurement()` receives a *fetcher*, and `gold/relevance-gate.jsonl` holds only `{url, label, note}`: no snapshot of the content, no hash. Every run **fetches the twenty pages live again** and judges what they say that day. The 18/20 judged the web of 24 August, the 17/20 that of 14 September. Between the two measurements the `pypdf` version changed, but so did the input — and without a fixed input there is no controlled experiment. The difference **cannot be attributed** to the upgrade.

The three disagreements make it concrete:

| URL | Label | Verdict | The model's reason |
| --- | --- | --- | --- |
| `testcisia.it/calendario.php?tolc=ingegneria` | relevant | irrelevant | `elenca date TOLC di atenei diversi da Firenze` (lists TOLC dates of universities other than Florence) |
| `cercachi.unifi.it/cercachi-per-13.html` | relevant | irrelevant | `rubrica telefonica del personale, non un servizio agli studenti` (a staff phone directory, not a student service) |
| `sol.unifi.it/tesionlinestudente/engine` | irrelevant | **relevant** | `servizio Tesi Online di ateneo, è un servizio allo studente` (the university's Tesi Online service, a student service) | <!-- spellchecker:disable-line -->

The first is a **calendar page**: its content changes by definition, and three weeks apart it lists different sessions. The other two are not model errors but **debatable labels**: a staff directory is a service of the university but not of the student, and submitting the thesis is certainly a student service — on the third case the model's reason holds better than the label.

A methodological conclusion follows that reaches beyond this session. On twenty items, at least two of them with a debatable label, the difference between 18/20 and 17/20 is **smaller than the uncertainty of the measurement**; and as long as the content is not frozen, this instrument cannot serve as a non-regression test, which is exactly the use it was being put to here. The campus corpus has this discipline — a frozen snapshot, `ingest_source="crawl"` kept apart from `"live"` — and the gate's labelled set does not. The gap is `#83`.

### Reproducibility

```bash
uv run python -m rag.probe data/corpus/PPM      # routing over all 31 documents
uv run python -m rag.gold gold/smoke.jsonl      # hit@5 on the smoke set
uv run python -m rag.live --measure-gate        # 17/20 in section 2; needs Ollama
```

Versions compared: `pypdf` 6.16.1 → 6.18.1; the smoke set gave the same 38/40 again after `qdrant-client` 1.18.0 → 1.19.0. Corpus unchanged in `data/corpus/PPM` (31 PDFs); index unchanged in `data/qdrant/` (collection `slides`; `unifi_web` at 29098 points). No reindexing was run: `rag.probe` writes nothing, and the comparison concerns extraction, not vectors.

## 2026-08-27 — Multi-turn anaphora resolution, and transcription instead of an answer

Both observations come from one conversation in the web interface.

### 1. Multi-turn anaphora resolution: a first, favourable observation

The follow-up turn was resolved correctly in a real case not designed as a test:

| Turn | Question | `RouteDecision.reason` |
| --- | --- | --- |
| 1 | `我九月就要毕业了，查看毕业时间` (I graduate in September; look up the graduation dates) | `毕业时间是官方公布的固定信息，属于 unifi_web 范畴…` (graduation dates are fixed official information, within the unifi_web scope…) |
| 2 | `我是 ingegneria informatica 的` (I am in computer engineering) | `学生是信息工程专业，需要查询该专业毕业时间，此信息属于大学官方行政信息…` (the student is in information engineering; **the graduation dates of that programme need looking up**; this is official university administrative information…) |

The second question contains no literal reference to the graduation date: it only says which degree programme the student belongs to. The antecedent was recovered from the previous question, which is exactly what injecting the history into the router has to produce.

Its evidential value is limited: **one case is not a measurement**. The reported routing accuracy (exact 22/32) is a single-turn figure, while the system demonstrated is multi-turn; `gold/campus.jsonl` holds no follow-up questions, and measuring multi-turn routing needs such a set first (`#22`).

The injection shape chosen at design time is confirmed: the router receives **only the student's questions**, never the answers. Two reasons, both visible in this session — a pronoun's antecedent is in the previous question, not in the answer; and answers are dense with web markers such as `[https://ingegneria.unifi.it/… · 2026-08-22]`, which after three turns would pull any new question, course questions included, towards `unifi_web`.

### 2. Transcription instead of an answer: a new bucket for the taxonomy

On the second turn the model wrote no answer: it **copied the retrieved excerpt**, opening its output with `[Excerpt 1] Ingegneria Informatica (INM 270/04) (INF PO INS 509/99) …` and continuing with the full transcription of the calendar row, administrative codes included. The content is correct and relevant; what is missing is the act of answering — no selection of the date that concerns the student, no sentence.

The defect is **distinct** from the one recorded on 2026-08-21 and 2026-08-25 under citation-marker conformance, although it shares the surface symptom `[Excerpt N]`. There the model wrote an answer and got the marker wrong; here it writes no answer at all. It is recorded as a bucket of its own in the error taxonomy (`#23`): **transcription instead of an answer**, with the hypothesis to verify that the trigger is a very short follow-up turn (a statement, not a question) combined with a densely structured tabular context.

The source cards were unaffected, since they are rendered from retrieval metadata, not from the model's text ([decisions.md](decisions.md), 2026-08-21, *The campus source and the agent*, point 5); the turn that does not answer stays visible to the student and belongs to generation.

### Reproducibility

Session run on `127.0.0.1:8000` with `DEBUG=True`; PostgreSQL 18 through `docker compose up -d` (no profile: stateful services only), Django and `rag/` on the host under `uv run` for GPU access. Collection `unifi_web` at 29098 points, `slides` at 1234. Models: Qwen3-Embedding-0.6B and the Qwen3 0.6B reranker on CUDA, LLM `qwen3:4b-instruct-2507-q4_K_M` through Ollama, `temperature=0.0` for routing and generation, `seed=0` for routing only (`apps/qa/engine.py`). The routing decisions quoted come from the console log of `uv run python manage.py runserver`.

## 2026-08-25 — Asking over HTTP, citation conformance, the limit of the local machine

### 1. The cross-language path holds end to end on the endpoint

With the endpoint `POST /api/ask` (not streaming at the time, `apps/qa/`) the chain routing → retrieval → generation was driven for the first time by a client outside the terminal. Three languages, campus corpus (Italian):

| Question | Detected `locale` | Routing | Outcome |
| --- | --- | --- | --- |
| `学费什么时候交？` (When are tuition fees due?) | `zh` | `unifi_web` | query rewritten in Chinese (`学费缴纳时间`, tuition payment dates), 5 excerpts retrieved |
| `Quando si pagano le tasse universitarie?` (When are university fees paid?) | `it` | `unifi_web` | complete and correct answer |
| c003 · c008 · c018 (Chinese, `gold/campus.jsonl`) | `zh` | `unifi_web` | fluent answers in Chinese |

**The thesis's central capability — a question in any language, an Italian corpus, an answer in the language of the question — is verified on Chinese as well**, not only on Italian as in the entry of 2026-08-21.

One question degenerates reproducibly: `学费什么时候交？` (When are tuition fees due?) produces the output `[febbraio]` (Italian for "February"; two identical runs) although it retrieved the same 5 excerpts that, asked in Italian, give a correct answer. The defect is in generation, not retrieval, and specific to the pair (short question, Chinese): the other three Chinese questions do not show it. It goes to the error taxonomy (`#23`); it is not an endpoint defect.

### 2. Citation-marker conformance is the systematic problem

The generation prompt of the time (`rag/answer.py`) spent three lines demanding a **character-for-character** copy of the bracketed marker. In none of the real runs of the day did the model follow it:

| Question language | Corpus | What the model wrote |
| --- | --- | --- |
| English | slides | `[Excerpt 1]` |
| Italian | campus | `[Excerpt 1][Excerpt 3][Excerpt 4][Excerpt 5]` |
| Chinese | campus | markdown links, e.g. `[毕业学期日历](p602.html)` (graduation-term calendar) |

A citation-fidelity metric for M3 follows from it (`#27`). Numbered citations replaced the markers, and under them every one of thirty answers cited a valid `[n]` (entry of 2026-10-12, section 6).

### 3. The local machine cannot host the automatic-growth remeasurement

An attempt to re-run the main arm of the automatic-growth acceptance run (protocol of the entry of 2026-08-24, `run_id` `live-retest-main`). Clean pre-test: **0/7**, collection at 29098 points. The run was stopped during the second question:

| Phase | Measurement |
| --- | --- |
| g001 | answers at step 0 without any fetch — behaviour **unchanged** after the two fixes, as expected (they fixed the forced choice and the blind graph, not the saturated sufficiency judgement); the answer is correct and cites form RIT_02, but URL scoring marks it MISS |
| g002 | dense encoding on CPU: one batch at **293.30 s/it** (19 min 33 s for 4 batches) and one at 55.93 s/it; more than 25 minutes spent without nearing the end of the seven questions |

With the 1470 s batch of 2026-08-24, these times are this machine's normal regime for CPU encoding, and the cost of an arm has no upper bound.

No write reached the knowledge base: `unifi_web` stayed at 29098 points and the points with `ingest_run_id='live-retest-main'` are **0** (g001 fetched nothing; of g002's two fetches, one was unchanged from the crawl and the other was rejected by the gate). No rollback was needed.

**Operational consequence**: measurements that involve the LLM move to the MICC server; the local machine is for development and functional checks. The split is possible because `rag/` does not import Django and runs outside the web. The decision in force is [decisions.md](decisions.md), 2026-11-18, *Where measurements run: every model run is on MICC, and the laptop keeps the code and the site*.

### Reproducibility

Endpoint: `uv run python manage.py runserver`, then `POST /api/ask` with a JSON body in UTF-8. Automatic-growth pre-test: `uv run python -m rag.gold gold/campus-autogrow.jsonl --live on`. Models as in the previous entry: Qwen3-Embedding-0.6B, the Qwen3 0.6B reranker, LLM `qwen3:4b-instruct-2507-q4_K_M` through Ollama, `temperature=0.0`.

## 2026-08-24 — Relevance gate, deepening loop, automatic-growth acceptance run

### 1. Relevance gate: 15/20 → 18/20 without touching the labels

The LLM gate (Qwen3-4B q4, binary JSON verdict, `temperature=0.0`, `seed=0`) was measured against a labelled set of 20 URLs **frozen in a commit of its own before any measurement** (`gold/relevance-gate.jsonl`, 10 relevant + 10 irrelevant, taken from the graph of links the crawl had not fetched): the discipline "freeze the ruler, then measure" rules out adjusting the labels afterwards by construction.

- **First measurement: 15/20.** The disagreements came from systematic false negatives (TOLC calendars rejected because they name other Tuscan universities), a systematic false positive (a commercial housing platform that calls itself an "official service"), a design case (a PDF that can be judged only by its file name) and debatable borderline cases.
- **Changes — to the gate only, never to the labels**: two rules added to the system prompt (student services at Tuscan regional scale — DSU, CISIA/TOLC — serve UniFi students too; the operator test: an institution publishing its own information versus a company selling something) and a text preview for PDFs (`pypdf`, first page, text layer only: a glance, not a parse — the classic pipeline's cost cannot be paid before the gate).
- **Second measurement: 18/20 ≥ 18 (the threshold).** One revision round. The two remaining disagreements are the known borderline cases: the internal phone directory (label relevant, gate irrelevant) and the Tesi Online login page (a hard negative; the gate lets the service name convince it).

With greedy decoding and a fixed seed, the repeated measurement gives identical verdicts (checked on the routing report too, run twice with the same outcome); the gate's agreement does not rest on sampling luck. Remeasured 2026-09-14: 17/20, not comparable (entry of 2026-09-14, section 2).

### 2. GPU memory and time budget (RTX 4070 Laptop, 8 GB)

- **Peak VRAM over the whole acceptance run: 7923 MiB < 8188**, **+162 MiB** over the 7761 baseline of 2026-08-21 (< 200 allowed). Sampling with `nvidia-smi -l 1`: a 1 Hz resolution can in principle miss sub-second peaks, and the remaining margin (265 MiB) covers that uncertainty.
- **PDF parsing on CPU**: the corpus's largest PDF (18.4 MB, capped at 40 pages, classic pipeline) takes **68.8 s / 65.9 s** over two runs. The parsing budget was therefore separated from the step clock (60 s) and set to **120 s** (`PDF_PARSE_TIMEOUT_SECONDS`): parsing held within 60 s would make exactly the long documents (decrees) the live layer exists for impossible to store. In the acceptance run real parsing peaked at 46.6 s.
- **Dense encoding on CPU, outside the step clock**: 13 chunks ≈ 77 s, 18 chunks ≈ 117 s; one batch of **1470 s** (24.5 min; this machine's normal regime, entry of 2026-08-25, section 3) produced no false timeout — empirical confirmation of not counting parsing and encoding in the step budget (counting them would have marked every successful write as lost).
- **Step clock (60 s)**: covers the four network/LLM waits (the "enough to answer?" judgement, the candidate choice, the fetch, the gate); reloading the model after unloading it (`ollama stop`, `maybe_unload_llm()` in `rag/live.py`) falls by construction on the first LLM call of the next step and is therefore **inside** the budget. Per-request LLM ceiling: 30 s (the SDK default of 10 minutes would make any budget fictitious).

### 3. Automatic-growth acceptance run: 0/7 on both arms (target ≥ 5/7 not reached)

Protocol (knowledge base restored to the snapshot state before each arm; one `run_id` per arm, rollback in one command):

1. pre-test `--live on`: **0/7** (clean baseline: none of the 11 answer pages is in the snapshot);
2. seven questions end to end (`rag.agent`, `--question-id` for attribution, `--run-id live-stage9-autogrow`);
3. post-test `--live on`: **0/7**; rollback (33 points removed → 29098);
4. degraded arm `--no-deepen` (`live-stage9-nodeepen`): post-test **0/7**; rollback (31 points → 29098).

| Question | Main arm | `--no-deepen` arm | Attribution |
| --- | --- | --- | --- |
| g001 | answers at step 0, no fetch | identical | **saturated judgement**: the index page `moduli-e-certificati` (forms and certificates) is enough for the 4B model; the answer is correct and cites form RIT_02, but the target PDF is never fetched — URL scoring and answer quality diverge |
| g002 | 3 steps, 2 correct gate rejections, 1 irrelevant page | empty candidate pool | lost context ("Annex 1" without the call it belongs to); the top hits are PDFs, which carry no outlinks |
| g004 | 3 fee/ISEE pages stored (21 chunks), not the target ones | 3 irrelevant PDFs | **forced choice**: the model states that no candidate is relevant but, having to pick one, picks — the choice prompt offers no "none" option |
| g005 | 2 neighbouring pages + 1 correct rejection (commercial platform) | empty pool | pages semantically close to the gold one but different |
| g006 | the gate rejects the governance page → ephemeral → **correct and complete answer** | 3 off-topic PDFs | the gate's "student services" criterion does not cover governance questions; the ephemeral branch keeps its promise (a gate error costs the knowledge base, not the answer) |
| g007 | empty pool | identical | the top hits are PDF guides: no outlinks in the registry → blind graph |
| g008 | routed to `slides` | identical | routing error (a campus question classified as course material) |

**The equality of the two arms is itself the result**: the failure does not depend on following links (the one variable designed to differ between the arms, noting that the arms also differ in top-5 truncation) but on four bottlenecks upstream — the saturated sufficiency judgement, a forced choice with no option to refuse, wrong routing, and a gate criterion misaligned on governance questions. These four, plus the blind graph of PDFs, form the skeleton of the error taxonomy (`#23`).

The infrastructure, on the other hand, was entirely validated in the field: the gate correctly rejected 4 unsuitable candidates in production; the three-state incremental log classified every write honestly (6 × `first fetch`, 6 × `content changed`, no wrong skip); both rollbacks returned the collection to exactly 29098 points; read isolation held (campus 28/32 **with** 33 live points in the collection).

### 4. Final regressions (after rollback, collection at 29098 points)

| Set | Outcome | Invariant |
| --- | --- | --- |
| campus (32 questions) | **28/32 = 88%** (EN 92% · IT 85% · ZH 86%) | same misses: c003 · c011 · c012 · c034 |
| smoke slides (40) | **38/40 = 95%** | same misses: q018 · q028 |
| control (5) | **5/5 = 100%** | — |

Two complete runs with live writes and rollbacks left the snapshot untouched: the read/write split (the `ingest_source` filter in the prefetch branches; deletion bound to `(url, ingest_source)`) is verified end to end.

### 5. Routing accuracy on the campus set

The router (`route()` in `rag/agent.py`) was scored on the 32 questions of `gold/campus.jsonl`: **exact 22/32 · wide 26/32**, `both` chosen 4 times, 0 fallbacks, identical over two runs. *Exact* counts a routed target equal to the question's `target`, so `both` is a miss; *wide* accepts any routed set that contains the target (`RoutingReport` in `rag/gold.py`). The router prompt measured is pinned by its hash in `tests/test_agent.py` (`ROUTER_PROMPT_SHA256`): changing the prompt requires rerunning this report in the same commit. The figure is single-turn (entry of 2026-08-27, section 1).

### Reproducibility

**Measured configuration**: every figure in this entry comes from commit `ee15f37`; both arms ran on the same tree (no code change between the two runs). Afterwards, **without remeasuring**, two design defects the run itself exposed were fixed: the candidate choice admits an explicit refusal ("none of the candidates can contain the answer"), and candidates are traced back through the `referrer_url` when the retrieval hits are PDFs without outlinks. Both fixes stand on their own — a forced choice writes into the shared knowledge base pages the model itself calls irrelevant; a blind graph shuts a whole class of questions out of deepening — but **their effect on the score is not measured**. The remeasurement runs in M3 on the size grid (`#24`): a comparison with the 0/7 here has to keep in mind that two variables changed together (the fixes and the model size).

Gate: `uv run python -m rag.live --measure-gate` (labels in `gold/relevance-gate.jsonl`). Run: `uv run python -m rag.agent "<question>" --question-id gNNN --run-id live-<id>` for the seven questions of `gold/campus-autogrow.jsonl`; scoring with `uv run python -m rag.gold gold/campus-autogrow.jsonl --live on`; rollback with `uv run python -m rag.live --rollback <run_id>`. Routing report: `uv run python -m rag.gold gold/campus.jsonl --routing`. Decision log per question in `data/webcorpus/decisions.jsonl` (outside the repository). Models: Qwen3-Embedding-0.6B (CPU for the live branch), the Qwen3 0.6B reranker, LLM `qwen3:4b-instruct-2507-q4_K_M` through Ollama, `temperature=0.0`, `seed=0`.

## 2026-08-23 — Outlinks and candidate ranking for the deepening loop

### 1. How many links a page offers

In the registry of the two seed crawls, a page has a median of **79** non-PDF outlinks (p90 **138**, max **232**; all outlinks: **83 / 143 / 640**), and PDF outlinks reach p90 **9** and max **408**. A cap of 10 candidates drops about nine links in ten, so the ranking has to be explicit rather than follow DOM or registry order; the rule is in [unifi-web-source.md](unifi-web-source.md). Every attachment row in the registry on 2026-08-24 (**132/132**: 127 from the first crawl, 5 written live by the run `live-stage9-nodeepen`) appears among its carrier page's outlinks, which is why pages the retrieval returned are excluded from the candidates.

### 2. Offline ranking quality

On the gold questions with their real carrier pages: g001's correct PDF ranks **2/32**, with a margin of **+0.267** at the top-5 boundary; g002's ranks **3/40**, margin **+0.056**. Both are inside the top 5, so none of the named fallbacks (lexical pre-filter, GPU encoding window, anchor-vector cache) was needed. g002's thin margin is a known weak point: a sibling PDF on the same page has a word-for-word identical anchor, and the only distinguishing signal is the DOM section heading, which `extract_links` does not collect (`#23`).

### Reproducibility

Registry `data/webcorpus/registry.jsonl` of the 2026-08-22 crawls (outside the repository); ranking by `narrow_candidates()` in `rag/agent.py` with the CPU dense encoder, as of commit `52cd016`, which recorded these figures. No CLI runs the ranking on its own, and the counting method behind the outlink statistics was not recorded; the registry has grown with live rows since.

## 2026-08-22 — Two seed crawls of the campus website

### 1. The crawls

| Run | Site sections | Items fetched | At the 500-item cap |
| --- | --- | --- | --- |
| `crawl-20260822-143647` | `ingegneria` **497** (**370** pages + **127** PDFs) · `servizi` **1** | **498** | 940 URLs left in the queue |
| `crawl-20260822-164843` | `servizi` **327** · `mobilita` **74** · `international` **99** | **500** pages | 2101 URLs left in the queue |

Together: **998** items (**871** pages and **127** PDFs) over 4 site sections, indexed as **29098 points** in `unifi_web` — the count the evaluation isolation and every rollback are checked against (entry of 2026-08-24). The numbers are read from each run's `manifest.json` and from the registry. Office attachments are not followed: the **46** found in the first crawl were all blank application-form templates.

### Reproducibility

```bash
uv run python -m rag.crawl --out data/webcorpus --sections servizi,mobilita,international    # the second run
uv run python -m rag.webparse data/webcorpus/<run_id>
uv run python -m rag.chunk data/webparsed/<run_id> --out-dir data/webchunks/<run_id>
uv run python -m rag.index data/webchunks/<run_id> --collection unifi_web
```

The first run used an earlier scope table, recorded in its manifest (`ingegneria` `/`, `international` `/international`, `servizi` `/vp-`; no `mobilita`), so the current `DEFAULT_SCOPE` reproduces the second run only. Snapshots in `data/webcorpus/` (outside the repository); code as of commit `20ab9f2`.

## 2026-08-21 — Full corpus indexing, the extended gold set, local generation

### 1. Index expansion: from 4 to 31 slide decks

The whole PPM corpus (31 PDFs, ~1200 pages) was converted and indexed locally (RTX 4070 Laptop GPU, 8 GB):

| Phase | Command | Outcome |
| --- | --- | --- |
| Parsing | `uv run python -m rag.parse data\corpus\PPM` | 31/31, ~15 min |
| Chunking | `uv run python -m rag.chunk data\parsed` | 31/31, **1234 chunks** |
| Indexing | `uv run python -m rag.index data\chunks` | collection `slides`, count = 1234 |

Adaptive routing confirmed the distribution the probing phase predicted: 26 `classic` files, 4 `classic-formula`, 1 `classic-ocr`. Parsing took far less than the initial estimate (~1 h): the layout models run on CUDA, and the OCR engine Docling selects (RapidOCR/onnxruntime) is an order of magnitude faster than the earlier measurement with EasyOCR (527 s for the deck `3.5-HTML5-Part-2`).

### 2. Retrieval evaluation: a 40-question gold set and a control group

The smoke set grew from 2 to **40 questions** (stratified coverage of the 31 decks; drafted by an LLM from the chunks and checked by hand against the cited sources). Against inflation, a **control group** of 5 questions was written directly from the original PDFs, without looking at the chunks, to measure any lexical leakage between the wording of a question and the indexed text.

| Set | hit@5 (rerank on) |
| --- | --- |
| smoke (40 questions, EN→EN) | **38/40 = 95%** |
| control (5 questions) | **5/5 = 100%** |

The control group does not score lower than the main group: no inflation from lexical leakage is measurable, and the 95% is taken as reliable. The two misses are instructive near misses for the error taxonomy (`#23`): `q018` (media queries) retrieves the right deck but an adjacent page with overlapping meaning; `q028` (the exec form of CMD) suffers competition between the two Docker decks, whose contents overlap.

A side observation: the text extracted from the PDFs carries typographic noise (`E XAM G RADING`, `c1ass`, `handleerrors`) that hurts BM25's lexical recall; the dense branch is immune to it (`#23`).

### 3. Local generation with Ollama (Qwen3-4B instruct, q4_K_M)

The first end-to-end check of the retrieval → generation chain running entirely locally (OpenAI-compatible endpoint, `uv run python -m rag.answer "<question>"`):

- **Groundedness**: the 8 trial answers were correct and faithful to the retrieved excerpts; no hallucinated content observed.
- **Language adherence**: a question in Italian → an answer in Italian (the "same language as the question" requirement).
- **Out-of-domain refusal**: to a question foreign to the course (Kubernetes ingress) the model answers correctly that the excerpts do not contain the information, without inventing.
- **Citation-marker fidelity — a problem found**: the quantised 4B model does not reliably copy the `[file p.N]` markers into the answer body: it shortens them, writes `[Excerpt N]`, or copies a file name the system prompt gave as an example. The web interface therefore renders sources from retrieval metadata, not from the model's text ([decisions.md](decisions.md), 2026-08-21, *The campus source and the agent*, point 5), and numbered citations replaced the markers (entry of 2026-10-12, section 6). Citation fidelity becomes a variable of the 0.6B/4B/8B size comparison (`#27`).
- **GPU memory**: measured peak **7761 / 8188 MiB** during an answer (dense encoder Qwen3-Embedding-0.6B in **bfloat16** ≈ 1.2 GB + reranker fp16 ≈ 1.2 GB + LLM q4 ≈ 2.6 GB + activations). The three models fit on 8 GB, at the limit: between questions the Ollama model has to be unloaded (`ollama stop …` or `OLLAMA_KEEP_ALIVE=0` on the server side), otherwise the default residency (5 min) causes an OOM on the next question.

### Reproducibility

Index rebuilt from scratch in the collection `slides` (embedded Qdrant, `data/qdrant/`); gold sets versioned in `gold/smoke.jsonl` and `gold/control.jsonl`; reference answers (copyrighted excerpts) outside the repository in `data/gold/answers/`. Generation model: `qwen3:4b-instruct-2507-q4_K_M` through Ollama 0.32.15, endpoint `http://localhost:11434/v1`.

## 2026-08-02 — Adaptive parsing routes, and OCR against a VLM

### 1. Routing over the 31 documents

`rag/probe.py` reads four signals from the PDF structure without loading a model or rendering a page — text per page, share of empty pages, image objects, font table — and routes each file: `classic + ocr` **1** document (`3.5-HTML5-Part-2`, **16 of 32** pages nearly empty), `classic + formula` **4** (the image and video compression decks), `classic` **26**. No false positive; **27/31** documents skip the formula model and **30/31** skip OCR. The thresholds are this corpus's measured values (`EMPTY_PAGE_CHARS = 50`, `NEEDS_VISION_RATIO = 0.3`); the rules are in [rag-pipeline.md](rag-pipeline.md).

### 2. OCR against a VLM on the image-based deck

`3.5-HTML5-Part-2` parsed both ways: OCR **527 s** (measured on 2026-07-31), VLM **1059 s**. The VLM produces more characters (**22621** against **20032**) but fewer distinct words (**671** against **729**), losing technical literals such as `avc1.42e01e`, `autoplay` and `codecs` for narrative words: the VLM paraphrases, OCR transcribes, and BM25 depends on literal tokens. Dead sections: **20** with the VLM, **19** with OCR. The page header `HTML &amp; CSS` pollutes more with the VLM: it repeats on **21/32** pages with OCR and on **32/32** with the VLM. OCR doubles what the text layer gives (**10001 → 20032** characters, also measured on 2026-07-31). An empty-page ratio above the threshold therefore routes to `classic + ocr`, not to the VLM.

VLM speed: more than **56 s** per page on CPU, **33 s** per page on the laptop GPU with the CUDA build of torch — only **1.7×** faster, because token-by-token decoding is bound by latency, not compute. The classic pipeline runs at about **0.8–0.9 s** per page on CPU.

### 3. What the default configuration drops

- **Formulas**: `2.1 IMAGES GENERAL CONCEPTS` (**35** pages) shows **1** `formula-not-decoded` placeholder without enrichment and **4** LaTeX formulas with it — three were dropped without even a placeholder. Counting placeholders underestimates the loss.
- **Images**: in **9** sampled decks (about **322** pages), **63** dead sections — a heading with nothing but `<!-- image -->` under it — and **401** image placeholders (counted on 2026-08-04). Extreme case `3.5`: **19/19** sections dead. This is the denominator of the picture-description ablation (`#28`).
- **Page furniture**: a genuine section spans **2–4** consecutive slides, far below a repeated header's 21 of 32 pages (section 2; counted on 2026-08-04); this sets the furniture threshold (`furniture_threshold()` in `rag/chunk.py`).
- **Ligatures**: present in the text layer of **17** PDFs, up to **97** in one (`non-proﬁt`, `conﬁgured`, `micc.uniﬁ.it`); NFKC normalisation in `rag/parse.py` leaves **0**.

### Reproducibility

`uv run python -m rag.probe data\corpus\PPM` for the routing; `uv run python -m rag.parse "data\corpus\PPM\3.5-HTML5-Part-2--CSS-Positioning-Classic-Part-1.pdf" --profile manual --pipeline vlm` against the default route for the comparison. Code as of commits `aaf93da` and `f171b6f`; `pypdf` 6.14.2 (`uv.lock` at `aaf93da`). The nine sampled decks were not listed in the record.

## 2026-07-31 — The corpus measured

- **Size**: **31** PDFs, about **1200** pages and **650 000** characters, in `data/corpus/PPM/` (outside git: copyrighted material).
- **Language**: English in about **23** (Django, Docker, JavaScript, image and video compression, REST, Flask), Italian or mixed in about **8** (`3.1-web-intro-html`, `3.6`–`3.8`, `HTML5_tag_semantici`). Languages also mix inside one file, which is why `locale` is a chunk field.
- **Text layer**: present in all **31**; no scanned document.
- **OCR on a document that has a text layer is waste**: a **28**-page deck gives the same output with and without OCR (**11040** characters) in **43.8 s** against **27.0 s**, so OCR costs **62%** more time for nothing. `do_ocr` is off by default in `rag/parse.py`, against Docling's own default.

### Reproducibility

Measured with `pypdf` over `data/corpus/PPM`, before it was a locked dependency, so its version was not recorded (commit `fb00303` records the figures); `uv run python -m rag.probe data\corpus\PPM` reproduces the page and text-layer counts. The 28-page deck of the OCR comparison was not named in the record.
