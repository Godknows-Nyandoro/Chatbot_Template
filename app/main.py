from contextlib import asynccontextmanager
import logging
import time

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.config import get_settings
from app.core.faq_loader import FAQStore
from app.core.logging import configure_logging
from app.db.mongo_client import mongo_manager
from app.db.stores import message_store, session_store
from app.services.chat_service import ChatService
from app.services.openai_service import OpenAIService


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings = get_settings()

    faq_store = FAQStore(settings.faq_csv_abs_path)
    faq_store.load()

    openai_service = OpenAIService(faq_store)

    from app.services import chat_service as chat_service_module

    chat_service_module.chat_service = ChatService(openai_service)

    from app.api import routes as routes_module

    routes_module.chat_service = chat_service_module.chat_service

    mongo_manager.connect()
    await session_store.ensure_indexes()
    await message_store.ensure_indexes()
    logger.info("Startup completed | mongodb_connected=true | faq_examples=%s", len(faq_store.examples))

    yield

    logger.info("Shutting down application")
    mongo_manager.close()


settings = get_settings()
app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "status_code": exc.status_code,
            "success": False,
            "error": {
                "type": "http_error",
                "message": str(exc.detail),
            },
        },
    )


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "status_code": 422,
            "success": False,
            "error": {
                "type": "validation_error",
                "message": "Validation error",
                "details": exc.errors(),
            },
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception for %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "status_code": 500,
            "success": False,
            "error": {
                "type": "internal_server_error",
                "message": "Internal server error",
            },
        },
    )


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    logger.info(
        "HTTP %s %s -> %s (%.2f ms)",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


app.include_router(router)
