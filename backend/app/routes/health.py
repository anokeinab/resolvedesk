from fastapi import APIRouter
from backend.app.database.connection import db

router = APIRouter(tags=['Health'])

@router.get('/health')
def health():
    with db() as conn:
        conn.execute('SELECT 1 FROM tickets LIMIT 1')
    return {'status': 'ok'}
