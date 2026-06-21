"""Intent classifier — map NL question to a canonical ShapeId.

This file is your responsibility. Read the 15 supported shapes in
`shapes.ShapeId` and `shapes.CANONICAL_CYPHER`, then implement
`detect_shape` so that each of the 15 canonical eval questions in
`data/eval_questions.jsonl` is classified to the gold shape, and
adversarial / off-template questions return None.

The deterministic mapper is the production-discipline arm of M9B; a
classifier that returns the wrong shape on a supported question is a
real bug, and a classifier that returns a confident answer on an
off-template question is the silent-failure mode the Reading warns
against. Prefer None over a false positive.
"""

from .shapes import ShapeId


def detect_shape(question: str) -> ShapeId | None:
    """Classify the question into one of the 15 ShapeId values, or None.

    Suggested approach: a small set of keyword / regex rules over the
    question text that match the shape vocabulary used by the recipe
    KG. Look for cues such as:
      - "by author <name>", "by <Name>"   → author shapes
      - "<cuisine name>"                  → cuisine shapes
      - "use <ingredient>", "with <ingredient>" → ingredient shapes
      - "but not <ingredient>"            → q14 (negation)
      - "ranked by popularity" / "most popular" → q9
      - "under <N> minutes"               → q10
      - "ingredients used in"             → q11 (inverse)
      - "authors of"                      → q12
      - "or any subtype" / "or any kind"  → q13
      - "optionally tagged"               → q15
      - "require <technique>"             → q7

    For cuisines and ingredients, you can use the schema label vocabulary
    (Cuisine.name values, Ingredient.name values) to disambiguate which
    slot type the question is naming. A spaCy NER pass on PERSON entities
    helps for q2 / q8.

    Returns None when no rule fires — the orchestrator raises
    UnsupportedQueryError in that case, which is the correct behaviour
    for an out-of-scope question.
    """
    import re

    # Controlled vocabulary, mirroring data/_build_fixture.py (the names the
    # fixture actually loads). Cuisines/ingredients/authors/techniques are
    # used to disambiguate which slot type the question is naming.
    CUISINES = [
        "World", "Asian", "European", "Americas", "Chinese", "Japanese",
        "Indian", "Thai", "Sichuan", "Italian", "French", "Spanish",
        "Tuscan", "Sicilian", "Mexican", "NorthAmerican",
    ]
    # Cuisines whose "Find <X> recipes" intent means the WHOLE subtree, so
    # the gold routes them through the [:SUBCLASS_OF*0..] shapes (q4/q6)
    # rather than the direct-match shapes (q3/q5). These are the category
    # roots plus the one mid-level parent with a deep subtree (Chinese).
    HIERARCHICAL_CUISINES = {"World", "Asian", "European", "Americas", "Chinese"}
    INGREDIENTS = [
        "ginger", "garlic", "basil", "orange", "turkey", "sage", "salt",
        "pepper", "peppercorn", "szechuan peppercorn", "chili", "tomato",
        "onion", "scallion", "soy sauce", "rice", "rice noodles",
        "wheat noodles", "egg", "chicken", "beef", "pork", "tofu", "shrimp",
        "fish", "lemon", "lime", "cilantro", "parsley", "thyme", "rosemary",
        "oregano", "flour", "butter", "cheese", "cream", "milk", "olive oil",
        "sesame oil", "vinegar",
    ]
    AUTHORS = [
        "Maria Rossi", "Giovanni Ferri", "Chen Wei", "Li Mei", "Hiro Tanaka",
        "Priya Sharma", "Somchai Phan", "Pierre Dubois", "Carmen Lopez",
        "Diego Hernandez", "Basil Roy", "Sage Lindholm",
    ]
    TECHNIQUES = [
        "wok", "braise", "saute", "roast", "grill", "steam",
        "fry", "bake", "boil", "simmer", "smoke", "poach",
    ]

    def find_vocab(text_lower, vocab):
        # Whole-word match, longest term first so "peppercorn" wins over
        # "pepper" and "szechuan peppercorn" wins over "peppercorn".
        for term in sorted(vocab, key=len, reverse=True):
            if re.search(r"\b" + re.escape(term.lower()) + r"\b", text_lower):
                return term
        return None

    # 1. Lowercase the question for pattern matching.
    q = question.lower()

    # An ingredient is only a slot when introduced by an explicit cue
    # ("use/uses/using/with"). A bare ingredient name (the adversarial
    # "find tomato (which is a fruit)") is off-template and must return None.
    has_ingredient = (
        re.search(r"\b(use|uses|using|with)\b", q) is not None
        and find_vocab(q, INGREDIENTS) is not None
    )
    has_author = ("by author" in q) or (find_vocab(q, AUTHORS) is not None)
    cuisine = find_vocab(q, CUISINES)

    # 2. Apply rules in priority order — most-specific cues first.
    if "optionally tagged" in q:                       # q15
        return ShapeId.Q15
    if "or any subtype" in q or "or any kind" in q:    # q13
        return ShapeId.Q13
    if "but not" in q:                                 # q14 (negation)
        return ShapeId.Q14
    if "ingredients used in" in q:                     # q11 (inverse)
        return ShapeId.Q11
    if "authors of" in q or "author of" in q:          # q12
        return ShapeId.Q12
    if "ranked by popularity" in q or "most popular" in q:  # q9
        return ShapeId.Q9
    if re.search(r"under\s+\d+\s*minutes", q):         # q10
        return ShapeId.Q10
    if ("require" in q or "requires" in q) and find_vocab(q, TECHNIQUES):  # q7
        return ShapeId.Q7
    if has_author and has_ingredient:                  # q8
        return ShapeId.Q8
    if has_author:                                     # q2
        return ShapeId.Q2
    if cuisine and has_ingredient:                     # q5 / q6
        return ShapeId.Q6 if cuisine in HIERARCHICAL_CUISINES else ShapeId.Q5
    if has_ingredient:                                 # q1
        return ShapeId.Q1
    if cuisine:                                         # q3 / q4
        return ShapeId.Q4 if cuisine in HIERARCHICAL_CUISINES else ShapeId.Q3

    # 3. Nothing matched — off-template. Prefer None over a false positive.
    return None