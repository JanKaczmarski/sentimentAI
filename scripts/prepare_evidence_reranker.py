"""Explicitly download and verify FEAT-033's pinned model before offline serving."""

import argparse
from pathlib import Path

from huggingface_hub import snapshot_download

from sentiment_system.adapters.outbound.reranking import MODEL_FILES, MODEL_NAME, MODEL_REVISION, verify_model_files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New/existing model directory inside an existing parent")
    args = parser.parse_args()
    if not args.directory.parent.is_dir():
        parser.error("model directory parent must already exist")
    snapshot_download(
        MODEL_NAME, revision=MODEL_REVISION, allow_patterns=list(MODEL_FILES), local_dir=str(args.directory)
    )
    verify_model_files(args.directory)
    print(f"Verified {MODEL_NAME}@{MODEL_REVISION}; set EVIDENCE_RERANKER_PATH={args.directory.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
