"""Slot extraction — fill the named slots a shape's Cypher template needs.

Each shape in `shapes.CANONICAL_CYPHER` carries `$param` placeholders.
Your `extract_slots(question, shape)` returns a dict whose keys are the
parameter names the template expects, e.g.:

  ShapeId.Q1 → {"ingredient": "ginger"}
  ShapeId.Q5 → {"cuisine": "Sichuan", "ingredient": "ginger"}
  ShapeId.Q9 → {"cuisine": "Italian"}
  ShapeId.Q10 → {"max_minutes": 30}
  ShapeId.Q14 → {"ingredient": "ginger", "exclude_ingredient": "garlic"}

See `data/eval_questions.jsonl` for the gold (question_text, shape, slots)
triples used by the autograder.
"""

from .shapes import ShapeId


def extract_slots(question: str, shape: ShapeId) -> dict:
    """Extract slot values for the given shape from the question text.

    Suggested approach:
      - spaCy NER for PERSON entities (q2, q8 author slot).
      - A short hand-authored vocabulary list of the cuisines and
        ingredients in the recipe KG — string-match the question against
        it case-insensitively. The lists are small (16 cuisines, 40
        ingredients) so a literal-match approach is fine.
      - For q10: a regex like `under (\\d+)\\s*minutes` to pull the
        integer threshold.
      - For q14: split the question on "but not" / "without" to get the
        positive and negative ingredient slots.

    Return a dict whose keys EXACTLY match the `$param` names in
    shapes.CANONICAL_CYPHER[shape]. Returning a slot dict missing a
    required parameter will surface as a Neo4j ParameterMissing error
    at query time — that is fail-loud and desired.

    Values must be the canonical form the KG uses (e.g., 'Italian' not
    'italian'; 'ginger' not 'Ginger'). Match against the schema vocabulary
    rather than echoing the surface form of the question.
    """
    import re

    # Canonical KG vocabulary (mirrors data/_build_fixture.py).
    CUISINES = [
        "World", "Asian", "European", "Americas", "Chinese", "Japanese",
        "Indian", "Thai", "Sichuan", "Italian", "French", "Spanish",
        "Tuscan", "Sicilian", "Mexican", "NorthAmerican",
    ]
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
        # Whole-word, longest-first so the value comes back in canonical form.
        for term in sorted(vocab, key=len, reverse=True):
            if re.search(r"\b" + re.escape(term.lower()) + r"\b", text_lower):
                return term
        return None

    def extract_author(text):
        # Prefer a known KG author; fall back to spaCy PERSON NER (lazy import
        # so a missing model never breaks anything).
        known = find_vocab(text.lower(), AUTHORS)
        if known is not None:
            return known
        try:
            import spacy
            nlp = spacy.load("en_core_web_sm")
            for ent in nlp(text).ents:
                if ent.label_ == "PERSON":
                    return ent.text
        except Exception:
            pass
        return None

    # 1-3. Per shape, fill the $param names its template expects.
    ql = question.lower()

    if shape in (ShapeId.Q1, ShapeId.Q13):
        return {"ingredient": find_vocab(ql, INGREDIENTS)}
    if shape == ShapeId.Q2:
        return {"author": extract_author(question)}
    if shape in (ShapeId.Q3, ShapeId.Q4, ShapeId.Q9, ShapeId.Q11, ShapeId.Q12):
        return {"cuisine": find_vocab(ql, CUISINES)}
    if shape in (ShapeId.Q5, ShapeId.Q6):
        return {
            "cuisine": find_vocab(ql, CUISINES),
            "ingredient": find_vocab(ql, INGREDIENTS),
        }
    if shape in (ShapeId.Q7, ShapeId.Q15):
        return {"technique": find_vocab(ql, TECHNIQUES)}
    if shape == ShapeId.Q8:
        return {
            "author": extract_author(question),
            "ingredient": find_vocab(ql, INGREDIENTS),
        }
    if shape == ShapeId.Q10:
        m = re.search(r"under\s+(\d+)\s*minutes", ql)
        return {"max_minutes": int(m.group(1)) if m else None}
    if shape == ShapeId.Q14:
        parts = re.split(r"\bbut not\b|\bwithout\b", ql, maxsplit=1)
        positive = parts[0]
        negative = parts[1] if len(parts) > 1 else ""
        return {
            "ingredient": find_vocab(positive, INGREDIENTS),
            "exclude_ingredient": find_vocab(negative, INGREDIENTS),
        }
    return {}