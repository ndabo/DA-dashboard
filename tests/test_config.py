"""Smoke tests for the Phase 0 scaffold: config imports and stays consistent."""
from __future__ import annotations

import config
from core.metrics import building_load


def test_load_factor_is_spec_value():
    assert config.BUILDING_LOAD_FACTOR == 0.75


def test_building_load_applies_factor():
    assert building_load(10) == 7.5


def test_default_zone_is_in_zone_list():
    assert config.DEFAULT_ZONE in config.PJM_ZONES


def test_zones_are_unique():
    assert len(config.PJM_ZONES) == len(set(config.PJM_ZONES))


def test_defaults_present():
    for k in ("lmp_strike", "esa_strike", "lcoe_strike", "prime_power"):
        assert k in config.DEFAULTS
