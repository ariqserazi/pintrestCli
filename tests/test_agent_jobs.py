import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import agent_jobs
from app.database import Base


class AgentJobTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_dir.name) / "jobs.db"
        self.engine = create_engine(f"sqlite:///{database_path}")
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)
        self.session_patch = patch.object(agent_jobs, "SessionLocal", self.session_factory)
        self.session_patch.start()

    async def asyncTearDown(self):
        if agent_jobs._tasks:
            await asyncio.gather(*list(agent_jobs._tasks), return_exceptions=True)
        self.session_patch.stop()
        self.engine.dispose()
        self.temp_dir.cleanup()

    async def _wait_for_terminal_status(self, job_id: str) -> dict:
        for _ in range(100):
            job = agent_jobs.get_job(job_id)
            if job and job["status"] in {"completed", "failed", "cancelled"}:
                return job
            await asyncio.sleep(0.01)
        self.fail("Background job did not finish")

    async def test_background_job_persists_structured_result(self):
        async def runner():
            await asyncio.sleep(0)
            return {"status": "success", "count": 3}

        started = agent_jobs.start_job("test_collection", {"topic": "example"}, runner)
        finished = await self._wait_for_terminal_status(started["job_id"])

        self.assertTrue(started["ok"])
        self.assertEqual(started["status"], "queued")
        self.assertEqual(finished["status"], "completed")
        self.assertEqual(finished["request"], {"topic": "example"})
        self.assertEqual(finished["result"], {"status": "success", "count": 3})
        self.assertIsNotNone(finished["started_at"])
        self.assertIsNotNone(finished["finished_at"])

    async def test_background_job_persists_failure(self):
        async def runner():
            raise RuntimeError("source unavailable")

        with self.assertLogs(agent_jobs.logger, level="ERROR"):
            started = agent_jobs.start_job("test_failure", {}, runner)
            finished = await self._wait_for_terminal_status(started["job_id"])

        self.assertEqual(finished["status"], "failed")
        self.assertIn("source unavailable", finished["error"])
        self.assertIsNone(finished["result"])


if __name__ == "__main__":
    unittest.main()
