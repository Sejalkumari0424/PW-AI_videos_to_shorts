"""Celery worker entry point.

Run: celery -A workers.celery_worker worker --loglevel=info
"""

import sys
from pathlib import Path

# Add project root to path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.queues.celery_app import celery_app  # noqa: E402

app = celery_app
