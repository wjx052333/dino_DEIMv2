"""
Web application package for DEIMv2 Detection Results Viewer
"""

import os
from flask import Flask
from .config import Config
from .routes.api import api_bp


def create_app(config=None):
    """Flask application factory"""

    app = Flask(
        __name__,
        static_folder="static",
        static_url_path="/static",
        template_folder="templates"
    )

    # Load configuration
    if config is None:
        config = Config()
    app.config.from_object(config)

    # Ensure output directories exist
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # Register blueprints
    app.register_blueprint(api_bp)

    # Register error handlers
    @app.errorhandler(404)
    def not_found(e):
        return {"error": "Not found"}, 404

    @app.errorhandler(500)
    def server_error(e):
        return {"error": "Internal server error"}, 500

    # Index route (serves main HTML)
    @app.route("/")
    def index():
        from flask import render_template
        return render_template("index.html")

    # Health check
    @app.route("/health")
    def health():
        return {"status": "ok"}

    return app
