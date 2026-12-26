import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from .agents import Workflow
from .domain import Conflict, GREETING, Turn
from .language import Gemini
from .seed import SAMPLE
from .service import Desk

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT.parent / ".env")


def configured_desk():
    mode = os.getenv("DESK_MODE", "offline")
    if mode == "offline":
        return Desk(os.getenv("LOCAL_DB", "sqlite:///visits.sqlite3"))
    if mode not in {"graph", "live"}:
        raise ValueError("DESK_MODE must be offline, graph or live.")
    from pymongo import MongoClient
    client = MongoClient(os.environ["MONGODB_URI"], serverSelectionTimeoutMS=1500,
                         socketTimeoutMS=3000, connectTimeoutMS=1500)
    if mode == "live" and not (os.getenv("GEMINI_MODEL") and os.getenv("GOOGLE_API_KEY")):
        raise RuntimeError("Set GEMINI_MODEL and GOOGLE_API_KEY before using live mode.")
    model = Gemini(os.environ["GEMINI_MODEL"]) if mode == "live" else None
    return Desk(os.environ["DATABASE_URL"], client.repair_desk.calls, Workflow(True, model))


def create_app(desk=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.desk = desk or configured_desk()
        app.state.desk.latest()
        app.state.desk.sync()
        yield
        store = app.state.desk
        store.engine.dispose()
        if store.collection is not None and desk is None:
            store.collection.database.client.close()

    app = FastAPI(title="Visit Desk", lifespan=lifespan)

    @app.exception_handler(Conflict)
    async def conflict(_, exc):
        return JSONResponse({"detail": str(exc)}, 409)

    @app.exception_handler(KeyError)
    async def missing(_, exc):
        return JSONResponse({"detail": "Run or visit not found."}, 404)

    @app.exception_handler(SQLAlchemyError)
    async def unavailable(_, exc):
        return JSONResponse({"detail": "Database error. Refresh to verify the last booking."}, 503)

    @app.get("/")
    def home():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/api/desk")
    def dashboard(request: Request, run: str | None = None):
        store = request.app.state.desk
        return {**store.get(run or store.latest()), "sample": SAMPLE, "greeting": GREETING}

    @app.post("/api/runs", status_code=201)
    def fresh(request: Request):
        return {"run": request.app.state.desk.new()}

    @app.post("/api/sync")
    def sync(request: Request):
        request.app.state.desk.sync()
        return {"attempted": True}

    @app.post("/api/runs/{run}/visits/{uid}/turn")
    def respond(run: str, uid: str, event: Turn, request: Request):
        return request.app.state.desk.turn(run, uid, event)

    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    return app


app = create_app()
