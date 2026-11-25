"""Per-account rendering of n8n workflow templates stored in workflows/*.json."""
import json
import re
from pathlib import Path

import yaml

API_FIELDS = ("name", "nodes", "connections", "settings")
_PLACEHOLDER = re.compile(r"__[A-Z_]+__")
_INCLUDE = re.compile(r"^// @include (\S+)$", re.MULTILINE)
GOLDEN_FIELDS = ("id", "question", "source_file", "expected_keywords", "answer_marker")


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


def code_placeholder(filename: str) -> str:
    return "__CODE_" + Path(filename).stem.upper().replace("-", "_") + "__"


def _resolve(directory: Path, filename: str) -> str:
    source = (directory / filename).read_text()
    return _INCLUDE.sub(lambda m: _resolve(directory, m.group(1)), source)


def load_code(workflows_dir: Path) -> dict[str, str]:
    """Code-node bodies from workflows/code/*.js, keyed by their placeholder (__CODE_FORMAT_FIX__ ...)."""
    directory = Path(workflows_dir) / "code"
    code = {}
    for path in sorted(directory.glob("*.js")):
        body = _resolve(directory, path.name)
        if _PLACEHOLDER.search(body):
            raise TemplateError(f"{path.name} contains a placeholder; code files must be account-independent")
        code[code_placeholder(path.name)] = body
    return code


def load_golden_set(path: Path) -> list[dict]:
    """The golden questions without the instructor notes (problem, naive/fixed behaviour)."""
    return [{field: q.get(field) for field in GOLDEN_FIELDS} for q in yaml.safe_load(Path(path).read_text())]
