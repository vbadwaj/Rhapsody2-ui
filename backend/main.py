import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env and .env.backend from project root so DIAMOND_DB etc. are set before config is read
_project_root = Path(__file__).resolve().parent.parent
load_dotenv(_project_root / ".env")
load_dotenv(_project_root / ".env.backend")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routers import analysis, downloads, fragments, health, metrics
from config import config
from logging_config import setup_logging, get_logger
from middleware import RequestIDMiddleware

# Setup logging first
setup_logging(log_level="INFO", log_format="json")
logger = get_logger(__name__)

# Validate configuration on startup
try:
    config.validate()
    logger.info("Configuration validated successfully")
except Exception as e:
    logger.error(f"Configuration validation failed: {e}")
    raise

app = FastAPI(title="Mutagenesis Analysis API", version="1.0.0")

# Add request ID middleware
app.add_middleware(RequestIDMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(analysis.router, prefix="/api")
app.include_router(downloads.router, prefix="/api")
app.include_router(fragments.router, prefix="/api")
app.include_router(health.router, prefix="/api")
app.include_router(metrics.router, prefix="/api")