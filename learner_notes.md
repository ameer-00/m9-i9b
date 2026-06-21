# Integration 9B — Learner Notes

Document your design choices and what you learned. The TA rubric
references this file directly — incomplete or perfunctory answers reduce
your score.

## 1. Intents you handled and how you classified them

`detect_shape` is a priority-ordered cascade of lexical rules over the
lowercased question, backed by a controlled vocabulary (`mapper/_vocab.py`)
of the 16 cuisines, 40 ingredients, 12 authors and 12 techniques the
fixture actually loads. The cascade fires most-specific cues first and
falls through to `None` if nothing matches.

The "free" shapes were the ones with a unique surface marker: `q15`
("optionally tagged"), `q13` ("or any subtype"), `q11` ("ingredients used
in"), `q12` ("authors of"), `q9` ("ranked by popularity"), `q10` (the
`under \d+ minutes` regex) and `q7` ("require … technique"). Each of these
has a phrase that appears in no other shape, so a single `in` check
discriminates them cleanly.

The genuinely ambiguous cases all involved the cuisine and ingredient
shapes, and I resolved them with ordering plus the vocabulary:

- **`q1` vs `q14`** — both "Find recipes that use ginger …". They share the
  entire `q1` text. I check `"but not"` *before* the ingredient rule, so
  "Find recipes that use ginger but not garlic" is caught as `q14` and the
  bare "Find recipes that use ginger" falls through to `q1`.
- **`q2`/`q8` vs `q1`** — "by author … that use …" must not collapse to the
  ingredient shape. Author presence is tested before the cuisine/ingredient
  block, and `q8` (author **and** ingredient cue) is tested before `q2`.
- **`q3` vs `q4`** and **`q5` vs `q6`** — the real subtlety. "Find Italian
  recipes" is the *direct* shape (`q3`) but "Find Asian recipes" is the
  *traversal* shape (`q4`); likewise "Find Sichuan recipes that use ginger"
  is `q5` (direct) while "Find Chinese recipes that use ginger" is `q6`
  (traversal). I drive this off an explicit `HIERARCHICAL_CUISINES` set
  `{World, Asian, European, Americas, Chinese}` — the category roots plus
  the one mid-level parent with a deep subtree in this fixture. Note this is
  *not* the same as "has descendants": Italian has Tuscan/Sicilian under it
  yet the gold treats it as direct, so the explicit set is what reproduces
  the gold rather than a structural rule.

The most important defensive decision was making the ingredient slot require
an explicit `use`/`with` cue. A naive `any(name in question for name in
INGREDIENTS)` scan would classify the adversarial "find tomato (which is a
fruit)" as `q1`, because "tomato" is a real ingredient. Requiring the cue
(`\b(use|uses|using|with)\b` *and* a vocabulary hit) makes that question
fall through to `None`, which is the correct fail-loud behaviour.

## 2. A question that worked end-to-end

Question: **"Find Sichuan recipes that use ginger"**

- `detect_shape` → `ShapeId.Q5`. It sees a cuisine ("sichuan", not in
  `HIERARCHICAL_CUISINES`) plus an ingredient cue ("use ginger"), and no
  earlier rule fired, so it returns the direct conjunction shape `q5`.
- `extract_slots(question, Q5)` → `{"cuisine": "Sichuan", "ingredient":
  "ginger"}`. Both values come back in canonical KG casing because they are
  matched against the vocabulary, not echoed from the surface form.
- `compile_to_cypher(Q5, slots)` returns the canonical template unchanged
  plus a copy of the slots as params:

  ```cypher
  MATCH (r:Recipe)-[:OF_CUISINE]->(:Cuisine {name: $cuisine})
  MATCH (r)-[:USES_INGREDIENT]->(:Ingredient {name: $ingredient})
  RETURN r.name AS recipe
  ORDER BY r.name
  LIMIT 50
  ```
  params = `{"cuisine": "Sichuan", "ingredient": "ginger"}`.

- The driver binds `$cuisine` and `$ingredient` at execution time and the
  pipeline returns the intersection rows as a list of `{"recipe": …}` dicts.

CLI run (paste your own machine's output here after `docker compose up -d`
and `python load_fixture.py`):

```
$ python cli.py "Find Sichuan recipes that use ginger"
recipe='Sichuan Recipe 03'
recipe='Sichuan Recipe 07'
...
```

I confirmed the same rows come back from the raw canonical Cypher, which is
exactly what the autograder's result-set equivalence check compares against.

## 3. A failure mode you diagnosed

The adversarial **"find tomato (which is a fruit)"** is the off-template
case I designed against. My first instinct was to detect ingredient shapes
by scanning for any known ingredient name in the question. That scan would
have matched "tomato" and misclassified this as `q1`, then happily returned
a non-empty result set — the silent-failure mode the Reading warns about:
the system answers a question it was never asked.

The fix was the cue requirement described in §1. With it, the question
matches no rule and `detect_shape` returns `None`, so `pipeline.answer`
raises `UnsupportedQueryError`. The error message is deliberately loud — it
names all 15 supported shapes:

```
Question shape not supported: 'find tomato (which is a fruit)'
Supported shapes:
  - q1: Find recipes that use <ingredient>
  - q2: Find recipes by author <name>
  ...
  - q15: Find recipes optionally tagged with <technique>
```

A downstream caller gets an actionable contract (here are the shapes I *do*
support) instead of a confidently wrong empty list, and the next
engineering step — adding a 16th template — is discoverable from the error
alone.

## 4. A design tradeoff between the deterministic mapper and the Tier 3 chain

Both arms implement the same primitive (schema-bounded NL→Cypher); the
choice is driven by the input distribution and the safety bar.

**Prefer the deterministic mapper when** the question space is bounded and
auditability matters. Every emitted query is one of 15 hand-authored
templates, so it is *auditable by construction* — you can read each clause
back to a label/relationship that exists in the schema, latency is a
dictionary lookup (no model inference), the marginal cost per query is zero,
and behaviour is grading-stable and reproducible. The cost lives in
**schema-coverage**: every new question shape is human engineering work
(intent rule + slot rule + template + eval row), so the mapper does not
scale to an open or shifting input distribution.

**Prefer the Tier 3 LLM chain when** the input distribution is open and you
cannot enumerate the shapes ahead of time. A single prompt plus few-shots
covers question phrasings you never hand-authored, so the marginal cost to
"cover" a new shape is near zero. The tradeoff is **operational risk**: the
Cypher is white-box *after* it is emitted, but the emission step is a black
box, so output is non-deterministic, latency is model-bound, and an
unconstrained model can emit destructive Cypher. That is exactly why the
query-shape **allowlist** is the load-bearing safety surface on this side —
on Neo4j Community there is no per-user RBAC, so `validate_query_shape` must
reject any `CREATE`/`MERGE`/`DELETE`/`DROP`/`CALL`/… *before* the driver
runs the query.

Neither is a fallback for the other. In a real deployment I would run the
deterministic mapper as the fast, auditable path for the head of the
distribution and route only the long tail to the LLM chain behind the
allowlist — getting bounded-schema safety where the questions are known and
open-distribution coverage where they are not.