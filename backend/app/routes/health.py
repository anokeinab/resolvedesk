"""Provide a public health endpoint that checks access to the ticket table."""

from fastapi import APIRouter
from backend.app.database.connection import db

router = APIRouter(tags=['Health'])

@router.get('/health')
def health():
    """Return an OK response if the ticket table can be queried."""
    with db() as conn:
        conn.execute('SELECT 1 FROM tickets LIMIT 1')
    return {'status': 'ok'}
