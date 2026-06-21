"""Command-line entry point: python cli.py "Find Italian recipes"

Connects to Neo4j (env vars or local docker-compose defaults), routes the
question through the pipeline, and pretty-prints the top results. Exit 0
on success, 1 if the pipeline raises UnsupportedQueryError, 2 on any
other error.
"""

from __future__ import annotations

import os
import sys

from neo4j import GraphDatabase

from mapper import UnsupportedQueryError
from pipeline import answer


NEO4J_URI = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.environ.get("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.environ.get("NEO4J_PASSWORD", "testtest")


def main(argv: list[str]) -> int:
    """Parse argv, route the question, pretty-print rows.

    Required behaviour:
      - Read the question from argv[1]; print a usage hint and exit 2
        if missing.
      - Open a Neo4j driver, route through pipeline.answer.
      - Print each row on its own line; if rows is empty, print
        "(no results)".
      - Catch UnsupportedQueryError and print its message to stderr
        with exit code 1.
    """
    # TODO (CLI):
    # 1. Parse argv to extract the question text. Print usage if missing.
    # 2. Build a Neo4j driver from the env vars above.
    # 3. Call answer(driver, question); pretty-print the rows.
    # 4. Handle UnsupportedQueryError → stderr message + exit 1.
    # 5. Close the driver in a finally block.
      # 1. Parse argv -> question; usage error -> exit 2.
    if len(argv) < 2 or not argv[1].strip():
        print('usage: python cli.py "<question>"', file=sys.stderr)
        return 2
    question = argv[1]
 
    # 2. Build a Neo4j driver from the env-var defaults above.
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    try:
        # 3. Route through the pipeline and pretty-print each row.
        rows = answer(driver, question)
        if not rows:
            print("(no results)")
        else:
            for row in rows:
                print("  ".join(f"{k}={v!r}" for k, v in row.items()))
        return 0
    # 4. Off-template -> message to stderr, exit 1; anything else -> exit 2.
    except UnsupportedQueryError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 2
    # 5. Always close the driver.
    finally:
        driver.close()
 

if __name__ == "__main__":
    sys.exit(main(sys.argv))
