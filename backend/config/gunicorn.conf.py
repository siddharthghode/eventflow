"""Gunicorn configuration with Prometheus multiprocess cleanup."""

import os
import shutil

from prometheus_client import multiprocess


def on_starting(server):
    """Ensure a clean multiprocess metrics directory on master startup."""
    multiproc_dir = os.getenv("PROMETHEUS_MULTIPROC_DIR", "").strip()
    if multiproc_dir:
        shutil.rmtree(multiproc_dir, ignore_errors=True)
        os.makedirs(multiproc_dir, exist_ok=True)


def child_exit(server, worker):
    """Remove exited worker metrics shards so dead workers do not leak gauges."""
    multiproc_dir = os.getenv("PROMETHEUS_MULTIPROC_DIR", "").strip()
    if multiproc_dir:
        multiprocess.mark_process_dead(worker.pid)
