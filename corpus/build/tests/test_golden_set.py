from pathlib import Path

import yaml

from build import FILES

GOLDEN = Path(__file__).resolve().parents[2] / "golden-set.yaml"
FIELDS = {"id", "question", "source_file", "expected_keywords", "answer_marker", "problem", "naive_behaviour", "fixed_behaviour"}


def test_golden_set_shape():
    entries = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    assert [e["id"] for e in entries] == [f"q{i:02d}" for i in range(1, 10)]
    for e in entries:
        assert set(e) == FIELDS, e["id"]
        assert e["source_file"] is None or e["source_file"] in FILES
    unanswerable = [e for e in entries if e["source_file"] is None]
    assert [e["id"] for e in unanswerable] == ["q09"]
    assert unanswerable[0]["expected_keywords"] == [] and unanswerable[0]["answer_marker"] is None
