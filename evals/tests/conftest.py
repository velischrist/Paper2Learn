"""All automated eval tests are free and use a temporary budget ledger."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals import adapter
from evals.common import load_dataset


@pytest.fixture(autouse=True)
def no_paid_calls(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPER2LEARN_DATA_DIR", str(tmp_path / "ledger"))
    monkeypatch.setenv("PAPER2LEARN_API_BUDGET_USD", "5")
    def forbidden(*args, **kwargs):
        raise AssertionError("Tests must not make paid calls or fetch provider prices.")
    monkeypatch.setattr(adapter.models, "build_model", forbidden)
    monkeypatch.setattr(adapter.budget, "model_prices", forbidden)


@pytest.fixture
def case():
    return load_dataset(Path(__file__).resolve().parents[1] / "datasets/demo.json", demo=True).cases[0]
