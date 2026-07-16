#!/usr/bin/env python3
"""End-to-end smoke test: upload PDF, poll job, print report path."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
FIXTURE = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "sample.pdf"


def main() -> int:
    base = BASE
    fixture = FIXTURE

    # Allow running inside Docker container
    import os
    if os.environ.get("PAPERREAD_BASE_URL"):
        base = os.environ["PAPERREAD_BASE_URL"]
    if os.environ.get("PAPERREAD_FIXTURE"):
        fixture = Path(os.environ["PAPERREAD_FIXTURE"])
    if not fixture.exists():
        from tests.fixtures.generate_sample import create_sample_pdf

        create_sample_pdf(fixture)

    with httpx.Client(timeout=120.0) as client:
        health = client.get(f"{base}/health")
        if health.status_code != 200:
            print("Server not running. Start with: docker compose up --build")
            return 1

        with fixture.open("rb") as f:
            resp = client.post(
                f"{base}/papers/upload",
                files={"file": ("sample.pdf", f, "application/pdf")},
            )
        resp.raise_for_status()
        data = resp.json()
        job_id = data["job_id"]
        paper_id = data["paper_id"]
        print(f"Uploaded: paper_id={paper_id} job_id={job_id}")

        for _ in range(60):
            job = client.get(f"{base}/jobs/{job_id}").json()
            status = job["status"]
            print(f"  status={status} progress={list(job.get('progress', {}).keys())}")
            if status == "completed":
                break
            if status == "failed":
                print("Job failed:", job.get("error"))
                return 1
            time.sleep(2)
        else:
            print("Timed out waiting for job")
            return 1

        report = client.get(f"{base}/papers/{paper_id}/report").json()
        content = report["content"]
        print("\n--- Report preview (first 800 chars) ---")
        print(content[:800])
        print(f"\nFull report available at {base}/papers/{paper_id}/report")
        return 0


if __name__ == "__main__":
    sys.exit(main())
