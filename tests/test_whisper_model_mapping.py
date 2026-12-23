"""whisperModel 'small' is deprecated: requests for it (and any unknown value) run as 'base'."""
import json
from pathlib import Path

from src.main import Ctx

ROOT = Path(__file__).resolve().parent.parent


def test_small_maps_to_base():
    c = Ctx({"whisperModel": "small"}, None)
    assert c.wmodel == "base" and c.wmodel_requested == "small" and c.wmodel_mapped


def test_base_and_missing_unchanged():
    for inp in ({}, {"whisperModel": "base"}, {"whisperModel": ""}):
        c = Ctx(inp, None)
        assert c.wmodel == "base" and not c.wmodel_mapped


def test_unknown_model_maps_to_base():
    c = Ctx({"whisperModel": "medium"}, None)
    assert c.wmodel == "base" and c.wmodel_mapped


def test_schema_and_readme_mark_small_deprecated():
    s = json.loads((ROOT / ".actor/input_schema.json").read_text())["properties"]["whisperModel"]
    assert "deprecated" in s["description"]
    assert "deprecated" in (ROOT / "README.md").read_text().split("`whisperModel`", 1)[1][:300]
    assert "$0.006" in (ROOT / "README.md").read_text()
