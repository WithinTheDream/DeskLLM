"""Download a SentenceTransformers embedding model once for fully offline local loading."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from sentence_transformers import SentenceTransformer

from app.core.config import Settings


def main() -> int:
    settings = Settings.from_env()
    parser = argparse.ArgumentParser(description="Download local embedding model for offline RAG.")
    parser.add_argument("--model-id", type=str, default=settings.embedding_model_id)
    parser.add_argument("--output-dir", type=Path, default=settings.embedding_model_dir)
    args = parser.parse_args()

    out_dir = args.output_dir if args.output_dir.is_absolute() else (REPO_ROOT / args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Downloading '{args.model_id}' to '{out_dir}' ...")
    model = SentenceTransformer(args.model_id, device="cpu")
    model.save(str(out_dir))
    get_dim = getattr(model, "get_embedding_dimension", model.get_sentence_embedding_dimension)
    dim = int(get_dim())
    print(f"Saved offline embedding model ({dim}-dim) to: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
