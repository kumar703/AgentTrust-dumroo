"""FastAPI application for AgentTrust central backend."""

from fastapi import FastAPI
from fastapi.responses import JSONResponse, FileResponse

from app.database.db import managed_conn
from app.database.models import create_tables
from app.api.agents import router as agents_router
from app.api.discovery import router as discovery_router
from app.api.control import router as control_router


app = FastAPI(
    title="AgentTrust",
    version="1.1.0",
    description="Local-first multi-agent collaboration network for Dumroo Hackathon 2026",
)


@app.on_event("startup")
def on_startup():
    """Initialize database on server startup."""
    with managed_conn() as conn:
        create_tables(conn)


@app.get("/health")
def health_check():
    """Simple health check endpoint."""
    return {"status": "healthy", "message": "AgentTrust backend is running"}


# Serve frontend at root
@app.get("/")
async def root():
    """Serve the frontend interface."""
    return FileResponse("frontend/index.html")


# Include agent router
app.include_router(agents_router)
# Include discovery router
app.include_router(discovery_router)
# Include control router
app.include_router(control_router)
