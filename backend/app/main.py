from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from backend.app.core.config import FRONTEND_DIR
from backend.app.database.connection import init_db
from backend.app.routes import health, tickets
from backend.app.routes.auth import router as auth_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title='ResolveDesk', version='1.1.0', lifespan=lifespan)
app.include_router(health.router)
app.include_router(tickets.router)
app.include_router(auth_router)
app.mount('/static', StaticFiles(directory=FRONTEND_DIR / 'assets'), name='static')

@app.get('/', include_in_schema=False)
def home():
    return FileResponse(FRONTEND_DIR / 'index.html')
