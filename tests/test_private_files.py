import re
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.application import create_app
from backend.models import ActivityLog, File, User, db


FILENAME = "notes.txt"
FILE_CONTENT = b"Private CloudBox notes\n"
PASSWORD = "test-password-123"


class PrivateFileWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.upload_folder = Path(self.enterContext(TemporaryDirectory())) / "uploads"
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "private-file-workflow-tests",
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "UPLOAD_FOLDER": self.upload_folder,
        })

        with self.app.app_context():
            db.create_all()
            self.addCleanup(db.engine.dispose)

    def csrf_token(self, client, path):
        page = client.get(path)
        self.assertEqual(page.status_code, 200)
        tokens = re.findall(rb'name="csrf_token" value="([^"]+)"', page.data)
        self.assertTrue(tokens, f"Missing CSRF token on {path}")
        return tokens[0].decode()

    def signed_in_client(self, username):
        client = self.app.test_client()
        credentials = {"username": username, "password": PASSWORD}

        registration = client.post("/register", data={
            **credentials,
            "csrf_token": self.csrf_token(client, "/register"),
        })
        self.assertEqual(registration.status_code, 302)
        self.assertEqual(registration.location, "/login")

        login = client.post("/login", data={
            **credentials,
            "csrf_token": self.csrf_token(client, "/login"),
        })
        self.assertEqual(login.status_code, 302)
        self.assertEqual(login.location, "/")
        return client

    def upload_file(self, client):
        response = client.post("/", data={
            "file": (BytesIO(FILE_CONTENT), FILENAME),
            "csrf_token": self.csrf_token(client, "/"),
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"File uploaded successfully.", response.data)
        self.assertIn(FILENAME.encode(), response.data)
        self.assertIn(b"Uploaded", response.data)

        with self.app.app_context():
            uploaded_file = File.query.one()
            return uploaded_file.id, self.upload_folder / uploaded_file.stored_name

    def test_owner_can_upload_download_and_delete_with_activity(self):
        owner = self.signed_in_client("owner")
        file_id, stored_path = self.upload_file(owner)
        self.assertEqual(stored_path.read_bytes(), FILE_CONTENT)

        with owner.get(f"/download/{file_id}") as download:
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download.data, FILE_CONTENT)
            self.assertEqual(
                download.headers["Content-Disposition"],
                f"attachment; filename={FILENAME}",
            )

        dashboard = owner.post(f"/delete/{file_id}", data={
            "csrf_token": self.csrf_token(owner, "/"),
        }, follow_redirects=True)
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"File deleted successfully.", dashboard.data)
        self.assertIn(b"No files uploaded yet.", dashboard.data)
        self.assertIn(b"Downloaded", dashboard.data)
        self.assertIn(b"Deleted", dashboard.data)
        self.assertFalse(stored_path.exists())
        self.assertEqual(owner.get(f"/download/{file_id}").status_code, 404)

        with self.app.app_context():
            self.assertIsNone(db.session.get(File, file_id))
            owner_id = User.query.filter_by(username="owner").one().id
            activities = ActivityLog.query.order_by(ActivityLog.id).all()
            self.assertEqual(
                [(entry.user_id, entry.action, entry.filename) for entry in activities],
                [
                    (owner_id, "Uploaded", FILENAME),
                    (owner_id, "Downloaded", FILENAME),
                    (owner_id, "Deleted", FILENAME),
                ],
            )

    def test_other_account_cannot_see_download_or_delete_private_file(self):
        owner = self.signed_in_client("owner")
        other_user = self.signed_in_client("other_user")
        file_id, stored_path = self.upload_file(owner)

        dashboard = other_user.get("/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotIn(FILENAME.encode(), dashboard.data)
        self.assertIn(b"No recent activity.", dashboard.data)
        self.assertEqual(other_user.get(f"/download/{file_id}").status_code, 404)

        deletion = other_user.post(f"/delete/{file_id}", data={
            "csrf_token": self.csrf_token(other_user, "/"),
        })
        self.assertEqual(deletion.status_code, 404)
        self.assertEqual(stored_path.read_bytes(), FILE_CONTENT)

        with self.app.app_context():
            self.assertIsNotNone(db.session.get(File, file_id))
            activity = ActivityLog.query.one()
            self.assertEqual(activity.action, "Uploaded")

    def test_signed_out_visitor_is_redirected_to_login(self):
        owner = self.signed_in_client("owner")
        file_id, _ = self.upload_file(owner)
        visitor = self.app.test_client()

        for path in ("/", f"/download/{file_id}"):
            with self.subTest(path=path):
                response = visitor.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.location, "/login")

        delete = visitor.post(f"/delete/{file_id}", data={
            "csrf_token": self.csrf_token(visitor, "/login"),
        })
        self.assertEqual(delete.status_code, 302)
        self.assertEqual(delete.location, "/login")

    def test_upload_requires_csrf_token(self):
        owner = self.signed_in_client("owner")
        response = owner.post("/", data={"file": (BytesIO(FILE_CONTENT), FILENAME)})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.upload_folder.iterdir()), [])

        with self.app.app_context():
            self.assertEqual(File.query.count(), 0)
            self.assertEqual(ActivityLog.query.count(), 0)
