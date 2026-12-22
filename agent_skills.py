"""Load task instructions from packaged Markdown files."""

from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent / "skills"
SKILL_NAMES = frozenset({
    "gmail_workflow", "document_retrieval", "food_bills", "credit_card_bills",
})


def load_skill_content(name: str) -> str:
    if name not in SKILL_NAMES:
        raise ValueError(f"Unknown skill. Available skills: {', '.join(sorted(SKILL_NAMES))}")
    return (SKILL_DIR / f"{name}.md").read_text(encoding="utf-8")
