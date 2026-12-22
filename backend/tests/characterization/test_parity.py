"""El dominio nuevo da lo mismo que el original en todos los casos de referencia."""

import pytest

from tests.characterization import reference
from tests.characterization.cases import CASES
from tests.characterization.new_modules import new_modules


@pytest.mark.parametrize("name", CASES)
def test_domain_matches_original(name: str) -> None:
    assert reference.differences(reference.load(name), CASES[name](new_modules())) == []
