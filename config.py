
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Config:
    SECRET_KEY = os.environ.get(
        "SECRET_KEY",
        "mad2-examination-secret-key"
    )

    # SQLite database
    SQLALCHEMY_DATABASE_URI = (
        "sqlite:///" + str(BASE_DIR / "instance" / "examination.db")
    )

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Redis cache configuration
    CACHE_TYPE = "RedisCache"
    CACHE_REDIS_URL = os.environ.get(
        "REDIS_URL",
        "redis://localhost:6379/0"
    )

    CACHE_DEFAULT_TIMEOUT = 300
