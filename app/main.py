import asyncio

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.api.auth_routes import router as auth_router
from app.api.knowledge_routes import router as knowledge_router
from app.api.profile_routes import router as profile_router
from app.api.routes import router
from app.core.logging import get_logger, setup_logging
from app.core.redis import check_redis_connection
from app.db.session import check_database_connection

# Initialize application logging
setup_logging()

logger = get_logger("clinic_support_agent")


# Initialize FastAPI application
app = FastAPI(
    title="AI-Powered Multilingual Clinic Support Platform",
    description="AI-based clinic support system for Portuguese and English customers.",
    version="1.0.0",
)


# Register API routes
app.include_router(router)
app.include_router(auth_router)
app.include_router(profile_router)
app.include_router(knowledge_router)


logger.info("Clinic Support API initialized successfully")


# Root endpoint
@app.get("/")
async def root():
    logger.info("Root endpoint accessed")

    return {
        "message": "Clinic Support API is running successfully",
        "status": "success",
    }


# Health check endpoint
@app.get("/health")
async def health_check():
    # Check PostgreSQL and Redis simultaneously
    database_result, redis_result = await asyncio.gather(
        check_database_connection(),
        check_redis_connection(),
        return_exceptions=True,
    )

    database_status = "healthy" if database_result is True else "unhealthy"
    redis_status = "healthy" if redis_result is True else "unhealthy"

    overall_status = (
        "healthy"
        if database_status == "healthy" and redis_status == "healthy"
        else "unhealthy"
    )

    # Log failed service connections
    if isinstance(database_result, Exception):
        logger.error("PostgreSQL health check failed: %s", database_result)

    if isinstance(redis_result, Exception):
        logger.error("Redis health check failed: %s", redis_result)

    logger.info(
        "Health check completed: application=%s, database=%s, redis=%s",
        overall_status,
        database_status,
        redis_status,
    )

    response_data = {
        "status": overall_status,
        "application": "clinic_support_agent",
        "services": {
            "fastapi": "healthy",
            "postgresql": database_status,
            "redis": redis_status,
        },
    }

    if overall_status == "unhealthy":
        return JSONResponse(
            status_code=503,
            content=response_data,
        )

    return response_data
