"""
Explicit CLI installer for OMNILANG AI Argos Translate language models.

Run manually during setup or Render build step (never automatically on startup):
    python scripts/install_argos_models.py
    python scripts/install_argos_models.py --pairs en-hi,hi-en,en-ja,ja-en
"""

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings  # noqa: E402
from app.services.model_manager import model_manager  # noqa: E402

PRIORITY_PAIRS = [
    ("en", "hi"),
    ("hi", "en"),
    ("en", "ja"),
    ("ja", "en"),
    ("en", "fr"),
    ("fr", "en"),
    ("en", "de"),
    ("de", "en"),
    ("en", "es"),
    ("es", "en"),
    ("en", "zh"),
    ("zh", "en"),
]


def parse_pairs(raw: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for token in raw.split(","):
        cleaned = token.strip().lower().replace("->", "-")
        if not cleaned or "-" not in cleaned:
            continue
        src, tgt = cleaned.split("-", 1)
        if src and tgt and src != tgt:
            pairs.append((src.strip(), tgt.strip()))
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Install verified Argos Translate language packs."
    )
    parser.add_argument(
        "--pairs",
        type=str,
        default="",
        help="Comma-separated pairs like en-hi,hi-en,en-ja,ja-en (defaults to ARGOS_INSTALL_PAIRS or priority list).",
    )
    parser.add_argument(
        "--all-priority",
        action="store_true",
        help="Install all 6 bidirectional priority language pairs (12 models).",
    )
    args = parser.parse_args()

    settings = get_settings()
    if args.all_priority:
        pairs = PRIORITY_PAIRS
    elif args.pairs.strip():
        pairs = parse_pairs(args.pairs)
    elif settings.ARGOS_INSTALL_PAIRS.strip():
        pairs = parse_pairs(settings.ARGOS_INSTALL_PAIRS)
    else:
        pairs = PRIORITY_PAIRS

    print(f"Installing Argos Translate packages: {[f'{a}->{b}' for a, b in pairs]}")
    result = model_manager.install_pairs(pairs, settings=settings)
    print(json.dumps(result, indent=2))
    return 1 if result["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
