"""CLI utility to inspect local hardware and export a reproducible hardware profile."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.monitoring.hardware import collect_hardware_profile


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect hardware for LocalMind AI reproducibility.")
    parser.add_argument(
        "--save",
        type=Path,
        default=None,
        help="Optional path to save hardware profile JSON (e.g., research/results/hardware_profile.json).",
    )
    args = parser.parse_args()

    profile = collect_hardware_profile(REPO_ROOT)
    rendered = profile.model_dump_json(indent=2)
    print(rendered)

    if args.save is not None:
        out_path = args.save if args.save.is_absolute() else (REPO_ROOT / args.save)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(f"\nSaved hardware profile to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
