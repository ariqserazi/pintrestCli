import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

from app.database import SessionLocal
from app.models import AgentJob, utcnow

logger = logging.getLogger(__name__)

JobRunner = Callable[[], Awaitable[dict[str, Any]]]
_tasks: set[asyncio.Task[None]] = set()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, default=str)


def _load_json(value: str | None) -> dict[str, Any]:
    try:
        result = json.loads(value or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return result if isinstance(result, dict) else {"value": result}


def serialize_job(job: AgentJob) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "job_type": job.job_type,
        "status": job.status,
        "request": _load_json(job.request_json),
        "result": _load_json(job.result_json) if job.status == "completed" else None,
        "error": job.error,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def get_job(job_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        job = db.get(AgentJob, job_id)
        return serialize_job(job) if job else None


async def _execute_job(job_id: str, runner: JobRunner) -> None:
    with SessionLocal() as db:
        job = db.get(AgentJob, job_id)
        if not job:
            return
        job.status = "running"
        job.started_at = utcnow()
        db.commit()

    try:
        result = await runner()
    except asyncio.CancelledError:
        with SessionLocal() as db:
            job = db.get(AgentJob, job_id)
            if job:
                job.status = "cancelled"
                job.error = "The agent process stopped before this job completed."
                job.finished_at = utcnow()
                db.commit()
        raise
    except Exception as exc:
        logger.exception("Agent job %s failed", job_id)
        with SessionLocal() as db:
            job = db.get(AgentJob, job_id)
            if job:
                job.status = "failed"
                job.error = str(exc)[:4000]
                job.finished_at = utcnow()
                db.commit()
        return

    with SessionLocal() as db:
        job = db.get(AgentJob, job_id)
        if job:
            job.status = "completed"
            job.result_json = _json(result)
            job.finished_at = utcnow()
            db.commit()


def start_job(job_type: str, request: dict[str, Any], runner: JobRunner) -> dict[str, Any]:
    job_id = str(uuid4())
    with SessionLocal() as db:
        job = AgentJob(
            id=job_id,
            job_type=job_type,
            status="queued",
            request_json=_json(request),
        )
        db.add(job)
        db.commit()

    task = asyncio.create_task(_execute_job(job_id, runner), name=f"clipsearch-{job_type}-{job_id}")
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {
        "ok": True,
        "job_id": job_id,
        "job_type": job_type,
        "status": "queued",
        "next_step": f"Call get_job_status with job_id {job_id} until status is completed or failed.",
    }
