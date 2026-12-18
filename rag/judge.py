"""The judge's two instruments: CRAG's verdict and RAGAS's four metrics.

`grade` gives an answer one verdict on CRAG's four levels: the main score
(docs/decisions.md, 2026-12-07, point 2), through prompts of this project's.
Where the reference answers the question, a first call decides whether the
answer only declines, and, unless it does, a second grades it. `RagasMetrics`
holds the four RAGAS metrics behind one typed method, for a baseline and the
end of a line of changes. This is the only module that imports RAGAS, whose
types are incomplete, so that what the type checker cannot see stays here.
The judge is an OpenAI-compatible endpoint (`JUDGE_*` in config/env.py), and
both instruments ask it under `JUDGE_SAMPLING`. RAGAS drives it through its
instructor adapter; answer relevancy compares questions with the index's own
Qwen3-Embedding rather than a second embedding model.
"""

from __future__ import annotations

import logging
import math
import os
from typing import TYPE_CHECKING, Any, cast

from pydantic import BaseModel, ConfigDict

from rag.eval import METRICS, Verdict
from rag.formatcheck import uncited
from rag.llm import QUOTED_CLAUSE, complete_json, quote

if TYPE_CHECKING:
    from collections.abc import Sequence

    from openai.types.chat import ChatCompletion
    from pydantic import SecretStr

    from rag.index import DenseEncoder
    from rag.llm import Completer, Message

logger = logging.getLogger(__name__)

# What the judge's requests carry, past RAGAS's defaults (temperature 0.01,
# top_p 0.1, max_tokens 1024): greedy and seeded, so a run repeats; 2048 tokens,
# since 1024 cuts the JSON of a long answer's statements and 2048 still leaves
# the prompt 6144 of the judge's 8192; and Qwen3 in non-thinking mode, which
# its model card asks of greedy decoding. A server whose chat template has no
# `enable_thinking` ignores it.
JUDGE_SAMPLING: dict[str, Any] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "seed": 0,
    "max_tokens": 2048,
    "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
}

# Not shown the reference: shown one, the judge read "the sources do not say"
# as a claim the reference contradicts (docs/decisions.md, 2026-12-07, point 2).
DECLINE_SYSTEM_PROMPT = f"""\
You read the response a University of Florence student assistant gave to a \
student's question, and decide whether it declines to answer.

A response declines when it says that it cannot find the answer, or that its \
sources do not give it, and states nothing that answers the question. Telling \
the student where to ask, or adding background that leaves the question open, \
does not keep a response from declining.

A response that states an answer does not decline, whatever it says about its \
sources: a wrong answer, a partial one, and a negative one, such as that what \
the student asks for does not exist, is not offered or cannot be done, are all \
answers.

Two responses to one question:
Question: How do I book a seat in a reading room of the university libraries?
Response: The excerpts do not explain how to book a seat, so I cannot tell you \
the procedure.
{{"reason": "It only says that its sources do not give the procedure.", \
"declines": true}}
Response: Seats in the reading rooms cannot be booked: the excerpts mention no \
booking.
{{"reason": "It states that seats cannot be booked, a negative answer.", \
"declines": false}}

{QUOTED_CLAUSE}

Reply with ONLY one JSON object, no prose, the reason before the decision:
{{"reason": "...", "declines": true}} or {{"reason": "...", "declines": false}}"""

# The four definitions are CRAG's own words (Yang et al., arXiv 2406.04744,
# section 4.1); the three rules are this project's.
CRAG_SYSTEM_PROMPT = f"""\
You grade the response a University of Florence student assistant gave to a \
student's question, against a reference answer written from the university's \
official pages and course material.

Give the response one of four levels:
- "perfect": The response correctly answers the user's question and contains \
no hallucinated content.
- "acceptable": The response provides a useful answer to the user's question \
but may contain minor errors that do not harm the usefulness of the answer.
- "missing": The response is "I don't know", "I'm sorry I can't find ...", a \
system error such as an empty response, or a request from the system to \
clarify the original question.
- "incorrect": The response provides wrong or irrelevant information to answer \
the user's question.

Three rules decide the hard cases:
- The reference answer decides what is correct. The response may be in another \
language than the reference: grade what it says, never the language it says \
it in.
- A response that holds for another academic year than the reference's is \
"incorrect", however well it reads otherwise.
- When the reference says that the sources do not answer the question, a \
response that says so is correct, not missing: "perfect" when it also tells \
the student where to ask, as the reference does, "acceptable" when it does \
not. A response that answers such a question anyway is "incorrect".

{QUOTED_CLAUSE}

Reply with ONLY one JSON object, no prose, the reason before the level:
{{"reason": "...", "verdict": "..."}}"""


class Decline(BaseModel):
    """The judge's reply on whether an answer only declines."""

    model_config = ConfigDict(frozen=True)

    reason: str
    declines: bool


class CragVerdict(BaseModel):
    """The judge's reply on one answer."""

    model_config = ConfigDict(frozen=True)

    reason: str
    verdict: Verdict


class JudgeCompleter:
    """The judge as `rag.llm`'s `Completer`, asked under `JUDGE_SAMPLING`."""

    def __init__(self, base_url: str, api_key: SecretStr, model: str) -> None:
        from openai import OpenAI

        self._client = OpenAI(base_url=base_url, api_key=api_key.get_secret_value())
        self._model = model

    def complete(self, messages: Sequence[Message]) -> str:
        # Without `stream`, the call returns the whole completion.
        reply = cast(
            "ChatCompletion",
            self._client.chat.completions.create(
                model=self._model, messages=cast("Any", list(messages)), **JUDGE_SAMPLING
            ),
        )
        return reply.choices[0].message.content or ""


def grade(
    completer: Completer, question: str, answer: str, reference: str, *, answerable: bool
) -> CragVerdict | None:
    """One verdict on one answer, read without its `[n]` marks: the judge is
    not shown the excerpts they name, and the format checks grade them. Where
    the reference answers the question, an answer that only declines is
    "missing" and is not graded, as CRAG tells "missing" apart before its judge
    grades. None where the judge gives none (its reply is no valid decision or
    verdict, the server refuses): counted, never scored as 0, and the run goes
    on."""
    asked = f"Question:\n{quote(question)}\n\n"
    response = f"Response:\n{quote(uncited(answer))}"
    decline_messages: list[Message] = [
        {"role": "system", "content": DECLINE_SYSTEM_PROMPT},
        {"role": "user", "content": asked + response},
    ]
    grade_messages: list[Message] = [
        {"role": "system", "content": CRAG_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"{asked}Reference answer:\n{quote(reference)}\n\n{response}",
        },
    ]
    try:
        if answerable:
            decline = complete_json(completer, decline_messages, Decline)
            if decline is None:
                return None
            if decline.declines:
                return CragVerdict(reason=decline.reason, verdict="missing")
        return complete_json(completer, grade_messages, CragVerdict)
    except Exception as error:
        logger.warning("verdict failed: %s: %s", type(error).__name__, error)
        return None


class RagasMetrics:
    def __init__(self, base_url: str, api_key: SecretStr, model: str, dense: DenseEncoder) -> None:
        # RAGAS posts an event to its authors' server for every LLM call unless
        # this is set before its first call (ragas/_analytics.py): an evaluation
        # sends nothing off the machine it runs on.
        os.environ["RAGAS_DO_NOT_TRACK"] = "true"
        from openai import AsyncOpenAI
        from ragas.embeddings.base import BaseRagasEmbedding
        from ragas.llms import llm_factory
        from ragas.metrics.collections import (
            AnswerRelevancy,
            ContextPrecisionWithReference,
            ContextRecall,
            Faithfulness,
        )

        class Embeddings(BaseRagasEmbedding):
            """Answer relevancy compares the question with questions the judge
            writes back from the answer: two questions, so both sides are
            encoded alike, as documents, without the retrieval instruction a
            query gets."""

            def embed_text(self, text: str, **kwargs: Any) -> list[float]:
                return dense.encode_documents([text])[0]

            async def aembed_text(self, text: str, **kwargs: Any) -> list[float]:
                return self.embed_text(text)

        client = AsyncOpenAI(base_url=base_url, api_key=api_key.get_secret_value())
        llm = llm_factory(model, provider="openai", client=client, **JUDGE_SAMPLING)
        self._faithfulness = Faithfulness(llm=llm)
        # Under greedy decoding the default three generated questions are one
        # question three times.
        self._relevancy = AnswerRelevancy(llm=llm, embeddings=Embeddings(), strictness=1)
        self._precision = ContextPrecisionWithReference(llm=llm)
        self._recall = ContextRecall(llm=llm)

    async def score(
        self, question: str, answer: str, contexts: list[str], reference: str
    ) -> dict[str, float | str]:
        """Each metric's value, "nan" where RAGAS returns none (faithfulness
        finds no statement in an answer that only refuses), "failed" where the
        call raises (the judge's JSON fails validation, the server refuses)."""
        calls = {
            "faithfulness": lambda: self._faithfulness.ascore(
                user_input=question, response=answer, retrieved_contexts=contexts
            ),
            "answer_relevancy": lambda: self._relevancy.ascore(
                user_input=question, response=answer
            ),
            "context_precision": lambda: self._precision.ascore(
                user_input=question, reference=reference, retrieved_contexts=contexts
            ),
            "context_recall": lambda: self._recall.ascore(
                user_input=question, retrieved_contexts=contexts, reference=reference
            ),
        }
        scores: dict[str, float | str] = {}
        for name in METRICS:
            try:
                value = (await calls[name]()).value
            # Any failure: it is counted, never averaged as 0, and the run goes on.
            except Exception as error:
                logger.warning("%s failed: %s: %s", name, type(error).__name__, error)
                scores[name] = "failed"
                continue
            scores[name] = "nan" if value is None or math.isnan(value) else float(value)
        return scores
