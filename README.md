# CloudBox

CloudBox is a Flask web app for managing private files. Users can create an account, upload and search their files, and review recent activity from a responsive dashboard. The app runs locally with PostgreSQL.

**Tech Stack** · Python, Flask, PostgreSQL, SQLAlchemy, Amazon S3, Jinja, and CSS

## Screenshots

**Dashboard**

![*Dashboard](</images/Dashboard.png>)

**Sign-in screen**

![Sign-in screen](</images/SignInScreen.png>)

## Features

- Upload, search, download, and delete files from a personal workspace.
- Track recent uploads, downloads, and deletions in the activity feed.
- Register and sign in using session-based authentication. CloudBox hashes passwords, checks file ownership, and protects forms with Flask-WTF CSRF tokens.
- Upload TXT, PDF, PNG, or JPG/JPEG files with a 5 MiB request limit. CloudBox sanitizes display filenames and uses UUID-based storage names.

## Architecture

CloudBox is a single Flask application. It renders the sign-in, registration, and dashboard pages on the server with [Jinja templates](templates/) and serves the [CSS](static/) for those pages.

```mermaid
flowchart TD
    Browser[Browser] <-->|Requests and responses| Flask[Flask application]
    Flask --> UI[Jinja templates and CSS]
    Flask <-->|SQLAlchemy| DB[(PostgreSQL)]
    Flask -->|Upload, download, delete| Storage[Configured file storage]
    Storage --> Local[Local uploads directory]
    Storage --> S3[(Private Amazon S3 bucket)]
```

- **Application setup.** [app.py](app.py) loads environment settings. The [Flask app factory](backend/application.py) registers routes, enables CSRF protection, and configures the database and file storage.
- **Request handling.** [auth.py](backend/auth.py) manages accounts and sign-in sessions. [files.py](backend/files.py) handles uploads, search, downloads, and deletions, using the signed-in user's ID to scope file access and activity.
- **Database.** [SQLAlchemy models](backend/models.py) store accounts, file metadata and ownership, and activity records in PostgreSQL.
- **File storage.** CloudBox supports a private Amazon S3 bucket via Boto3 and the local `uploads/` directory through the same [storage interface](backend/storage.py). Local storage is the default. Set `STORAGE_BACKEND=s3` and `S3_BUCKET` to select S3. Flask serves downloads after checking file ownership in either mode.

## Run locally

You'll need Python 3 (3.13 recommended) and a running PostgreSQL server. Create a database named `cloudbox` in pgAdmin or run `CREATE DATABASE cloudbox;` in PostgreSQL.

From the project directory, create and activate a virtual environment, then install the dependencies.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows PowerShell, use `py -3.13 -m venv .venv` and `.\.venv\Scripts\Activate.ps1` for the first two commands.

If you’re setting up CloudBox for the first time, copy [.env.example](.env.example) to `.env` next to `app.py`. Fill in your PostgreSQL credentials and generate `SECRET_KEY` with `python -c "import secrets; print(secrets.token_hex(32))"`.

Initialize the tables and start the app.

```bash
python -c "from app import app, db; app.app_context().push(); db.create_all()"
python app.py
```

Open <http://127.0.0.1:5000>. Register a test account, upload a small `.txt` file, and check that it appears in the file list and activity feed.

## Run the tests

```bash
python -m unittest discover -s tests -v
```

The tests cover both storage modes. The S3 tests use stubbed responses and require no AWS account.

## Roadmap

Planned work includes Docker Compose, and CI.
