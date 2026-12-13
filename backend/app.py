"""FastAPI application entrypoint for TransitPulse backend (port 8000)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware

from backend.auth import extract_ws_principal
from backend.config import Settings, load_settings
from backend.db import Database, seed_in_memory_demo
from backend.ml.forecaster import LightGBMForecastHook
from backend.routers import admin, auth, driver, ingest, network, user
from backend.services.cpi import run_cpi_update_cycle
from backend.services.recommender import CurrentTrendForecastHook, ForecastHook, run_recommender_cycle
from backend.services.reconciliation import run_reconciliation_cycle
from backend.services.sim_client import HttpSimulatorClient, SimulatorClient
from backend.state import RuntimeState
from backend.ws import WebSocketManager

logger = logging.getLogger(__name__)


async def _periodic_loop(app: FastAPI) -> None:
    interval = max(2, app.state.settings.cpi_interval_sec)
    while True:
        try:
            await asyncio.sleep(interval)
            state: RuntimeState = app.state.state
            db: Database = app.state.db
            ws: WebSocketManager = app.state.ws
            hook: ForecastHook = app.state.forecast_hook
            await run_cpi_update_cycle(
                state,
                db,
                ws,
                db_interval_sec=app.state.settings.db_snapshot_interval_sec,
                db_cpi_threshold=app.state.settings.db_snapshot_cpi_threshold,
            )
            await run_reconciliation_cycle(state, db, ws)
            await run_recommender_cycle(state, db, ws, forecast_hook=hook)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Error in periodic CPI/recommender loop")


def create_app(
    settings: Settings | None = None,
    db: Database | None = None,
    state: RuntimeState | None = None,
    sim_client: SimulatorClient | None = None,
    forecast_hook: ForecastHook | None = None,
    enable_background_tasks: bool = True,
    load_csv_if_no_db: bool = True,
) -> FastAPI:
    cfg = settings or load_settings()
    database = db if db is not None else Database(cfg.database_url)
    runtime_state = state if state is not None else RuntimeState(cfg.constants)
    simulator_client = sim_client if sim_client is not None else HttpSimulatorClient(cfg.simulator_url)
    ws_manager = WebSocketManager()
    hook = forecast_hook or LightGBMForecastHook()

    @asynccontextmanager
    async def lifespan(app_inst: FastAPI):
        if database.database_url and database.pool is None:
            database.open()
        loaded_from_db = False
        if database.pool is not None:
            try:
                loaded_from_db = database.load_static_into_state(runtime_state, settings=cfg)
            except Exception:
                logger.exception("Failed loading static tables from DB; falling back to CSV")
        if not loaded_from_db and load_csv_if_no_db and not runtime_state.stops:
            runtime_state.load_static_from_csv()
            seed_in_memory_demo(runtime_state, settings=cfg)
        elif not runtime_state.accounts_by_username:
            seed_in_memory_demo(runtime_state, settings=cfg)

        bg_task: asyncio.Task | None = None
        if enable_background_tasks:
            bg_task = asyncio.create_task(_periodic_loop(app_inst))
        try:
            yield
        finally:
            if bg_task is not None:
                bg_task.cancel()
                try:
                    await bg_task
                except asyncio.CancelledError:
                    pass
            if db is None:
                database.close()

    app = FastAPI(
        title="TransitPulse Backend API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.state.settings = cfg
    app.state.db = database
    app.state.state = runtime_state
    app.state.sim_client = simulator_client
    app.state.ws = ws_manager
    app.state.forecast_hook = hook

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api_prefix = "/api/v1"
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(network.router, prefix=api_prefix)
    app.include_router(user.router, prefix=api_prefix)
    app.include_router(driver.router, prefix=api_prefix)
    app.include_router(admin.router, prefix=api_prefix)
    app.include_router(ingest.router, prefix=api_prefix)

    async def _ws_handler(websocket: WebSocket, endpoint: str, allowed_roles: tuple[str, ...]) -> None:
        principal = extract_ws_principal(websocket, allowed_roles)  # type: ignore[arg-type]
        if principal is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        conn = await ws_manager.connect(websocket, endpoint, principal)
        try:
            while True:
                data = await websocket.receive_json()
                await ws_manager.handle_client_frame(conn, data)
        except WebSocketDisconnect:
            ws_manager.disconnect(conn)
        except Exception:
            ws_manager.disconnect(conn)

    @app.websocket("/ws/user")
    async def ws_user(websocket: WebSocket) -> None:
        await _ws_handler(websocket, "user", ("user", "admin"))

    @app.websocket("/ws/driver")
    async def ws_driver(websocket: WebSocket) -> None:
        await _ws_handler(websocket, "driver", ("driver", "admin"))

    @app.websocket("/ws/admin")
    async def ws_admin(websocket: WebSocket) -> None:
        await _ws_handler(websocket, "admin", ("admin",))

    @app.websocket("/ws/ingest/simulator")
    async def ws_simulator_ingest(websocket: WebSocket) -> None:
        await _ws_handler(websocket, "simulator", ("simulator", "admin"))

    return app


app = create_app()
