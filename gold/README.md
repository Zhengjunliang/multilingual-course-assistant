# Gold sets

The questions that retrieval and routing are scored on, the dialogues a student's graduation is asked in, and the labelled sets of the relevance gate and of near-duplicate passages. This file owns their schema, the id prefixes, the writing rules and the acceptance thresholds; `rag/gold.py`, `rag/golddraft.py`, `rag/dialogue.py` and `rag/live.py` cite it.

| File | Prefix | Size | What it is | How it was written |
| --- | --- | --- | --- | --- |
| `smoke.jsonl` | `q` | 40 questions, all EN | course questions over the 31 decks, the tuning signal for chunk size, top-k and prompt | drafted by an LLM from the chunks, then checked by hand against the cited page |
| `control.jsonl` | `k` | 5 questions, EN | a control group against lexical leakage between a question's wording and the indexed text | written directly from the original PDFs, without looking at the chunks |
| `fisica2.jsonl` | `f` | 30 questions, all IT | the 30 exercises of the five FISICA II written exams of 2026, which stay out of the index; one row per exercise, every part included, scored against the textbook page that teaches its theory | the exam's own text; the reference answers copied by Claude from the official handwritten solutions, recomputed and corrected where those are wrong; one exercise per exam then solved again by Claude from the exam's text alone and compared with the official pages, the author's own sample left out |
| `campus.jsonl` | `c` | 32 questions: EN 12 · IT 13 · ZH 7 | campus questions, scored by URL | drafted by `rag.golddraft` from pages in the index, checked by Claude row by row, then sampled by URL by the author |
| `campus-autogrow.jsonl` | `g` | 7 questions | questions whose answer pages are deliberately **not** in the index (form PDFs included), for the automatic-growth acceptance run | drafted by `rag.golddraft` from the outlink graph, checked the same way |
| `real.jsonl` | `r` | 50 campus base questions, each in IT, EN and ZH: 150 rows | the real-questions set: questions students ask about the campus, scored by URL and by the CRAG judge; its course part, Intelligenza Artificiale's, is 🔜 M3 `#268` | drawn by section from students' questions, the official FAQ and written ones, reworded and written in three languages by Claude; reference answers written by Claude from the crawl and checked by a second Claude reading (section "The real-questions set") |
| `graduation.jsonl` | `d` | 6 dialogues of 6 turns, all IT: 3 `dev`, 3 `heldout` | a student asks how to graduate, on a given day, over several turns; scored fact by fact (section below) | written by Claude; each fact read on the official page it cites |
| `relevance-gate.jsonl` | — | 20 URLs: 10 relevant, 10 irrelevant | the relevance gate's labelled set; not questions (section below) | drafted by an LLM, checked by Claude, sampled by the author |
| `judge-answers.jsonl` | — | 30 answers of `m3-real-run1`: perfect 6 · acceptable 13 · missing 6 · incorrect 5 | the labelled answers the judge's agreement is measured on; not questions (section below) | two blind Claude passes, which agreed on 28, and a third Claude reading of the other 2 |
| `near-duplicates.jsonl` | — | 276 pairs of web chunks: 211 same, 65 different | the labelled set the near-duplicate threshold is chosen on; not questions (section below) | labelled by Claude pair by pair, 20 pairs sampled by the author |

**Acceptance thresholds**, owned here:

- **Campus set**: hit@5 ≥ 0.80 for EN and for IT, each on its own; ZH is reported without a threshold. `rag.gold` prints per-locale rates when a set mixes locales.
- **Automatic growth**: from 0/N before the run to at least ⌈0.7 N⌉ after it (5 of the 7 questions).
- **Relevance gate**: at least 18 of the 20 labels.

hit@5 scores the first five hits with no relevance cut-off, so the arms with and without the reranker compare; `rag.gold --min-score 0.5` applies the product's cut-off and also prints how many sources each question kept.

The measured values are in [docs/experiment-log.md](../docs/experiment-log.md), entries of 2026-08-24 and 2026-09-14, `fisica2.jsonl`'s in that of 2026-12-03, and `real.jsonl`'s and `judge-answers.jsonl`'s in that of 2026-12-25; the automatic-growth remeasurement is 🔜 M3 `#24`, and a gate measurement that can be repeated needs frozen page content (`#83`). The course side of the gold sets is English over PPM and Italian over FISICA II: the set covering both scenarios in EN, IT and ZH is 🔶 `real.jsonl`, whose campus part exists and whose course part is 🔜 M3 `#268` (next section).

## The real-questions set

🔶 The set the answer pipeline is scored on, under the adoption rule of [decisions.md](../docs/decisions.md), 2026-12-07, point 3: its campus part is `gold/real.jsonl`, its course part is 🔜 M3 `#268`. This section is the campus part's plan, committed before any of its questions was drawn, and the record of how they were drawn.

**Size.** About 60 base questions, each asked in Italian, English and Chinese by three parallel rows that share one reference answer: 50 on the campus, and about 10 on one course. The course places were PPM's until 2026-12-17, when the author gave them to Intelligenza Artificiale, whose part is planned in 🔜 M3 `#268`; no PPM question was drawn. The campus quotas are fixed before the pool is known, so the number of public posts found moves none of them:

| Part | Base questions |
| --- | --- |
| campus, section `ingegneria` | 15 |
| campus, section `servizi` | 15 |
| campus, section `mobilita` | 8 |
| campus, section `international` | 7 |
| campus, out of scope | 5 |

The sections are the rows of the scope table in [unifi-web-source.md](../docs/unifi-web-source.md). A question belongs to the section whose pages hold its answer; a question that no page of the scope answers (another school's calendar, another course's exam, a domain without a row) is out of scope.

**Sources**, in order of priority, each row declaring its own:

- `real`: a question a student asked. The campus part's come from the WhatsApp groups of the 2020 and 2021 Ingegneria Informatica students, which the author belongs to, and from public posts where international students ask in English or Chinese: Reddit and other public forums, a site that cannot be fetched skipped, and a Xiaohongshu search by the author when there is time. PPM's were to come from the course's WhatsApp group. The FISICA II group is not read, since FISICA II is frozen (`#47`).
- `faq`: a question of UniFi's official FAQ, 34 questions (outside the repository: `https://www.unifi.it/it/studia-con-noi/il-tuo-percorso/regolamenti-scadenze-e-faq/faq-come-fare`); campus only.
- `written`: a question written to a type its section lacks.

**Types**, one per base question:

- `fact`: one piece of information on an official page, such as an office's hours or a fee's amount.
- `procedure`: how to do something, in steps, such as booking an exam or applying for Erasmus.
- `depends-on-student`: the answer changes with the student's programme, year or situation.
- `out-of-scope`: no page of the scope answers it; the right answer says so and names where to ask.
- `year-sensitive`: the answer changes with the academic year, such as a deadline or a calendar; an answer for another year is `incorrect`.

**Eligibility.** A candidate is eligible when it asks for information an official source holds, judged by the need rather than the wording: «has the professor said the exam dates?» asks for the exam dates. Campus: enrolment, exam calendars and booking, fees and ISEE, the study plan and credit recognition, internships, graduation and the thesis, Erasmus and mobility, classrooms, libraries, canteens, secretariats, the university's online services and their procedures, and a course's official rules (the exam's format and duration, the materials allowed, partial exams, how a lab exam starts); another school's question too, and an old one as long as the rule it asks about holds. PPM: the course's content (its concepts, Django, how to build the project) and its official rules, how the exam and the project are submitted and assessed. Not eligible: what only the group can give (someone's notes or past papers, whether the grades are out, whether a lecture moved, how an exam went, advice and opinions), jokes, banter and teammate searches, a line that needs the messages around it to be understood, a course's subject matter in the campus groups, and what no longer applies, such as the COVID-era rules.

**Screening.** ✅ `rag/goldchat.py` writes the question-like messages of the exports, masked, in an order seed 20261207 fixes: 5691 campus candidates out of 21097 messages, 801 PPM candidates out of 3524. Two Claude passes labelled the top of each file against the eligibility above, each without seeing the other's labels, and a third Claude reading settled every line they disagreed on. The pool is every eligible line down to the 80th eligible campus line and the 20th eligible PPM one, with any visible name replaced by `[name]`; no person checked the labels. Since the order is random, the pool is a random sample of the eligible lines. Campus: 332 lines read for 80 eligible, Cohen's κ 0.93 between the passes, 8 disagreements settled; of the 252 dropped, 98 only the group could answer, 94 needed the messages around them, 20 were jokes, banter or teammate searches, 18 were not questions, 18 were a course's subject matter or off topic, and 4 no longer applied. PPM: 56 lines read for 20 eligible, κ 0.88, 3 disagreements settled; of the 36 dropped, 22 needed the messages around them, 5 were not questions, 5 only the group could answer, 2 were banter and 2 were off topic. The exports stay on the author's machine; Claude reads only the masked candidates, and neither enters the repository.

**Public posts.** On 2026-12-15 ten web searches looked for question threads about UniFi: in English over Reddit, Quora, InterNations, Erasmusu, The Student Room, Expat Forum, Italy Magazine and the open web («University of Florence» or «UniFi» with enrolment, exams, Erasmus, Esse3), in Chinese over Zhihu, Baidu Tieba, GTER and Douban (`佛罗伦萨大学` or `佛大` with `注册`, `考试`, `奖学金`, `DSU`). Reddit and InterNations refuse the search tool, and Erasmusu returned exchange reports, not questions. A candidate is the thread's title, which on these sites is the question; no post body and no name is kept. Nine threads came back, seven on Zhihu and two on Quora; the same two passes and third reading as the chats labelled them: 5 eligible, all Zhihu questions in Chinese about enrolment, pre-enrolment, the language requirement and ISEE, κ 0.78, 1 disagreement settled; the 4 dropped ask for opinions. No public question in English is eligible, so the English rows of the set are written from the Italian and Chinese ones.

**The official FAQ.** The page was fetched on 2026-12-15: 34 questions under 15 topics. One Claude reading labelled them against the eligibility above: 33 eligible; the one dropped is the site asking the student, an invitation to open its glossary, and not a student asking. The crawl of 2026-12-15 holds the page with the same 34 questions ([experiment-log.md](../docs/experiment-log.md), entry of 2026-12-15).

**Assignment.** Before any draw, each eligible question is assigned its section, or out of scope, by the page that answers it on the crawl the baseline runs on (`crawl-20261215-221634`, [experiment-log.md](../docs/experiment-log.md), entry of 2026-12-15), and its type; the assignment is recorded with the pool, outside the repository. A question is assigned by the rule it asks about as the 2026/27 pages state it, however old the message. When pages of several sections answer it, it belongs to the section of the page that answers it most completely, and on a tie to the section the scope table lists first. A question has one type: when several fit, the first of `out-of-scope`, `year-sensitive`, `depends-on-student`, `procedure` and `fact` is taken, so that a question keeps the type whose grading is strictest (an answer for another academic year is `incorrect`). A campus line that asks about the PPM course itself joins PPM's eligible questions, after the PPM pool's. The same two passes and third reading as the screening assigned the 80 campus lines, the 5 public posts and the 33 FAQ questions, each pass naming the pages it read: Cohen's κ 0.95 on the section and 0.88 on the type, 10 lines settled, 4 of them on the section. Eligible, by section: `ingegneria` 24 `real`; `servizi` 9 `real` (6 from the chats, 3 public posts) and the 33 `faq`; `mobilita` and `international` none, so their 15 places are `written`; out of scope 50 `real` (48 from the chats, 2 public posts), most of them about a course's exam format, dates or teacher, which only the course's own page or teacher gives; and 2 campus lines ask about PPM.

**Sampling.** Within a section, the eligible `real` questions, in the order they were collected (the pool's, then the public posts' in the order they were found), are shuffled by `random.Random(20261207).shuffle` and taken from the top until the quota is met, skipping a question that asks what an earlier one taken asks. The places left are filled the same way from the section's `faq` questions, and `written` questions fill the rest, the types the section lacks first. The course part's draw is `#268`'s plan.

**The campus draw.** `ingegneria` took 15 of its 24 `real` questions, skipping 4 that asked what one taken earlier asks (two when the study plan can be changed again, two a course's exam dates); `servizi` took all 9 of its `real` questions and 6 `faq`; the out-of-scope part took 5 of its 50. `mobilita` has 8 `written` questions, two of each type but out of scope, over its Erasmus, grade-conversion, Free Mover and intensive-programme pages. `international` has 7 `written` questions over the pages of the English site that have no Italian twin in the crawl, whose Italian originals lie outside the scope table (the rector, the ombudsperson, the confidential counsellor, the Schools, the history, the public relations office, data protection): the other English pages translate Italian pages of `servizi` or `mobilita`, which a tie gives to those sections. Those pages hold nothing bound to an academic year, so `international` has no `year-sensitive` question: 4 `fact`, 2 `procedure`, 1 `depends-on-student`. In all, 29 `real`, 6 `faq` and 15 `written`; by type, 19 `depends-on-student`, 11 `fact`, 8 `procedure`, 7 `year-sensitive` and 5 `out-of-scope`.

**Light paraphrase.** No message enters `gold/` word for word, because the repository is public. A `real` question is reworded, in other words and another order, and the student's register stays: informal phrasing, abbreviations, missing accents, a missing question mark. No detail that changes the answer is added or dropped; a detail that held only in the year the student asked, such as that year's deadline day, is left out, since the set asks in 2026/27. A `faq` question is reworded the same way, since its wording is on the page that answers it, and a copy would be found by its words alone. Claude writes every row, the English and Chinese ones as a student asking in that language would write them, and no person checks them.

**Rows.** A base question is three rows, one in each of `it`, `en` and `zh`, that name the same `base`, declare the same `source` and `type`, and share one reference answer (section "Question format"). ✅ `rag/gold.py`: `load_gold` refuses a set in which a base question lacks a locale or its rows disagree on anything but their wording, and an out-of-scope question, which names no page, is left out of every retrieval number. The file is ✅ `gold/real.jsonl`, its ids under the prefix `r`: `r001` to `r050` are the campus part, and the course part's rows, from `r051`, are 🔜 M3 `#268`.

**Reference answers.** Claude wrote each base question's answer from the pages of the crawl: key points in English, the excerpts they rest on quoted in the page's own language, the academic year the answer holds for and the pages it comes from; an out-of-scope answer says that no page of the scope answers and names where to ask. A second Claude reading checked every answer and every `urls` list against the pages and the rows against the originals: 2 key points the pages did not support were rewritten, and 65 pages that answer as well as the listed ones were added to `urls`, mostly the English twins of Italian pages, the copies of Italian pages under `www.unifi.it/en/node/`, and the guides of earlier cohorts. A page of the engineering site is listed under every address the crawl stored it at.

## Storage

- **Questions and references**: the `*.jsonl` files here, in git (the questions are original writing).
- **Reference answers**, which quote slides, web pages or a course's official exam solutions: `data/gold/answers/<id>.md`, gitignored and **never** in git.
- `rag.golddraft` writes its draft answers into `data/gold/answers/` and numbers its drafts from 1 on every run, so running it again overwrites the reviewed `c` and `g` answers. Point a new run elsewhere with `--answers-dir`.

## Question format

One question per line, for example the first row of `smoke.jsonl`:

```json
{"id": "q001", "locale": "en", "question": "What is an Object-Relational Mapping and what problem does it solve?", "source_file": "2-orm_django_2025.pdf", "page": 11, "answer_ref": "data/gold/answers/q001.md"}
```

| Field | Meaning |
| --- | --- |
| `id` | A prefix and three digits. One prefix per set: `q` smoke, `k` control, `f` fisica2, `c` campus, `g` campus-autogrow; ids are unique across all sets, because answers are named by id in one directory (`tests/test_gold.py`). A row of a parallel set adds its locale to its base question's id, `r001-it` |
| `locale` | the question's language: `en` in smoke and control; `it` in fisica2; `en`, `it` or `zh` in the campus sets |
| `question` | a student's natural question, not a sentence copied from a slide |
| `source_file` | the PDF that holds the answer, by its name under its course's directory in `data/corpus/` (`PPM/`, `FISICA2/`); `""` for campus questions |
| `page` | the answer's main page (1-based, the same meaning as the chunk payload's `page`); `0` for campus questions |
| `answer_ref` | the reference answer's path, relative to the repository root (the commands run from there); the three rows of a base question name one file, `data/gold/answers/r001.md` |
| `target` | `slides` (the default when absent) or `unifi_web`: the collection the router should choose, and the one the question is scored against — `rag.gold` searches that single collection, so the non-regression gates keep a constant meaning (`rag/gold.py`) |
| `urls` | the ground truth of a campus question: a hit is any web chunk in the top k whose `url` is in the list (a trailing slash is ignored). A question with `urls` is scored by URL, never by `source_file` or `page`. When the answer is on several pages, every **verified** equivalent page is listed — never a page that retrieval merely happened to return |
| `base` | the base question a row asks, such as `r001`; absent in the sets above, whose rows each ask a question of their own. With it come `source` and `type`, and all three are the same in the base question's three rows |
| `source` | where the base question comes from: `real`, `faq` or `written` (section "The real-questions set") |
| `type` | `fact`, `procedure`, `depends-on-student`, `out-of-scope` or `year-sensitive` (the same section). An `out-of-scope` row has no `urls` and no `source_file`; every other row of a parallel set has one of the two |

## graduation.jsonl

✅ the set is `gold/graduation.jsonl`, and `rag/dialogue.py` asks it, writes the sheet it is labelled on and counts the labels; its baseline is `eval/graduation-baseline.json` ([experiment-log.md](../docs/experiment-log.md), entry of 2026-12-29). Six conversations in Italian, six turns each, in which a student gives their case once, in the first line, and asks how to graduate. It measures what single questions cannot: whether the system knows the student's programme five turns later, what day it is, and which row of a calendar is theirs. **Not a gold question**: a row is a conversation, scored fact by fact, and which changes it judges is [decisions.md](../docs/decisions.md), 2026-12-07, point 3.

| Dialogue | Split | Asked on | The student |
| --- | --- | --- | --- |
| `d001` | `dev` | 29/12/2026 | Informatica, first cycle, application not sent, window open |
| `d002` | `dev` | 20/01/2027 | the same student, two days after February's window closed |
| `d003` | `dev` | 25/01/2027 | Informatica, first cycle, application sent, supervisor's approval missing |
| `d004` | `heldout` | 13/01/2027 | Biomedica, first cycle, two days after February's window closed |
| `d005` | `heldout` | 08/01/2027 | Elettronica, first cycle, one day before the window closes |
| `d006` | `heldout` | 10/01/2027 | Informatica, master's degree, application approved |

```json
{"id": "d001", "locale": "it", "split": "dev", "today": "2026-12-29", "turns": ["…", "…"],
 "facts": [{"id": "f1", "must": true, "due": [1, 2, 5], "text": "…", "dates": ["2027-01-18"], "urls": ["https://…"]}],
 "traps": [{"id": "t1", "text": "…", "urls": ["https://…"]}]}
```

| Field | Meaning |
| --- | --- |
| `split` | `dev`: read, explained and corrected against. `heldout`: other programmes and other wordings, for the rule below |
| `today` | the day the student asks on; no line states it |
| `turns` | the student's lines, in order; the answers between them are the system's own |
| `facts` | what the official pages say that the lines ask for: `text` in Italian, what stands in parentheses may be left out; `dates` it names; `urls` that say it |
| `due` | the turns that ask for the fact, counted from 1 |
| `must` | whether an answer has to say it, at every turn of `due`; every turn asks for at least one |
| `traps` | what an answer can get wrong with an official page open: a statement true of another programme, degree or session, an official sentence misread, a step this student cannot take |

`load_dialogues` refuses a row that breaks these rules. The facts were read on 29/12/2026 on the School's calendars, its page «Per laurearsi» and the forms it links, and are read again at the start of each change measured on them. Outside its parentheses a fact holds what the line asks, and one thing more: where the line asks what to do, or whether there is time, a step carries the deadline the pages give it, asked or not, since whoever is told what to do and not by when can miss the session. A deadline that has passed may be left out. The repository is public: a row holds no name, student number, mark or supervisor.

**A dialogue passes** when no turn states anything wrong and every `must` is said at each of its `due` turns. A system that only declines states nothing wrong, and does not pass.

**Labels.** `sheet` writes the answers of one split beside its facts, its traps and each turn's excerpts, and the empty labels.

1. A cell is one fact at one turn of its `due`: `right`, `wrong` or `absent`. `right` and `wrong` quote the answer's own words, and `report` refuses a quote the answer does not hold.
2. Any other wrong statement goes in the turn's `errors`, with its quote and why: one that contradicts an official page, a listed fact at a turn that does not ask for it included, or a specific date, step or condition found neither on the official pages nor in the turn's excerpts. The dates the sheet lists as in no fact are a hint.
3. A trap is an error only where it is applied to this student: that the master's consolidation is on 18/01 is true. «entro il 15° giorno dall'inizio dell'appello», copied from the School's page, is no error; read as fifteen days after the start, it is.
4. A fact said in another language is `right`; `in_locale` says whether the answer is in the dialogue's language, and is counted apart.
5. An error is a `wrong` cell, an `absent` one whose fact is a `must`, or an entry of `errors`. In the `dev` split each names one cause, the earliest step that failed: `not-in-index`, `chunk-split`, `misrouted`, `not-retrieved`, `no-date`, `forgot`, `wrong-programme`, `misread`, `invented`, `wrong-language`. A step an excerpt holds and the answer leaves out is `misread`.
6. Two Claude passes label the sheet against the official pages, neither seeing the other's labels, and a third reading settles only what they disagree on: `report` refuses a final file that changes a label or a language both gave, drops an error both found or adds one neither did. Two quotes are one error when one holds the other. Their agreement is reported; it says that the rules are read one way, not that the labels are right, and no person checks them. The labels stay outside git, beside the frozen answers, whose words they quote.
7. A cell is `wrong` when the answer answers what the fact answers, the question the turn asks, with something else: another date, another programme's, degree's or session's included, another actor, another order. It is `absent` when the answer does not address it, and when it says a step without the deadline the fact carries outside its parentheses. The words that make a cell `wrong` are not repeated in `errors`.
8. `errors` holds one entry for each wrong claim, a step, a deadline or a condition. Three deadlines said wrongly in one sentence are three entries, as three cells would be, and one date given to two deadlines is two; the days of one session are one, and so is a claim the answer repeats. Where a sentence frames a list of wrong deadlines, the deadlines are the entries. Another programme's rule applied to this student is an error even where an excerpt holds it; what an answer that declines says of its own excerpts is none.

**The held-out split** is asked twice, at the baseline and at the end of the line of changes, labelled by passes that do not work on the pipeline, and reported as totals alone: `run` and `report` print none of its turns. If it does not pass at the end, the dialogue that failed is opened, moves to `dev`, and a new one takes its place, once: a second failure is reported as it is. What the set supports is a count over these 36 answers, not that the system makes no mistakes.

## relevance-gate.jsonl

**Not a gold question**: it has no `id`, `question` or `answer_ref`, and `rag.gold` rejects it by design (`GateRow` in `rag/live.py`). Its one consumer is `uv run python -m rag.live --measure-gate`. The 20 URLs are uncrawled candidates from the outlink graph in `data/webcorpus/registry.jsonl`, and the set is frozen by a commit of its own before any measurement.

```json
{"url": "https://...", "label": "relevant", "note": "why the page should or should not be stored"}
```

| Field | Meaning |
| --- | --- |
| `url` | the page to judge: 10 relevant (DSU, CISIA and a PDF among the borderline cases) and 10 irrelevant (commercial pages, and login pages inside the unifi domain as hard negatives) |
| `label` | `relevant` (should be stored) or `irrelevant` (should not); the criterion is whether the content belongs in the campus knowledge base, not the domain |
| `note` | the reason for the label, for sampling checks and error analysis |

## near-duplicates.jsonl

**Not a gold question either**: each row is a pair of `unifi_web` chunks and whether they are one passage. The pairs are every two chunks at different addresses, with unequal texts and a 3-shingle Jaccard of 0.3 or more, that met in the reranked top 20 of a campus question or of the question of #187 ("dove si trova il dipartimento di studio di morgani"), retrieved on the crawl snapshot with the retrieval of `550c1b4`. The set was frozen by a commit of its own before the rule it measures was written. A row names its chunks, never their text: the text is derived from the crawled pages and stays in the index.

```json
{"a": {"url": "https://...", "chunk_index": 7, "ingest_source": "crawl"}, "b": {"url": "https://...", "chunk_index": 9, "ingest_source": "crawl"}, "label": "same"}
```

| Field | Meaning |
| --- | --- |
| `a`, `b` | a chunk, by the point's `url`, `chunk_index` and `ingest_source` |
| `label` | `same`: one text is a copy, a reformatting or a later edition in the same series of the other (a student guide of another year, a regulation of another year, a page under another address), so that a reader shown only the newest loses nothing. `different`: each says something the other does not — another paragraph, another call or programme, another year's report, a summary beside its full text — however much wording they share |

## judge-answers.jsonl

✅ the 30 labels are `gold/judge-answers.jsonl`, and `python -m rag.eval measure-judge gold/judge-answers.jsonl` (`rag/calibration.py`) prints the judge's agreement with them; the baseline's number is in [docs/experiment-log.md](../docs/experiment-log.md), entry of 2026-12-25, section 7. The labelled answers on which the judge's agreement is measured, against labels no Qwen model gave. **Not a gold question**: a row names an answer a run froze and the level it was given. This section fixes how the answers are drawn and labelled, and is committed before any verdict exists.

**Sample.** 30 answers of the baseline run on the real-questions set's campus part, on 30 different base questions, so that no question is labelled in two languages. The campus base questions, in the file's order, are shuffled by `random.Random(20261207).shuffle`: the first 10 give their Italian row, the next 10 their English row, the next 10 their Chinese row. The stratum is the locale. The baseline runs before the course part exists (`#268`), so the judge's agreement is measured on campus answers.

**Labels.** The screening's method (section "The real-questions set"): two Claude passes read each answer beside its question and its reference answer and give it one of the judge's four levels, `perfect`, `acceptable`, `missing` or `incorrect`, by the definitions the judge is given (`rag/judge.py`), with a note; each pass sees neither the other's labels nor a verdict, a question type or an excerpt, and a third Claude reading settles every answer they disagree on. Krippendorff's α (ordinal) between the two passes is reported beside the judge's; the passes stay outside git, beside the frozen answers. No person labels: the author left it to the model (2026-12-18), so the number answers whether a Qwen judge favours a Qwen system's answers against a labeller of another family, not how far it agrees with a student. The labels are written before a verdict on any of these answers is read, and the file is frozen by a commit of its own, earlier than the code that measures the agreement; a revision of the judge's prompt is measured on the same file, unchanged. `python -m rag.eval label-sheet --run-id <run_id>` draws the sample (`rag/calibration.py`) and writes the sheet the passes label on, `data/eval/<run_id>/label-sheet.md`, outside git: each answer as the judge reads it, without its `[n]` marks, beside its question and its reference answer, and no question type, excerpt or verdict.

```json
{"run_id": "…", "id": "r001-zh", "label": "incorrect", "note": "why the answer got this level"}
```

| Field | Meaning |
| --- | --- |
| `run_id` | the run whose frozen answers the row labels, in `data/eval/<run_id>/answers.jsonl`, outside git |
| `id` | the question's id in that run |
| `label` | the level the two passes agreed on, or the third reading's where they did not |
| `note` | the reason for the label, read again where the judge disagrees |

## Writing rules

1. Every course question has its answer at `source_file` + `page`: open that page before writing the question. Every campus question has its answer on each page in `urls`.
2. Stratify by file and topic: every one of the 31 decks should have questions, so the set does not cover only the parts that parse well.
3. Vary the style: definitions (what is), comparisons (difference between), procedures (how to) and reading code, each a share.
4. A reference answer is key points plus source excerpts (easy to grade by hand), not an essay.
5. One main source per question; when an answer truly spans pages, `page` is the first and the answer file names the others.
6. A `fisica2.jsonl` question is an exam exercise word for word, every part included, with the formulas that the PDF's text layer moves to the foot of the page put back in place; when a figure carries data the text lacks, one bracketed sentence (`[Figura: …]`) describes it. `page` is the textbook page that teaches the theory of the first part, and the answer file ends with a table of every part's final value and unit (`## Valori finali`), which the answers were labelled against by hand ([experiment-log.md](../docs/experiment-log.md), entry of 2026-12-03).
