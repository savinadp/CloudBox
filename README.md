# CloudBox

CloudBox is a Flask web app for managing private files. Users can create an account, upload and search their files, and review recent activity from a responsive dashboard. The app runs locally with PostgreSQL.

**Stack** · Python, Flask, PostgreSQL, SQLAlchemy, Jinja, and CSS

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

## How it works

Flask serves the Jinja templates and handles requests. PostgreSQL stores accounts, file metadata, ownership, and activity records. CloudBox stores uploads in `uploads/` by default. To use a private S3 bucket, follow the [S3 setup guide](docs/s3-setup.md).

- [app.py](app.py) loads environment settings and starts Flask.
- [backend/](backend/) contains the authentication, file handling, and database models.
- [templates/](templates/) and [static/](static/) contain the interface and styles.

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

Planned work includes schema migrations, Docker Compose, and CI.
