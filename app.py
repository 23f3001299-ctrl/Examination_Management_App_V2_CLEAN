

from pathlib import Path

from flask import Flask, jsonify, render_template

from config import Config
from extensions import db, login_manager, cache


def create_app():

    app = Flask(__name__)

    # Load application configuration
    app.config.from_object(Config)

    # Create instance directory if it does not exist
    Path(app.instance_path).mkdir(
        parents=True,
        exist_ok=True
    )

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)
    cache.init_app(app)

    # Import all models before creating database tables
    from models import (
        User,
        Course,
        Examination,
        Rubric,
        ExaminationAssignment,
        ExaminationSlot,
        Booking,
        Evaluation,
        EvaluationCriterionMark,
        Notification,
    )

    # Import application blueprints
    from routes.auth import auth_bp
    from routes.admin import admin_bp
    from routes.examiner import examiner_bp
    from routes.student import student_bp

    # Register blueprints
    app.register_blueprint(
        auth_bp,
        url_prefix="/api/auth"
    )

    app.register_blueprint(
        admin_bp,
        url_prefix="/api/admin"
    )

    app.register_blueprint(
        examiner_bp,
        url_prefix="/api/examiner"
    )

    app.register_blueprint(
        student_bp,
        url_prefix="/api/student"
    )

    # Home page
    @app.route("/")
    def home():
        return render_template("index.html")

    # Health check
    @app.route("/api/health")
    def health():
        return jsonify({
            "status": "success",
            "message": "Examination Management App V2 is running"
        }), 200

    # Database initialization
    with app.app_context():

        try:
            db.create_all()

            print("Database initialized successfully.")
            print("All application models loaded.")

        except Exception as error:

            db.session.rollback()

            print("Database initialization error:")
            print(str(error))

            raise

    return app


# Create Flask application
app = create_app()


# Run application
if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5001,
        debug=True
    )
