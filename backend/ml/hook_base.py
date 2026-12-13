"""Dependency-free ForecastHook interface and Phase 3 baseline stub."""

from __future__ import annotations

from abc import ABC, abstractmethod


class ForecastHook(ABC):
    """Interface for short-horizon stop CPI forecasting (Phase 4 plugs in LightGBM here)."""

    name: str = "base"

    @abstractmethod
    def predict_stop_cpi(
        self,
        stop_id: str,
        current_cpi: float,
        growth_rate: float,
        horizon_min: int = 15,
    ) -> float: ...


class CurrentTrendForecastHook(ForecastHook):
    """Phase 3 default forecast hook: extrapolates current CPI using recent queue growth trend."""

    name = "current_cpi_trend"

    def predict_stop_cpi(
        self,
        stop_id: str,
        current_cpi: float,
        growth_rate: float,
        horizon_min: int = 15,
    ) -> float:
        projected = current_cpi + max(0.0, growth_rate) * (horizon_min / 1.5) * 1.0
        return round(min(100.0, max(0.0, projected)), 2)
