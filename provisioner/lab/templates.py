"""Per-account rendering of n8n workflow templates stored in workflows/*.json."""
import json
import re
from pathlib import Path

API_FIELDS = ("name", "nodes", "connections", "settings")
_PLACEHOLDER = re.compile(r"__[A-Z_]+__")


class TemplateError(RuntimeError):
    pass


def load_templates(directory: Path) -> list[tuple[str, str]]:
    return [(path.name, path.read_text()) for path in sorted(Path(directory).glob("*.json"))]


def render(template: str, values: dict[str, str]) -> dict:
    for placeholder, value in values.items():
        template = template.replace(placeholder, json.dumps(value)[1:-1])
    leftover = sorted(set(_PLACEHOLDER.findall(template)))
    if leftover:
        raise TemplateError(f"Unreplaced placeholders: {', '.join(leftover)}")
    workflow = json.loads(template)
    return {field: workflow[field] for field in API_FIELDS if field in workflow}
