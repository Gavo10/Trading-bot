"""El comparador detecta diferencias reales y acepta solo el margen documentado."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from tests.characterization.reference import differences, load, normalize, save


@dataclass
class Point:
    price: float
    tags: tuple[str, ...]


def test_normalize_handles_dataclasses_and_numpy() -> None:
    value = {1: Point(1 / 3, ("a",)), "array": np.array([1, 2]), "flag": np.bool_(True), "zero": -0.0}

    assert normalize(value) == {
        "1": {"price": 0.333333333333, "tags": ["a"]},
        "array": [1, 2],
        "flag": True,
        "zero": 0.0,
    }
    assert str(normalize(-0.0)) == "0.0"


def test_normalize_rejects_unknown_types() -> None:
    with pytest.raises(TypeError, match="set"):
        normalize({1, 2})


def test_not_a_number_cannot_be_saved(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="JSON"):
        save("nan", {"value": float("nan")}, tmp_path)


def test_saved_reference_loads_equal(tmp_path: Path) -> None:
    payload: dict[str, Any] = {"ñ": {"a": [1, 2.5]}, "list": [None, True], "empty": {}, "text": "x"}

    save("case", payload, tmp_path)

    assert load("case", tmp_path) == payload


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        (2650.0, 2650.001),
        (1, 1.0),
        (1, True),
        (None, 0.0),
        ("a", "b"),
        ([1, 2], [1]),
        ({"a": 1}, {"a": 1, "b": 2}),
        ({"a": 1}, {}),
        ({"a": [{"b": 1}]}, {"a": [{"b": 2}]}),
    ],
)
def test_differences_are_reported(expected: Any, actual: Any) -> None:
    assert len(differences(expected, actual)) == 1


def test_rounding_noise_is_accepted() -> None:
    assert differences({"a": [2650.123456789012]}, {"a": (2650.1234567891,)}) == []


def test_difference_includes_its_path() -> None:
    assert differences({"a": [1, {"b": 2}]}, {"a": [1, {"b": 3}]}) == ["$.a[1].b: 3 en vez de 2"]
