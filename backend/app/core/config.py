import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIR = PROJECT_ROOT / 'frontend'
DB = Path(os.environ.get('RESOLVEDESK_DB', str(PROJECT_ROOT / 'resolvedesk.db')))
