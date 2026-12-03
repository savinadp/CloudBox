from pathlib import Path

from flask import Flask
from flask_wtf.csrf import CSRFProtect

from . import auth, files
from .models import db


def create_app(config):
    project_root = Path(__file__).resolve().parent.parent
    app = Flask("app", root_path=str(project_root))
    app.config.from_mapping(
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        UPLOAD_FOLDER=project_root / "uploads",
        MAX_CONTENT_LENGTH=5 * 1024 * 1024
    )
    app.config.update(config)
    app.config["UPLOAD_FOLDER"].mkdir(exist_ok=True)

    CSRFProtect(app)
    db.init_app(app)

    app.add_url_rule("/register", view_func=auth.register, methods=["GET", "POST"])
    app.add_url_rule("/login", view_func=auth.login, methods=["GET", "POST"])
    app.add_url_rule("/logout", view_func=auth.logout, methods=["POST"])

    app.add_url_rule("/", view_func=files.home, methods=["GET", "POST"])
    app.add_url_rule("/download/<int:file_id>", view_func=files.download_file)
    app.add_url_rule("/delete/<int:file_id>", view_func=files.delete_file, methods=["POST"])
    app.register_error_handler(413, files.file_too_large)

    return app
