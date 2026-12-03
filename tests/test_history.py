from __future__ import annotations

import json
from pathlib import Path

import pytest

from qai_framework.analysis.history import HistoryStore
from qai_framework.core.exceptions import HistoryError
from qai_framework.core.models import TestOutcome

from .conftest import runs


def test_missing_file_is_an_empty_history(tmp_path: Path) -> None:
    assert HistoryStore(tmp_path / "none.json").load() == {}


def test_append_accumulates_runs_per_test_and_round_trips(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "h.json")
    store.append(runs("PF", name="a"))
    store.append(runs("P", name="a") + runs("E", name="b"))

    loaded = store.load()
    assert {k: [r.outcome for r in v] for k, v in loaded.items()} == {
        "a": [TestOutcome.PASSED, TestOutcome.FAILED, TestOutcome.PASSED],
        "b": [TestOutcome.ERROR],
    }
    assert loaded["a"][1].error_message == "AssertionError: assert 'pending' == 'refunded'"
    assert loaded["a"][0].timestamp.tzinfo is not None


def test_file_is_keyed_by_test_name_without_repeating_it(tmp_path: Path) -> None:
    store = HistoryStore(tmp_path / "h.json")
    store.append(runs("P", name="a"))

    raw = json.loads(store.path.read_text())
    assert list(raw) == ["a"]
    assert "test_name" not in raw["a"][0]


def test_no_temp_files_are_left_behind(tmp_path: Path) -> None:
    HistoryStore(tmp_path / "h.json").append(runs("PP", name="a"))

    assert [p.name for p in tmp_path.iterdir()] == ["h.json"]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{not json", "not valid JSON"),
        ("[1, 2]", "JSON object"),
        ('{"a": [{"outcome": "exploded", "duration_ms": 1}]}', "invalid run record"),
        ('{"a": [{"outcome": "passed", "duration_ms": -5}]}', "invalid run record"),
    ],
)
def test_corrupt_files_raise_history_error(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "h.json"
    path.write_text(content)

    with pytest.raises(HistoryError, match=message):
        HistoryStore(path).load()
