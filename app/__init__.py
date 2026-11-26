"""Chess Coach Frankenstein — Flask application factory."""

from flask import Flask


def create_app(config=None):
    app = Flask(
        __name__,
        static_folder="../static",
        static_url_path="/static",
        template_folder="../templates",
    )

    app.config.from_mapping(
        SECRET_KEY="dev-change-me-in-production",
        ENGINE_DEPTH=15,          # default Stockfish search depth
        COACH_MODEL="gpt-4o-mini", # LLM used for plain-language explanations
    )

    if config:
        app.config.from_mapping(config)

    # ---------------------------------------------------------------------------
    # Blueprints (registered but not yet implemented)
    # ---------------------------------------------------------------------------
    from app.routes.board import board_bp
    from app.routes.engine import engine_bp
    from app.routes.coach import coach_bp
    from app.routes.drills import drills_bp

    app.register_blueprint(board_bp, url_prefix="/api/board")
    app.register_blueprint(engine_bp, url_prefix="/api/engine")
    app.register_blueprint(coach_bp, url_prefix="/api/coach")
    app.register_blueprint(drills_bp, url_prefix="/api/drills")

    # ---------------------------------------------------------------------------
    # Root route — serve the SPA shell
    # ---------------------------------------------------------------------------
    from flask import render_template

    @app.route("/")
    def index():
        return render_template("index.html")

    return app
