from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from sqlalchemy import text
from starlette.middleware.cors import CORSMiddleware

from app.api import api
from app.common.exceptions import (
    BusinessException,
    business_exception_handler,
    global_exception_handler,
    http_exception_handler,
    validation_exception_handler,
)
from app.config import settings
from app.database import SessionLocal
from app.observability import setup_tracing

# Tables are created by Alembic migrations (alembic upgrade head), not at import time.
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="aero-lab-agent", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api)
setup_tracing("aero-lab-api", app=app)

# Exception handlers - order matters; the catch-all goes last
app.add_exception_handler(BusinessException, business_exception_handler)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, global_exception_handler)

# Uploaded images (avatars): http://127.0.0.1:8000/uploads/<name>. Other uploaded files are
# never served: anything here is readable by anyone who has the link.
PUBLIC_UPLOAD_TYPES = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


@app.get("/uploads/{name}", include_in_schema=False)
def uploaded_image(name: str):
    path = settings.UPLOAD_DIR / Path(name).name
    if Path(name).name != name or path.suffix.lower() not in PUBLIC_UPLOAD_TYPES:
        raise HTTPException(status_code=404, detail="Not found")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})


@app.get("/health")
def health():
    """Liveness plus one database round trip, so an external ping (the keep-alive workflow)
    also counts as database activity for hosts that pause idle databases."""
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:  # report, don't crash: the check is for humans and pings
        database = f"error: {type(exc).__name__}"
    return {"status": "ok", "predictor": settings.PREDICTOR, "database": database}
