from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.routers import dashboard, materials, planner, quizzes, subjects, tutor
from app.seed import get_or_create_student

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        get_or_create_student(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="Backend API for Cerevia AI — AI-Powered Learning Companion (IT HAPPENS @ RAALE #17)",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(dashboard.router)
app.include_router(subjects.router)
app.include_router(tutor.router)
app.include_router(materials.router)
app.include_router(quizzes.router)
app.include_router(planner.router)


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "ai_mode": "live" if settings.ai_enabled else "demo",
        "model": settings.GEMINI_MODEL if settings.ai_enabled else "demo-educational-engine",
    }
