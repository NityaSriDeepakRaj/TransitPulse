"""Shared session-scoped pytest fixtures for TransitPulse simulator tests."""

from __future__ import annotations

import pytest

from simulator.config import load_config
from simulator.network import TransitNetwork


@pytest.fixture(scope="session")
def cfg_and_net():
    cfg = load_config()
    net = TransitNetwork.from_cleaned_csv(cfg)
    return cfg, net
