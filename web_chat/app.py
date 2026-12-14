"""FastAPI server for the Adaptive Web Agent Studio (separate from MiniBiz)."""

import asyncio
import atexit
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from llm.client import load_configuration
from w6.freeze import ROOT
from web_chat.normalizer import explain_error, normalize_goal
from web_chat.preview import LiveMiniBizPreview
from web_chat.runner import EXAMPLES, MUTATIONS, RUNS_DIR, AgentRun, ReplayRun, llm_usage, start_url_for
from web_chat.session import ChatSession

STATIC_DIR = Path(__file__).resolve().parent / "static"
PREVIEW_MANAGER = LiveMiniBizPreview()
atexit.register(PREVIEW_MANAGER.stop)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    PREVIEW_MANAGER.stop()


app = FastAPI(
    title="Adaptive Web Agent Studio — KH1-N5",
    description="Interactive natural-language console driving the W7/W8 semantic web agent.",
    version="2.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

ACTIVE_RUNS: dict[str, AgentRun] = {}
SESSIONS: dict[str, ChatSession] = {}
MAX_STORED_RUNS = 30
MAX_STORED_SESSIONS = 30


class RunRequest(BaseModel):
    goal: str = Field(..., min_length=3, max_length=1000)
    mutation: str = Field(default="M0")
    seed: int = Field(default=17, ge=0, le=2147483647)
    headed: bool = Field(default=False)
    slow_mo: int = Field(default=250, ge=0, le=2000)
    start_url: str | None = Field(default=None)
    session_id: str | None = Field(default=None)
    persistent: bool = Field(default=False)
    force_new: bool = Field(default=False)


class ReplayRequest(BaseModel):
    headed: bool = Field(default=False)
    slow_mo: int = Field(default=250, ge=0, le=2000)


def _validate_session_id(session_id: str) -> str:
    clean = session_id.strip()
    if not clean or not clean.replace("-", "").replace("_", "").isalnum() or len(clean) > 64:
        raise HTTPException(status_code=400, detail="Invalid session_id")
    return clean


def _get_session(session_id: str) -> ChatSession:
    clean = _validate_session_id(session_id)
    if clean in SESSIONS:
        return SESSIONS[clean]
    if len(SESSIONS) >= MAX_STORED_SESSIONS:
        oldest = next(iter(SESSIONS))
        SESSIONS.pop(oldest, None)
    session = ChatSession(clean, RUNS_DIR / "sessions")
    SESSIONS[clean] = session
    return session


def _register_run(run: AgentRun) -> AgentRun:
    if len(ACTIVE_RUNS) >= MAX_STORED_RUNS:
        finished_ids = [rid for rid, r in ACTIVE_RUNS.items() if r.finished]
        for rid in finished_ids[: len(ACTIVE_RUNS) - MAX_STORED_RUNS + 1]:
            ACTIVE_RUNS.pop(rid, None)
    ACTIVE_RUNS[run.id] = run
    return run


def _read_json_if_exists(path: Path):
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _enrich_event(item: dict) -> dict:
    if item.get("type") == "done" and not item.get("success") and item.get("error"):
        diag = explain_error(item["error"], item.get("error_type"))
        enriched = dict(item)
        enriched["error"] = diag["message"]
        enriched["error_raw"] = diag["raw_error"]
        if diag["hint"]:
            enriched["error_hint"] = diag["hint"]
        return enriched
    return item


class _InstantClarificationRun:
    """Zero-token synthetic run when input matches multiple customers with the same name."""

    def __init__(self, *, goal: str, mutation: str, seed: int, start_url: str | None, ambiguity: dict):
        self.id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.goal = goal
        self.mutation = mutation
        self.seed = int(seed) if mutation != "M0" else 0
        self.start_url = start_url or start_url_for(goal)
        self.finished = True
        self.condition = threading.Condition()
        choices = [
            {
                "label": f"{m['name']} — {m['email']}",
                "value": m["email"],
                "name": m["name"],
                "email": m["email"],
                "phone": m.get("phone") or "",
            }
            for m in ambiguity.get("matches", [])
        ]
        now = round(time.time(), 3)
        question = ambiguity.get("question") or "Vui lòng chọn đúng khách hàng."
        self.events = [
            {
                "seq": 0,
                "type": "phase",
                "t": now,
                "name": "plan",
                "status": "failed",
                "detail": question,
            },
            {
                "seq": 1,
                "type": "done",
                "t": now,
                "success": False,
                "error": question,
                "error_type": "NeedsClarificationError",
                "stop_reason": "needs_clarification",
                "questions": [question],
                "choices": choices,
                "original_goal": goal,
                "steps": 0,
                "seconds": 0.0,
                "can_replay": False,
                "llm": llm_usage([]),
            },
        ]


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
def status():
    load_configuration()
    has_key = bool(os.environ.get("OPENAI_API_KEY", "").strip())
    model = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
    return {
        "ok": True,
        "api_key_configured": has_key,
        "model": model,
        "mutations": list(MUTATIONS),
        "supported_operations": [
            "find_customer",
            "create_customer",
            "update_phone",
            "create_order",
            "update_order_status",
            "export_orders_csv",
            "create_ticket",
            "assign_ticket",
            "close_ticket",
        ],
    }


@app.get("/api/examples")
def examples():
    return {"examples": list(EXAMPLES)}


@app.get("/api/benchmarks")
def benchmarks():
    """Return verified W9-W12 and v2.0 benchmark summaries for the studio showcase modal."""
    w9 = _read_json_if_exists(ROOT / "Evidence" / "W09" / "ablation.json")
    w11 = _read_json_if_exists(ROOT / "Evidence" / "W11" / "holdout.json")
    w12 = _read_json_if_exists(ROOT / "Evidence" / "W12" / "stability.json")
    v2 = _read_json_if_exists(ROOT / "Evidence" / "v2" / "v1-vs-v2.json")
    manifest = _read_json_if_exists(ROOT / "data" / "benchmark_v1.0.0.json")
    manifest_v2 = _read_json_if_exists(ROOT / "data" / "benchmark_v2.0.0.json")
    return {
        "manifest": manifest,
        "manifest_v2": manifest_v2,
        "dev": w9["configurations"] if w9 else None,
        "holdout": w11["configurations"] if w11 else None,
        "stability": w12["configurations"] if w12 else None,
        "v2": v2,
    }


@app.post("/api/runs")
def start_run(payload: RunRequest):
    goal = payload.goal.strip()
    if not goal:
        raise HTTPException(status_code=400, detail="Goal must not be empty")
    if payload.mutation not in MUTATIONS:
        raise HTTPException(status_code=400, detail=f"Mutation must be one of {MUTATIONS}")
    if any(not r.finished for r in ACTIVE_RUNS.values()):
        raise HTTPException(status_code=409, detail="Đang có một lượt chạy Agent khác chưa kết thúc, vui lòng đợi vài giây.")
    session = None
    memory_notes = []
    effective_goal = goal
    db_path = None
    if payload.session_id and payload.persistent:
        session = _get_session(payload.session_id)
        composed = session.compose_goal(goal, force_new=payload.force_new)
        effective_goal = composed["effective_goal"]
        memory_notes = list(composed["notes"])
        db_path = session.db_path
    norm = normalize_goal(effective_goal, db_path=db_path)
    effective_goal = norm["goal"]
    memory_notes = list(dict.fromkeys([*memory_notes, *norm["notes"]]))
    if norm["ambiguous"]:
        amb = norm["ambiguous"][0]
        if session is not None:
            session.record_outcome(
                raw_goal=goal,
                effective_goal=effective_goal,
                result={
                    "success": False,
                    "error_type": "NeedsClarificationError",
                    "questions": [amb["question"]],
                },
            )
        run = _InstantClarificationRun(
            goal=effective_goal,
            mutation=payload.mutation,
            seed=payload.seed,
            start_url=payload.start_url,
            ambiguity=amb,
        )
        _register_run(run)
        return {
            "run_id": run.id,
            "mutation": run.mutation,
            "seed": run.seed,
            "start_url": run.start_url,
            "effective_goal": effective_goal,
            "memory_notes": memory_notes,
            "normalizations": norm["changes"],
            "session_id": session.session_id if session else None,
            "persistent": bool(db_path),
        }
    run = AgentRun(
        goal=effective_goal,
        mutation=payload.mutation,
        seed=payload.seed,
        headed=payload.headed,
        slow_mo=payload.slow_mo,
        start_url=payload.start_url,
        display_goal=goal,
        session=session,
        memory_notes=memory_notes,
        db_path=db_path,
    )
    _register_run(run)
    run.start()
    return {
        "run_id": run.id,
        "mutation": run.mutation,
        "seed": run.seed,
        "start_url": run.start_url,
        "effective_goal": effective_goal,
        "memory_notes": memory_notes,
        "normalizations": norm["changes"],
        "session_id": session.session_id if session else None,
        "persistent": bool(db_path),
    }


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    return _get_session(session_id).summary()


@app.get("/api/sessions/{session_id}/preview")
def get_session_preview(session_id: str):
    session = _get_session(session_id)
    try:
        info = PREVIEW_MANAGER.ensure_running(session.db_path)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "ok": True,
        "session_id": session.session_id,
        "url": info["url"],
        "port": info["port"],
        "db_initialized": session.db_path.exists(),
    }


@app.post("/api/sessions/{session_id}/reset")
def reset_session(session_id: str):
    if any(not r.finished for r in ACTIVE_RUNS.values()):
        raise HTTPException(status_code=409, detail="Đang có một lượt chạy Agent khác, không thể reset lúc này.")
    session = _get_session(session_id)
    PREVIEW_MANAGER.stop(session.db_path)
    session.reset()
    return session.summary()


@app.post("/api/runs/{run_id}/replay")
def start_replay(run_id: str, payload: ReplayRequest):
    if not run_id.replace("-", "").isalnum():
        raise HTTPException(status_code=400, detail="Invalid run_id")
    trace_path = RUNS_DIR / run_id / "trace.json"
    if not trace_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy trace để replay cho lượt chạy này.")
    saved = json.loads(trace_path.read_text(encoding="utf-8"))
    if saved.get("verified") is False:
        raise HTTPException(status_code=400, detail="Không thể replay trace đã thất bại kiểm chứng nghiệp vụ.")
    if any(not r.finished for r in ACTIVE_RUNS.values()):
        raise HTTPException(status_code=409, detail="Đang có một lượt chạy Agent khác chưa kết thúc, vui lòng đợi vài giây.")
    replay = ReplayRun(trace_path, headed=payload.headed, slow_mo=payload.slow_mo)
    _register_run(replay)
    replay.start()
    return {"run_id": replay.id, "replay_of": run_id, "mutation": replay.mutation, "seed": replay.seed}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    run = ACTIVE_RUNS.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return {
        "run_id": run.id,
        "goal": run.goal,
        "mutation": run.mutation,
        "seed": run.seed,
        "finished": run.finished,
        "events": [_enrich_event(item) for item in run.events],
    }


@app.get("/api/runs/{run_id}/events")
async def stream_events(run_id: str):
    run = ACTIVE_RUNS.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    async def event_generator():
        cursor = 0
        while True:
            with run.condition:
                batch = run.events[cursor:]
                done = run.finished and cursor + len(batch) >= len(run.events)
            for item in batch:
                cursor += 1
                yield f"data: {json.dumps(_enrich_event(item), ensure_ascii=False)}\n\n"
            if done:
                break
            await asyncio.sleep(0.12)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
