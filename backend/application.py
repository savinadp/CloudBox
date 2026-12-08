from pathlib import Path

import boto3
from flask import Flask
from flask_wtf.csrf import CSRFProtect

from . import auth, files
from .models import db
from .storage import LocalStorage, S3Storage


def create_app(config):
    project_root = Path(__file__).resolve().parent.parent
    app = Flask("app", root_path=str(project_root))
    app.config.from_mapping(
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        STORAGE_BACKEND="local",
        UPLOAD_FOLDER=project_root / "uploads",
        MAX_CONTENT_LENGTH=5 * 1024 * 1024
    )
    app.config.update(config)

    if app.config["STORAGE_BACKEND"] == "local":
        storage = LocalStorage(app.config["UPLOAD_FOLDER"])
    elif app.config["STORAGE_BACKEND"] == "s3":
        bucket = app.config.get("S3_BUCKET")
        if not bucket:
            raise ValueError("S3_BUCKET is required when STORAGE_BACKEND is s3")
        storage = S3Storage(boto3.client("s3"), bucket)
    else:
        raise ValueError("STORAGE_BACKEND must be local or s3")
    app.extensions["file_storage"] = storage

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
