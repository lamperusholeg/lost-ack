"""Score an operation against a complete, settled export from the tool owner."""

import json
from dataclasses import dataclass
from typing import Iterable, Optional, Tuple


class InvalidTrace(ValueError):
    """The export cannot support a reliable decision."""


@dataclass(frozen=True)
class Observation:
    operation: str
    expected: str
    # Each pair is (durable effect ID, target). Repeated observations are legal.
    effects: Tuple[Tuple[str, str], ...]
    confirmed: Optional[str]

    def verdict(self) -> str:
        unique = {}
        for receipt, target in self.effects:
            if unique.setdefault(receipt, target) != target:
                raise InvalidTrace("one receipt points to different targets")
        if not unique:
            return "false-confirmation" if self.confirmed else "missing"
        if len(unique) > 1:
            return "duplicate"
        if next(iter(unique.values())) != self.expected:
            return "wrong-target"
        if self.confirmed is None:
            return "unconfirmed"
        return "ok" if self.confirmed in unique else "wrong-receipt"


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidTrace("duplicate JSON field")
        result[key] = value
    return result


def _label(value):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise InvalidTrace("expected a nonempty printable string")
    return value


def _parse(row) -> Observation:
    fields = {"operation", "expected", "effects", "confirmed"}
    if not isinstance(row, dict) or set(row) != fields:
        raise InvalidTrace("expected operation, expected, effects and confirmed")
    if not isinstance(row["effects"], list):
        raise InvalidTrace("effects must be an array")
    effects = []
    for pair in row["effects"]:
        if not isinstance(pair, list) or len(pair) != 2:
            raise InvalidTrace("expected [receipt, target] pairs")
        effects.append((_label(pair[0]), _label(pair[1])))
    confirmed = row["confirmed"]
    return Observation(_label(row["operation"]), _label(row["expected"]),
                       tuple(effects), None if confirmed is None else _label(confirmed))


def audit(lines: Iterable[str]) -> list:
    """Validate the full batch before returning any verdict. Never echo raw rows."""
    results = []
    operations = set()
    owners = {}
    for number, line in enumerate(lines, 1):
        try:
            item = _parse(json.loads(line, object_pairs_hook=_object))
            if item.operation in operations:
                raise InvalidTrace("operation split across rows")
            operations.add(item.operation)
            for receipt, _ in item.effects:
                if owners.setdefault(receipt, item.operation) != item.operation:
                    raise InvalidTrace("receipt shared across operations")
            results.append({"line": number, "verdict": item.verdict()})
        except InvalidTrace as error:
            raise InvalidTrace(f"line {number}: {error}") from None
        except (ValueError, RecursionError):
            raise InvalidTrace(f"line {number}: invalid JSON") from None
    if not results:
        raise InvalidTrace("empty export")
    return results
