"""The M3 evaluation: retrieval and generation measured apart, per locale, on
a frozen index (docs/architecture.md, row "Evaluation"; the reasons are in
docs/decisions.md, 2026-11-01, *Retrieval and generation are measured apart*).

Two steps, so that a judge never shares a card with the model it judges and
frozen answers can be judged again. `generate` retrieves every gold question
from its `target` collection, as the smoke gate does, and ranks the top 10
with and without the reranker; it answers as the site does, from the
reranker's top `TOP_K` above `RELEVANCE_CUTOFF`, in the language it detects
in the question, at temperature 0 and seed 0, and runs the format checks of
rag/formatcheck.py on each answer. The answers, with their contexts and
reference answers, are frozen in data/eval/<run_id>/answers.jsonl, outside
git; the run's numbers and identity go to eval/<run_id>.json, in git, and
hold no text. `judge` gives each frozen answer one verdict on CRAG's four
levels (rag/judge.py), the main score, summed per type and per locale, and
with `--ragas` scores RAGAS's four metrics too; its numbers and identity go
to the same file, and its reasons beside the answers. `label-sheet` draws
the answers whose labels measure the judge, and `measure-judge` measures it
against them (rag/calibration.py); `report` prints a judged run's
cross-lingual gap (rag/gap.py).

Each question's numbers are kept under `questions`; every block above them is
summed from there, so the two steps cannot disagree about a total.

A step takes hours on a shared server, and either can stop: each keeps its
finished rows as it goes (rag/checkpoint.py), so the same command, run again
under the same `--run-id` on the same clean commit, goes on from the last
whole row, and `--max-answers N` ends a launch after N rows, for a run judged
in pieces between other users' jobs. A judge whose server stops answering, or
serves another model, stops too, its rows kept, instead of failing every
verdict after it. Run again once finished, a step leaves the run alone;
`generate` refuses a run id whose artefact holds an earlier run, and `judge`
without `--ragas` an artefact holding RAGAS scores, which it would drop.

    uv run python -m rag.eval generate gold/real.jsonl --run-id <run_id> --index-snapshot <dir>
    uv run python -m rag.eval judge --run-id <run_id>
    uv run python -m rag.eval judge --run-id <run_id> --ragas --max-answers 50
    uv run python -m rag.eval label-sheet --run-id <run_id>
    uv run python -m rag.eval measure-judge gold/judge-answers.jsonl
    uv run python -m rag.eval report --run-id <run_id>
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import shutil
import subprocess
from contextlib import closing
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict

from rag.checkpoint import Checkpoint
from rag.chunk import detect_locale
from rag.formatcheck import CHECKS, run_checks
from rag.gold import EVAL_SCOPE, first_hit_rank, load_gold, missing_answer_refs
from rag.llm import trace
from rag.probe import configure_cli_logging
from rag.search import DEFAULT_RERANK_MODEL, RELEVANCE_CUTOFF, TOP_K, build_reranker, search

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from pydantic import SecretStr
    from qdrant_client import QdrantClient

logger = logging.getLogger(__name__)

ARTEFACT_DIR = Path("eval")
ANSWERS_DIR = Path("data/eval")

# BEIR's and MTEB's cut-offs up to 10; MRR reads the same top 10, a question
# with no hit there scoring 0.
K_VALUES = (1, 3, 5, 10)
RANK_DEPTH = 10

# The two retrieval arms: the reranker's order, which the site answers from,
# and the fusion order alone, the M3 no-rerank baseline.
ARMS = ("rerank", "fusion")

# The generator's decoding: greedy and seeded, so two runs can be compared.
SAMPLING: dict[str, Any] = {"temperature": 0.0, "seed": 0}

# CRAG's four levels and what each scores (Yang et al., arXiv 2406.04744,
# section 4.1): a wrong answer costs what a right one earns, and none costs
# nothing.
Verdict = Literal["perfect", "acceptable", "missing", "incorrect"]
CRAG_SCORES: dict[Verdict, float] = {
    "perfect": 1.0,
    "acceptable": 0.5,
    "missing": 0.0,
    "incorrect": -1.0,
}

# The four RAGAS metrics, under the names the artefact gives them.
METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")

# An answer true to its contexts but not to its question, `[febbraio]`'s kind,
# is listed when faithfulness reaches this and answer relevancy stays below it:
# the midpoint of both scales.
FLAG_THRESHOLD = 0.5


class FrozenAnswer(BaseModel):
    """One line of answers.jsonl: everything `judge` reads, so it needs
    neither the index nor the gold files."""

    model_config = ConfigDict(frozen=True)

    id: str
    locale: str
    question: str
    reference: str
    contexts: list[str]
    answer: str
    refused: bool


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str | None:
    """What git prints; None without git, outside a repository or on an error."""
    program = shutil.which("git")
    if program is None:
        return None
    reply = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [program, *args], capture_output=True, text=True, check=False
    )
    return reply.stdout.strip() if reply.returncode == 0 else None


def code_identity() -> dict[str, Any]:
    """The commit the run's code is, and whether the tree held changes on top."""
    commit = git("rev-parse", "HEAD")
    if commit is None:
        return {"commit": None, "dirty": None}
    # The artefacts of earlier runs wait uncommitted in their directory while
    # the next runs start; they are output, not code.
    status = git("status", "--porcelain", "--", ".", f":(exclude){ARTEFACT_DIR.as_posix()}")
    return {"commit": commit, "dirty": None if status is None else bool(status)}


def server_identity(base_url: str, api_key: SecretStr) -> dict[str, Any]:
    """What the OpenAI-compatible server says it is: vLLM answers `GET
    /version` beside `/v1`, Ollama `GET /api/version`; None from any other."""
    root = base_url.rstrip("/").removesuffix("/v1")
    headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"}
    for path in ("/version", "/api/version"):
        try:
            reply = httpx.get(root + path, headers=headers, timeout=10.0)
        except httpx.HTTPError:
            return {"version": None}
        if reply.is_success:
            return {"version": reply.json().get("version")}
    return {"version": None}


def system_identity(revision: str | None, quantisation: str | None) -> dict[str, Any]:
    """The generator a run asked: the model, what its operator states of its
    weights, the server and the decoding."""
    from config.env import env

    return {
        "model": env.llm_model,
        "revision": revision,
        "quantisation": quantisation,
        "server": server_identity(env.llm_base_url, env.llm_api_key),
        "sampling": SAMPLING,
    }


def server_answers(base_url: str, api_key: SecretStr, model: str) -> bool:
    """Whether the OpenAI-compatible server still serves `model`: after a
    failed verdict, it tells a bad reply from a server gone or serving another
    model, whose failures would otherwise be kept as the judge's."""
    headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"}
    try:
        reply = httpx.get(base_url.rstrip("/") + "/models", headers=headers, timeout=10.0)
        reply.raise_for_status()
        served = {entry["id"] for entry in reply.json()["data"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return False
    return model in served


def references_sha256(references: dict[str, str]) -> str:
    """One hash over the reference answers, which live outside git and are
    copied into each frozen answer: a launch that finds one rewritten belongs
    to another run."""
    digest = hashlib.sha256()
    for path in sorted(references):
        text = hashlib.sha256(references[path].encode("utf-8")).hexdigest()
        digest.update(f"{path} {text}\n".encode())
    return digest.hexdigest()


def check_clean(code: dict[str, Any], partial: Path) -> None:
    """Uncommitted changes leave the commit the same however they change, so
    the rows of launches on them could be two versions' under one identity:
    only a run on a clean commit goes on from a stopped launch, or ends one
    early to go on later."""
    if code["dirty"] is not False:
        raise SystemExit(
            "the code has uncommitted changes, or is outside git: a run that resumes "
            f"or ends early runs on a clean commit (to start over, delete {partial})"
        )


def index_identity(client: QdrantClient) -> dict[str, Any]:
    """The points of each collection, and of each ingest run of the web one,
    read when the run starts: a number measured on another index cannot pass
    for this one's."""
    from rag.index import COLLECTION, WEB_COLLECTION

    identity: dict[str, Any] = {}
    for collection in (COLLECTION, WEB_COLLECTION):
        if not client.collection_exists(collection):
            continue
        entry: dict[str, Any] = {"points": client.count(collection, exact=True).count}
        if collection == WEB_COLLECTION:
            facets = client.facet(collection, key="ingest_run_id", limit=1000, exact=True)
            entry["runs"] = {str(hit.value): hit.count for hit in facets.hits}
        identity[collection] = entry
    return identity


def snapshot_identity(directory: Path, points: dict[str, Any]) -> dict[str, Any]:
    """The frozen index the run claims to read (`rag.snapshot`'s manifest),
    refused when the index holds other points than the snapshot did."""
    manifest = json.loads((directory / "manifest.json").read_bytes())
    collections: dict[str, Any] = manifest["collections"]
    held = {name: entry["points"] for name, entry in points.items()}
    taken = {name: entry["points"] for name, entry in collections.items()}
    if held != taken:
        raise SystemExit(
            f"the index holds {held} points, the snapshot {directory} {taken}: "
            "restore the snapshot before a run that names it"
        )
    return {
        "directory": directory.name,
        "taken_at": manifest["taken_at"],
        "sha256": {name: entry["sha256"] for name, entry in collections.items()},
    }


def retrieval_summary(ranks: Sequence[int | None]) -> dict[str, Any]:
    """hit@k as counts, the gates' N/M, and MRR@10 as a mean."""
    summary: dict[str, Any] = {"questions": len(ranks)}
    for k in K_VALUES:
        summary[f"hit@{k}"] = sum(rank is not None and rank <= k for rank in ranks)
    reciprocal = [1 / rank if rank is not None and rank <= RANK_DEPTH else 0.0 for rank in ranks]
    summary[f"mrr@{RANK_DEPTH}"] = sum(reciprocal) / len(reciprocal) if reciprocal else 0.0
    return summary


def metric_summary(values: Iterable[Any]) -> dict[str, Any]:
    """A metric's mean over the questions it scored, beside the count of each
    reason it scored none: a failure averaged as 0 would mix the judge's
    failures with the system's."""
    scored: list[float] = []
    unscored = {"nan": 0, "failed": 0, "refused": 0}
    for value in values:
        if isinstance(value, str):
            unscored[value] += 1
        else:
            scored.append(float(value))
    return {"mean": sum(scored) / len(scored) if scored else None, "scored": len(scored)} | (
        unscored
    )


def by_locale(
    questions: dict[str, Any],
    summarise: Callable[[list[Any]], Any],
    read: Callable[[dict[str, Any]], Any],
) -> dict[str, Any]:
    """`summarise` over every question, then over each locale's alone."""
    rows: list[dict[str, Any]] = list(questions.values())
    groups = {"all": rows} | {
        locale: [row for row in rows if row["locale"] == locale]
        for locale in sorted({row["locale"] for row in rows})
    }
    return {name: summarise([read(row) for row in group]) for name, group in groups.items()}


def by_type(
    questions: dict[str, Any], summarise: Callable[[dict[str, Any]], Any]
) -> dict[str, Any]:
    """`summarise` over every question, then over each type's alone; a set
    whose rows declare no type has the first alone."""
    types = sorted({row["type"] for row in questions.values() if row["type"] is not None})
    groups = {"all": questions} | {
        name: {key: row for key, row in questions.items() if row["type"] == name} for name in types
    }
    return {name: summarise(group) for name, group in groups.items()}


def verdict_summary(verdicts: list[Any]) -> dict[str, Any]:
    """The count of each level and the mean score of the answers the judge
    gave one; a verdict it failed to give is counted and scores nothing."""
    counts: dict[str, Any] = {level: verdicts.count(level) for level in (*CRAG_SCORES, "failed")}
    scores = [CRAG_SCORES[verdict] for verdict in verdicts if verdict in CRAG_SCORES]
    return counts | {"score": sum(scores) / len(scores) if scores else None}


def check_summary(results: list[Any]) -> dict[str, Any]:
    """A format check's passes over the answers it applies to."""
    applicable = [result for result in results if result is not None]
    return {
        "passed": sum(applicable),
        "applicable": len(applicable),
        "rate": sum(applicable) / len(applicable) if applicable else None,
    }


def rank_in(arm: str) -> Callable[[dict[str, Any]], Any]:
    return lambda row: row["rank"][arm]


def result_of(check: str) -> Callable[[dict[str, Any]], Any]:
    return lambda row: row["format"][check]


def score_of(metric: str) -> Callable[[dict[str, Any]], Any]:
    return lambda row: row["scores"][metric]


def faithful_but_irrelevant(scores: dict[str, Any]) -> bool:
    faithfulness, relevancy = scores["faithfulness"], scores["answer_relevancy"]
    return (
        not isinstance(faithfulness, str)
        and not isinstance(relevancy, str)
        and faithfulness >= FLAG_THRESHOLD
        and relevancy < FLAG_THRESHOLD
    )


def summarise(artefact: dict[str, Any]) -> None:
    """Sum the per-question numbers into the blocks above them, in place."""
    questions: dict[str, Any] = artefact["questions"]
    # No page answers an out-of-scope question: a rank it cannot have is no miss.
    answerable = {key: row for key, row in questions.items() if row["type"] != "out-of-scope"}
    artefact["retrieval"] = {
        arm: by_locale(answerable, retrieval_summary, rank_in(arm)) for arm in ARMS
    }
    artefact["answers"]["refused"] = by_locale(questions, sum, lambda row: row["refused"])
    artefact["format"] = {
        check: by_locale(questions, check_summary, result_of(check)) for check in CHECKS
    }
    flags: dict[str, Any] = {
        "format": {
            check: sorted(key for key, row in questions.items() if row["format"][check] is False)
            for check in CHECKS
        }
    }
    if all("verdict" in row for row in questions.values()):
        artefact["crag"] = by_type(
            questions, lambda group: by_locale(group, verdict_summary, lambda row: row["verdict"])
        )
    if all("scores" in row for row in questions.values()):
        artefact["generation"] = {
            metric: by_locale(questions, metric_summary, score_of(metric)) for metric in METRICS
        }
        flags["faithful_but_irrelevant"] = sorted(
            key for key, row in questions.items() if faithful_but_irrelevant(row["scores"])
        )
    artefact["flags"] = flags


def write_artefact(artefact: dict[str, Any]) -> Path:
    path = ARTEFACT_DIR / f"{artefact['run_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(artefact, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return path


def generate(args: argparse.Namespace) -> None:
    from config.env import env
    from rag.answer import answer
    from rag.index import build_dense_encoder, build_sparse_encoder, open_client
    from rag.llm import build_streamer

    # Read as the step starts: a commit or a checkout during a run of hours
    # would otherwise name code that did not run.
    code = code_identity()
    questions = load_gold(args.gold_file)
    # The reference answers live outside git (gold/README.md), and the judge
    # needs them: stop before a GPU is spent on a run that cannot be judged.
    missing = missing_answer_refs(questions, Path())
    if missing:
        raise SystemExit(f"reference answers missing for {', '.join(missing)}")
    # Read once, so that the hash the run is named by is of the text it copies.
    references = {
        question.answer_ref: Path(question.answer_ref).read_text(encoding="utf-8")
        for question in questions
    }

    run_id = args.run_id or "eval-" + datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    print(f"run_id: {run_id}")
    answers_path = ANSWERS_DIR / run_id / "answers.jsonl"
    artefact_path = ARTEFACT_DIR / f"{run_id}.json"
    checkpoint = Checkpoint(answers_path.parent, "generate")
    with closing(open_client(args.qdrant)) as client:
        points = index_identity(client)
        snapshot = (
            snapshot_identity(args.index_snapshot, points)
            if args.index_snapshot is not None
            else None
        )
        header: dict[str, Any] = {
            "code": code,
            "gold": {
                "path": args.gold_file.as_posix(),
                "sha256": sha256_of(args.gold_file),
                "references": references_sha256(references),
            },
            "index": {
                "points": points,
                "snapshot": snapshot,
                "ingest_source": args.ingest_source,
                "ingest_run_id": args.snapshot,
            },
            "retrieval_settings": {
                "dense_model": args.dense_model,
                "rerank_model": args.rerank_model,
                "rank_depth": RANK_DEPTH,
                "top_k": TOP_K,
                "relevance_cutoff": RELEVANCE_CUTOFF,
            },
            "system": system_identity(args.revision, args.quantisation),
        }
        if checkpoint.complete(header):
            print(f"{run_id}: complete")
            return
        if artefact_path.exists() and not checkpoint.partial.exists():
            raise SystemExit(
                f"{artefact_path} holds an earlier run: give this one another --run-id"
            )
        if args.max_answers is not None or checkpoint.partial.exists():
            check_clean(code, checkpoint.partial)
        rows = checkpoint.resume(header)
        resumed = len(rows)
        if resumed:
            print(f"resumed {resumed}/{len(questions)} from {checkpoint.partial}")
        todo = [question for question in questions if question.id not in rows]
        dense = build_dense_encoder(args.dense_model)
        sparse = build_sparse_encoder()
        reranker = build_reranker(args.rerank_model)
        streamer = build_streamer(env.llm_base_url, env.llm_api_key, env.llm_model, **SAMPLING)

        for question in todo[: args.max_answers]:
            common: dict[str, Any] = {
                "scope": EVAL_SCOPE,
                "collections": (question.target,),
                "ingest_source": args.ingest_source,
                "ingest_run_id": args.snapshot,
            }
            rank = {
                arm: first_hit_rank(
                    question,
                    search(
                        client,
                        question.question,
                        dense,
                        sparse,
                        arm_reranker,
                        limit=RANK_DEPTH,
                        **common,
                    ),
                )
                if question.answerable
                else None
                for arm, arm_reranker in zip(ARMS, (reranker, None), strict=True)
            }
            hits = search(
                client,
                question.question,
                dense,
                sparse,
                reranker,
                limit=TOP_K,
                min_score=RELEVANCE_CUTOFF,
                **common,
            )
            with trace(
                "eval",
                metadata={"run_id": run_id, "question_id": question.id},
                input=question.question,
            ) as observation:
                # The site has the question's text and no label: the language it
                # detects there is the one it asks the answer in.
                asked_in = detect_locale(question.question)
                text = "".join(answer(question.question, hits, streamer, asked_in))
                observation.update(output=text)
            contexts = [hit.chunk.text for hit in hits]
            refused = not hits
            row = {
                "id": question.id,
                "answer": FrozenAnswer(
                    id=question.id,
                    locale=question.locale,
                    question=question.question,
                    reference=references[question.answer_ref],
                    contexts=contexts,
                    answer=text,
                    refused=refused,
                ).model_dump(),
                "numbers": {
                    "locale": question.locale,
                    "base": question.base,
                    "type": question.type,
                    "rank": rank,
                    "refused": refused,
                    "format": run_checks(
                        text,
                        locale=question.locale,
                        question_type=question.type,
                        contexts=contexts,
                        refused=refused,
                    ),
                },
            }
            checkpoint.append(row)
            rows[question.id] = row
            print(f"{question.id} rerank {rank['rerank']} fusion {rank['fusion']}")

    if len(rows) < len(questions):
        print(
            f"generated {len(rows)}/{len(questions)}: "
            f"run it again with --run-id {run_id} to continue"
        )
        return
    answers_path.write_bytes(
        "".join(
            FrozenAnswer.model_validate(rows[question.id]["answer"]).model_dump_json() + "\n"
            for question in questions
        ).encode("utf-8")
    )
    artefact: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **header,
        "resumed": resumed,
        "answers": {"path": answers_path.as_posix(), "sha256": sha256_of(answers_path)},
        "questions": {question.id: rows[question.id]["numbers"] for question in questions},
    }
    summarise(artefact)
    print(f"artefact: {write_artefact(artefact)}")
    checkpoint.finish()


def load_artefact(run_id: str) -> tuple[Path, dict[str, Any]]:
    """A generated run's artefact, after the path it is at."""
    path = ARTEFACT_DIR / f"{run_id}.json"
    artefact: dict[str, Any] = json.loads(path.read_bytes())
    if any({"type", "format"} - row.keys() for row in artefact["questions"].values()):
        raise SystemExit(
            f"{path} was generated before the question types and the format checks, "
            "which the judge's numbers and #21's sample read: use a run generated since"
        )
    return path, artefact


def load_run(run_id: str) -> tuple[Path, dict[str, Any], list[FrozenAnswer]]:
    """A generated run's artefact path, its artefact and its frozen answers."""
    path, artefact = load_artefact(run_id)
    answers_path = Path(artefact["answers"]["path"])
    # The answers are frozen: a file changed since `generate` would be read
    # under the identity of answers it no longer holds.
    if sha256_of(answers_path) != artefact["answers"]["sha256"]:
        raise SystemExit(f"{answers_path} changed since it was generated")
    frozen = [
        FrozenAnswer.model_validate_json(line)
        for line in answers_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return path, artefact, frozen


def judge(args: argparse.Namespace) -> None:
    from config.env import env
    from rag.judge import JUDGE_SAMPLING, JudgeCompleter, RagasMetrics, grade

    code = code_identity()
    path, artefact, frozen = load_run(args.run_id)
    answers_path = Path(artefact["answers"]["path"])
    identity: dict[str, Any] = {
        "code": code,
        "model": env.judge_model,
        "revision": args.revision,
        "quantisation": args.quantisation,
        "server": server_identity(env.judge_base_url, env.judge_api_key),
        "sampling": JUDGE_SAMPLING,
        "ragas": version("ragas") if args.ragas else None,
    }
    header = identity | {"answers": artefact["answers"]["sha256"]}
    checkpoint = Checkpoint(answers_path.parent, "judge-ragas" if args.ragas else "judge-crag")
    if checkpoint.complete(header):
        print(f"{args.run_id}: complete")
        return
    if not args.ragas and any("scores" in row for row in artefact["questions"].values()):
        raise SystemExit(
            f"{path} holds RAGAS scores, which a judge without --ragas would drop: "
            "judge it with --ragas, or a copy under another run id"
        )
    if args.max_answers is not None or checkpoint.partial.exists():
        check_clean(code, checkpoint.partial)
    rows = checkpoint.resume(header)
    resumed = len(rows)
    if resumed:
        print(f"resumed {resumed}/{len(frozen)} from {checkpoint.partial}")
    todo = [row for row in frozen if row.id not in rows]
    completer = JudgeCompleter(env.judge_base_url, env.judge_api_key, env.judge_model)
    metrics = None
    if args.ragas:
        from rag.index import build_dense_encoder

        metrics = RagasMetrics(
            env.judge_base_url,
            env.judge_api_key,
            env.judge_model,
            build_dense_encoder(artefact["retrieval_settings"]["dense_model"]),
        )

    async def judge_all() -> bool:
        """False when the server stopped answering."""
        # One question at a time, as the generator answered: the judge's server
        # runs one sequence at a time for the run to repeat.
        for frozen_answer in todo[: args.max_answers]:
            # A refusal is judged like any answer: missing where the reference
            # answers the question, right where no page does.
            reply = grade(
                completer,
                frozen_answer.question,
                frozen_answer.answer,
                frozen_answer.reference,
                answerable=artefact["questions"][frozen_answer.id]["type"] != "out-of-scope",
            )
            row: dict[str, Any] = {
                "id": frozen_answer.id,
                "verdict": reply.verdict if reply else "failed",
                "reason": reply.reason if reply else "",
            }
            if metrics is not None:
                row["scores"] = (
                    dict.fromkeys(METRICS, "refused")
                    if frozen_answer.refused
                    else await metrics.score(
                        frozen_answer.question,
                        frozen_answer.answer,
                        frozen_answer.contexts,
                        frozen_answer.reference,
                    )
                )
            failed = row["verdict"] == "failed" or "failed" in row.get("scores", {}).values()
            if failed and not server_answers(
                env.judge_base_url, env.judge_api_key, env.judge_model
            ):
                return False
            checkpoint.append(row)
            rows[frozen_answer.id] = row
            # The count only: the verdicts stay unseen until the answers they
            # are measured against are labelled (gold/README.md).
            print(f"judged {len(rows)}/{len(frozen)}")
        return True

    if not asyncio.run(judge_all()):
        raise SystemExit(
            f"the judge's server at {env.judge_base_url} does not answer, or serves no "
            f"{env.judge_model}: {len(rows)}/{len(frozen)} judged are kept, "
            "run the same command again once it serves it"
        )
    if len(rows) < len(frozen):
        print(f"judged {len(rows)}/{len(frozen)}: run the same command again to continue")
        return
    for frozen_answer in frozen:
        numbers = artefact["questions"][frozen_answer.id]
        numbers["verdict"] = rows[frozen_answer.id]["verdict"]
        if args.ragas:
            numbers["scores"] = rows[frozen_answer.id]["scores"]
    # A verdict's reason can quote the answer, and the answer its excerpts:
    # beside the answers, outside git.
    verdicts_path = answers_path.with_name("verdicts.jsonl")
    verdicts_path.write_bytes(
        "".join(
            json.dumps(
                {key: rows[frozen_answer.id][key] for key in ("id", "verdict", "reason")},
                ensure_ascii=False,
            )
            + "\n"
            for frozen_answer in frozen
        ).encode("utf-8")
    )
    artefact["judged_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    artefact["judge"] = identity | {
        "verdicts": {"path": verdicts_path.as_posix(), "sha256": sha256_of(verdicts_path)},
        "resumed": resumed,
    }
    summarise(artefact)
    print(f"artefact: {write_artefact(artefact)}")
    checkpoint.finish()


def main(argv: list[str] | None = None) -> None:
    from rag.index import DEFAULT_DENSE_MODEL, add_qdrant_argument

    parser = argparse.ArgumentParser(description=__doc__)
    steps = parser.add_subparsers(dest="step", required=True)

    first = steps.add_parser("generate", help="retrieve, answer and freeze every gold question")
    first.add_argument("gold_file", type=Path)
    first.add_argument("--run-id", default=None, help="default: eval-<UTC timestamp>")
    add_qdrant_argument(first)
    first.add_argument(
        "--index-snapshot",
        type=Path,
        default=None,
        metavar="DIR",
        help="the rag.snapshot directory the index was restored from; the run "
        "stops if the index holds other points",
    )
    first.add_argument("--dense-model", default=DEFAULT_DENSE_MODEL)
    first.add_argument("--rerank-model", default=DEFAULT_RERANK_MODEL)
    # The eval-isolation rule (docs/architecture.md), as rag.gold reads it.
    first.add_argument("--ingest-source", choices=["crawl", "live"], default="crawl")
    first.add_argument(
        "--snapshot",
        metavar="run_id",
        default=None,
        help="narrow web retrieval to a single ingest run",
    )

    second = steps.add_parser("judge", help="grade a generated run's frozen answers")
    second.add_argument("--run-id", required=True)
    second.add_argument(
        "--ragas",
        action="store_true",
        help="score RAGAS's four metrics too: on a baseline and at the end of a line of changes",
    )

    for step in (first, second):
        # A served model reports its name but not its weights: the revision and
        # the quantisation are recorded as the operator states them.
        step.add_argument("--revision", default=None, help="the served model's HF revision")
        step.add_argument("--quantisation", default=None, help="e.g. fp16, awq")
        step.add_argument(
            "--max-answers",
            type=int,
            default=None,
            metavar="N",
            help="end this launch after N answers; run again under the same --run-id, "
            "the step goes on from there",
        )

    third = steps.add_parser(
        "label-sheet", help="draw the answers #21 labels and write the sheet to label them on"
    )
    third.add_argument("--run-id", required=True)

    fourth = steps.add_parser(
        "measure-judge", help="the judge's agreement with the labelled answers of its run"
    )
    fourth.add_argument("labels", type=Path)

    fifth = steps.add_parser(
        "report", help="a judged run's scores in English and Chinese against Italian"
    )
    fifth.add_argument("--run-id", required=True)

    args = parser.parse_args(argv)
    if args.step == "label-sheet":
        from rag.calibration import write_label_sheet

        print(f"label sheet: {write_label_sheet(args.run_id)}")
        return
    if args.step == "measure-judge":
        from rag.calibration import measure_judge

        measure_judge(args.labels)
        return
    if args.step == "report":
        from rag.gap import report

        report(args.run_id)
        return
    if args.max_answers is not None and args.max_answers < 1:
        parser.error("--max-answers must be at least 1")
    configure_cli_logging()
    if args.step == "generate":
        generate(args)
    else:
        judge(args)


if __name__ == "__main__":
    main()
