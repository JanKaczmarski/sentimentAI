"""Print a source-linked context review packet without making any provider calls."""

import argparse
import json
import os

from sentiment_system.adapters.outbound.persistence.postgres import (
    PostgresContextRepository,
    PostgresDatabase,
    PostgresDocumentRepository,
)
from sentiment_system.application.use_cases.review_chunk_context import review_packet


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_id")
    parser.add_argument("--reviewer", default="")
    parser.add_argument("--finding", default="")
    parser.add_argument("--unsupported-claim", action="append", default=[])
    args = parser.parse_args()
    database = PostgresDatabase(os.environ["DATABASE_URL"])
    artifact = PostgresContextRepository(database).get(args.artifact_id)
    if artifact is None:
        parser.error("context artifact was not found")
    document = PostgresDocumentRepository(database).get(artifact.document_id)
    if document is None:
        parser.error("source document was not found")
    if document.published_at.isoformat() >= "2024-08-28":
        parser.error("context review is restricted to development publications before 2024-08-28")
    print(
        json.dumps(
            review_packet(
                artifact,
                document,
                reviewer=args.reviewer,
                unsupported_claims=tuple(args.unsupported_claim),
                findings=args.finding,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
