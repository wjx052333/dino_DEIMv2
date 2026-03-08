"""
Configuration for Flask application
"""

import os


class Config:
    """Default configuration"""

    # Database configuration
    DATABASE_PATH = os.getenv(
        "DB_PATH",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "output", "detections.db")
    )
    IMAGE_ROOT = os.getenv(
        "IMAGE_ROOT",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "output", "video_detections")
    )

    # Flask configuration
    STATIC_FOLDER = "static"
    TEMPLATES_FOLDER = "templates"
    UPLOAD_FOLDER = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "output", "uploads"
    )

    # API configuration
    MAX_RESULTS_PER_PAGE = 500
    DEFAULT_PAGINATION = 50
    JSON_SORT_KEYS = False

    # Development
    TESTING = False
    DEBUG = os.getenv("FLASK_ENV", "development") == "development"
