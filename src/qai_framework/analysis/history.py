"""Run-history storage: a JSON object mapping test name to a list of run records."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from qai_framework.core.exceptions import HistoryError
from qai_framework.core.models import TestRunRecord

History = dict[str, list[TestRunRecord]]


class HistoryStore:
    """Reads and appends to a run-history JSON file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> History:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise HistoryError(f"{self.path} is not valid JSON: {exc}") from exc
        if not isinstance(raw, dict):
            raise HistoryError(f"{self.path} must contain a JSON object keyed by test name")
        try:
            return {
                name: [TestRunRecord.model_validate({"test_name": name, **r}) for r in runs]
                for name, runs in raw.items()
            }
        except (ValidationError, TypeError) as exc:
            raise HistoryError(f"{self.path} has an invalid run record: {exc}") from exc

    def save(self, history: History) -> None:
        data = {
            name: [r.model_dump(mode="json", exclude={"test_name"}) for r in runs]
            for name, runs in sorted(history.items())
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file and rename, so an interrupted run never leaves half a file.
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".qai-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def append(self, records: Iterable[TestRunRecord]) -> History:
        history = self.load()
        for record in records:
            history.setdefault(record.test_name, []).append(record)
        self.save(history)
        return history
