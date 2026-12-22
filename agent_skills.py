"""Load task instructions from packaged Markdown files."""

from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent / "skills"
SKILL_NAMES = frozenset({
    "gmail_workflow", "document_retrieval", "food_bills", "credit_card_bills",
    "response_formatting",
})


def load_skill_content(name: str) -> str:
    if name not in SKILL_NAMES:
        raise ValueError(f"Unknown skill. Available skills: {', '.join(sorted(SKILL_NAMES))}")
    skill_file = SKILL_DIR / name.replace("_", "-") / "SKILL.md"
    if skill_file.is_file():
        content = skill_file.read_text(encoding="utf-8")
        # The loader supplies the instruction body after the skill metadata.
        if content.startswith("---\n"):
            _, separator, body = content[4:].partition("\n---\n")
            if separator:
                return body.lstrip()
        return content
    return (SKILL_DIR / f"{name}.md").read_text(encoding="utf-8")
