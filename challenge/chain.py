"""GraphCypherQAChain-style helper for the live-LLM Tier 3 path.

Triple-stated Tier 3 scoring methodology (verbatim in
integration-task-spec.md, the published Integration Guide Tier 3
section, and this docstring):

- The 15 canonical eval questions in data/eval_questions.jsonl are scored by
  exact-result-set equivalence against the deterministic mapper's output on
  the same fixture graph (the deterministic mapper is the gold).
- A Tier 3 answer is correct iff the executed Cypher returns exactly the
  same set of result rows as the deterministic mapper for that question;
  row order matters only for the two ranked questions (#9, #12) where
  ORDER BY is in the canonical shape.
- A Tier 3 answer that raises UnsupportedCypherError (allowlist rejection)
  counts as incorrect for that question but is
  REPORTED SEPARATELY in the autograder summary so learners can distinguish
  "LLM emitted unsafe Cypher" from "LLM emitted safe-but-wrong Cypher".
- Aggregation: report per-question correctness plus an overall accuracy
  (correct / 15). No partial credit on rows.
"""

from __future__ import annotations

from typing import Any

from .allowlist import UnsupportedCypherError, validate_query_shape
from .few_shots import EXAMPLE_PAIRS, SCHEMA_PREAMBLE


# Graceful import — langchain_neo4j is optional (not installed in CI).
# When unavailable, set the symbol to None and let callers decide whether
# to skip with a clear reason or use a fake.
try:
    from langchain_neo4j import GraphCypherQAChain  # type: ignore
    LANGCHAIN_AVAILABLE = True
except ImportError:
    GraphCypherQAChain = None  # type: ignore
    LANGCHAIN_AVAILABLE = False


def build_prompt(question: str) -> str:
    """Compose the LLM prompt: schema preamble + few-shots + question.

    Course-helper stub. The exact prompt format is up to you, but at
    minimum:
      - Start with SCHEMA_PREAMBLE.
      - Append each EXAMPLE_PAIRS entry as "Q: ...\\nCypher: ...".
      - End with "Q: {question}\\nCypher:" so the LLM continues with Cypher.
    """
    # TODO: assemble the prompt string from SCHEMA_PREAMBLE + EXAMPLE_PAIRS + question.
    import json
    blocks = [SCHEMA_PREAMBLE, ""]
    for pair in EXAMPLE_PAIRS:
        blocks.append(f"Q: {pair['q']}")
        blocks.append(f"Cypher: {pair['cypher']}")
        blocks.append(f"Params: {json.dumps(pair['params'])}")
        blocks.append("")
    blocks.append(f"Q: {question}")
    blocks.append("Cypher:")
    return "\n".join(blocks)


def run_chain(driver, llm_client, question: str) -> dict[str, Any]:
    """Run one question through the chain end-to-end.

    Returns a dict with keys:
      - "question": the input question
      - "cypher":   the LLM-emitted Cypher string (or None if the LLM
                    refused / returned empty)
      - "params":   the params dict the LLM emitted (or {} if none)
      - "rows":     list of result rows from session.run (or [] if
                    the allowlist rejected the Cypher)
      - "rejected": True iff the allowlist raised; False otherwise
      - "rejection_reason": the UnsupportedCypherError message, or None

    Required behaviour:
      1. Build the prompt via build_prompt(question).
      2. Invoke the LLM (llm_client.invoke(prompt) — LangChain Runnable
         convention).
      3. Parse the LLM response to extract a Cypher string and a params
         dict. (The few-shot format is "Cypher: ...\\nParams: {...}".)
      4. Call validate_query_shape(cypher). Catch UnsupportedCypherError
         and return a dict with rejected=True.
      5. If validation passed, run the Cypher via session.run(cypher,
         **params) and return the rows.
    """
    # TODO: orchestrate prompt → LLM → parse → allowlist → execute.
    import json

    result = {
        "question": question,
        "cypher": None,
        "params": {},
        "rows": [],
        "rejected": False,
        "rejection_reason": None,
    }

    # 1-2. Build prompt, invoke the LLM (Runnable convention).
    prompt = build_prompt(question)
    raw = llm_client.invoke(prompt)
    text = raw if isinstance(raw, str) else getattr(raw, "content", str(raw))

    # 3. Parse "Cypher: ...\nParams: {...}" into (cypher, params).
    if "Params:" in text:
        cypher_part, params_part = text.split("Params:", 1)
    else:
        cypher_part, params_part = text, "{}"
    cypher_part = cypher_part.strip()
    if cypher_part.lower().startswith("cypher:"):
        cypher_part = cypher_part[len("cypher:"):]
    cypher = cypher_part.strip()
    params_part = params_part.strip()
    try:
        params = json.loads(params_part) if params_part else {}
    except json.JSONDecodeError:
        params = {}
    if not isinstance(params, dict):
        params = {}
    result["cypher"] = cypher
    result["params"] = params

    # 4. Validate BEFORE executing — reject destructive Cypher fail-loud.
    try:
        validate_query_shape(cypher)
    except UnsupportedCypherError as exc:
        result["rejected"] = True
        result["rejection_reason"] = str(exc)
        return result

    # 5. Validation passed — run the read-only Cypher and collect rows.
    with driver.session() as session:
        result["rows"] = [row.data() for row in session.run(cypher, **params)]
    return result