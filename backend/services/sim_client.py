"""Client interface for communicating with the simulator service (port 8100)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import httpx


class SimulatorClient(ABC):
    """Abstract client so tests can swap in NullSimulatorClient."""

    @abstractmethod
    async def status(self) -> dict[str, Any]: ...

    @abstractmethod
    async def start(self, scenario_name: str, speed_factor: float, seed: int | None = None) -> dict[str, Any]: ...

    @abstractmethod
    async def stop(self) -> dict[str, Any]: ...

    @abstractmethod
    async def set_speed(self, speed_factor: float) -> dict[str, Any]: ...

    @abstractmethod
    async def trigger_fair(self) -> dict[str, Any]: ...

    @abstractmethod
    async def apply_actions(self, actions: list[dict[str, Any]]) -> dict[str, Any]: ...

    @abstractmethod
    async def submit_queue_request(self, req: dict[str, Any]) -> None: ...

    @abstractmethod
    async def cancel_queue_request(self, request_id: str) -> None: ...


class NullSimulatorClient(SimulatorClient):
    """No-op simulator client for fast backend unit tests."""

    def __init__(self) -> None:
        self.running = False
        self.paused = False
        self.scenario_name: str | None = None
        self.speed_factor = 60.0
        self.fair_triggered = False
        self.applied_actions: list[dict[str, Any]] = []
        self.submitted_requests: list[dict[str, Any]] = []
        self.cancelled_requests: list[str] = []

    async def status(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "paused": self.paused,
            "scenario_name": self.scenario_name,
            "speed_factor": self.speed_factor,
            "sim_time_sec": None,
            "sim_ts": None,
            "fair_triggered": self.fair_triggered,
            "connected": True,
        }

    async def start(self, scenario_name: str, speed_factor: float, seed: int | None = None) -> dict[str, Any]:
        self.running = True
        self.paused = False
        self.scenario_name = scenario_name
        self.speed_factor = speed_factor
        return await self.status()

    async def stop(self) -> dict[str, Any]:
        self.running = False
        self.paused = False
        self.fair_triggered = False
        return await self.status()

    async def set_speed(self, speed_factor: float) -> dict[str, Any]:
        self.speed_factor = speed_factor
        return await self.status()

    async def trigger_fair(self) -> dict[str, Any]:
        self.fair_triggered = True
        return await self.status()

    async def apply_actions(self, actions: list[dict[str, Any]]) -> dict[str, Any]:
        self.applied_actions.extend(actions)
        return {"applied": len(actions)}

    async def submit_queue_request(self, req: dict[str, Any]) -> None:
        self.submitted_requests.append(req)

    async def cancel_queue_request(self, request_id: str) -> None:
        self.cancelled_requests.append(request_id)


class HttpSimulatorClient(SimulatorClient):
    """Async HTTP client calling the standalone simulator service on port 8100."""

    def __init__(self, base_url: str, timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def _request(self, method: str, path: str, json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.request(method, f"{self.base_url}{path}", json=json_body)
                resp.raise_for_status()
                return resp.json()
        except Exception:
            return {
                "running": False,
                "paused": False,
                "scenario_name": None,
                "speed_factor": 60.0,
                "sim_time_sec": None,
                "sim_ts": None,
                "fair_triggered": False,
                "connected": False,
            }

    async def status(self) -> dict[str, Any]:
        data = await self._request("GET", "/control/status")
        data.setdefault("connected", True)
        return data

    async def start(self, scenario_name: str, speed_factor: float, seed: int | None = None) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/control/start",
            {"scenario_name": scenario_name, "speed_factor": speed_factor, "seed": seed},
        )

    async def stop(self) -> dict[str, Any]:
        return await self._request("POST", "/control/stop")

    async def set_speed(self, speed_factor: float) -> dict[str, Any]:
        return await self._request("POST", "/control/speed", {"speed_factor": speed_factor})

    async def trigger_fair(self) -> dict[str, Any]:
        return await self._request("POST", "/control/trigger-fair")

    async def apply_actions(self, actions: list[dict[str, Any]]) -> dict[str, Any]:
        return await self._request("POST", "/control/apply-actions", {"actions": actions})

    async def submit_queue_request(self, req: dict[str, Any]) -> None:
        await self._request("POST", "/control/queue-requests", req)

    async def cancel_queue_request(self, request_id: str) -> None:
        await self._request("DELETE", f"/control/queue-requests/{request_id}")
