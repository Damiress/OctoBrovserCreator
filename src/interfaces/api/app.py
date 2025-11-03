from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app
import uvicorn

from src.config.settings import settings
from src.config.logging import setup_logging, get_logger
from src.infrastructure.database.connection import db
from src.infrastructure.http.client import http_client
from src.infrastructure.cache.redis_cache import cache
from src.domain.exceptions import DomainException

# Import routes
from src.interfaces.api.routes import agents, profiles, health

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifecycle manager."""
    # Startup
    setup_logging()
    logger.info("application_starting", env=settings.environment)
    
    await db.connect()
    await cache.connect()
    await http_client.start()
    
    logger.info("application_ready")
    
    yield
    
    # Shutdown
    logger.info("application_stopping")
    
    await http_client.stop()
    await cache.disconnect()
    await db.disconnect()
    
    logger.info("application_stopped")


def create_app() -> FastAPI:
    """Create FastAPI application with all configurations."""
    
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
        lifespan=lifespan
    )
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.debug else settings.allowed_ips,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Exception handlers
    @app.exception_handler(DomainException)
    async def domain_exception_handler(request: Request, exc: DomainException):
        logger.warning(
            "domain_exception",
            exception=type(exc).__name__,
            message=str(exc),
            path=request.url.path
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "ok": False,
                "error": type(exc).__name__,
                "message": str(exc)
            }
        )
    
    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception):
        logger.error(
            "unhandled_exception",
            exception=type(exc).__name__,
            message=str(exc),
            path=request.url.path,
            exc_info=True
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "ok": False,
                "error": "InternalServerError",
                "message": "An unexpected error occurred"
            }
        )
    
    # Include routers
    app.include_router(health.router, prefix="/health", tags=["Health"])
    app.include_router(agents.router, prefix="/api/v1/agents", tags=["Agents"])
    app.include_router(profiles.router, prefix="/api/v1/profiles", tags=["Profiles"])
    
    # Metrics endpoint
    if settings.metrics_enabled:
        metrics_app = make_asgi_app()
        app.mount("/metrics", metrics_app)
    
    return app