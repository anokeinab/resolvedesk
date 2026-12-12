"""Resolve project paths and the configurable SQLite database location."""

import os
from pathlib import Path

# Anchor paths to the repository, not the shell working directory.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIR = PROJECT_ROOT / 'frontend'
# Tests and deployments can override the database location via an environment variable.
DB = Path(os.environ.get('RESOLVEDESK_DB', str(PROJECT_ROOT / 'resolvedesk.db')))
