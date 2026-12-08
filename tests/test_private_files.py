import re
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

import boto3
from botocore.response import StreamingBody
from botocore.stub import Stubber
from sqlalchemy.exc import SQLAlchemyError

from backend.application import create_app
from backend.models import ActivityLog, File, User, db


FILENAME = "notes.txt"
FILE_CONTENT = b"Private CloudBox notes\n"
PASSWORD = "test-password-123"


class FileWorkflowTestCase(unittest.TestCase):
    def setUp(self):
        self.upload_folder = Path(self.enterContext(TemporaryDirectory())) / "uploads"
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "private-file-workflow-tests",
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "UPLOAD_FOLDER": self.upload_folder,
            **self.storage_config(),
        })

        with self.app.app_context():
            db.create_all()
            self.addCleanup(db.engine.dispose)

    def storage_config(self):
        return {}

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

    def post_upload(self, client):
        return client.post("/", data={
            "file": (BytesIO(FILE_CONTENT), FILENAME),
            "csrf_token": self.csrf_token(client, "/"),
        }, follow_redirects=True)

    def upload_file(self, client):
        response = self.post_upload(client)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"File uploaded successfully.", response.data)
        self.assertIn(FILENAME.encode(), response.data)
        self.assertIn(b"Uploaded", response.data)

        with self.app.app_context():
            uploaded_file = File.query.one()
            self.assertEqual(uploaded_file.file_size, len(FILE_CONTENT))
            return uploaded_file.id, uploaded_file.stored_name

    def post_delete(self, client, file_id):
        return client.post(f"/delete/{file_id}", data={
            "csrf_token": self.csrf_token(client, "/"),
        }, follow_redirects=True)


class PrivateFileWorkflowTests(FileWorkflowTestCase):
    def test_owner_can_upload_download_and_delete_with_activity(self):
        owner = self.signed_in_client("owner")
        file_id, stored_name = self.upload_file(owner)
        stored_path = self.upload_folder / stored_name
        self.assertEqual(stored_path.read_bytes(), FILE_CONTENT)

        with owner.get(f"/download/{file_id}") as download:
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download.data, FILE_CONTENT)
            self.assertEqual(
                download.headers["Content-Disposition"],
                f"attachment; filename={FILENAME}",
            )

        dashboard = self.post_delete(owner, file_id)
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
        file_id, stored_name = self.upload_file(owner)

        dashboard = other_user.get("/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotIn(FILENAME.encode(), dashboard.data)
        self.assertIn(b"No recent activity.", dashboard.data)
        self.assertEqual(other_user.get(f"/download/{file_id}").status_code, 404)

        deletion = other_user.post(f"/delete/{file_id}", data={
            "csrf_token": self.csrf_token(other_user, "/"),
        })
        self.assertEqual(deletion.status_code, 404)
        self.assertEqual((self.upload_folder / stored_name).read_bytes(), FILE_CONTENT)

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


class S3FileWorkflowTests(FileWorkflowTestCase):
    def storage_config(self):
        self.object_id = UUID(int=1)
        self.object_params = {
            "Bucket": "cloudbox-test-bucket",
            "Key": f"users/1/{self.object_id.hex}.txt",
        }
        client = boto3.Session(
            aws_access_key_id="test",
            aws_secret_access_key="test",
            region_name="us-east-1",
        ).client("s3")
        self.addCleanup(client.close)
        self.stubber = self.enterContext(Stubber(client))
        self.addCleanup(self.stubber.assert_no_pending_responses)
        self.enterContext(patch("backend.application.boto3.client", return_value=client))
        return {"STORAGE_BACKEND": "s3", "S3_BUCKET": self.object_params["Bucket"]}

    def expect_upload(self):
        self.stubber.add_response(
            "put_object", {}, expected_params={**self.object_params, "Body": FILE_CONTENT}
        )

    def upload_to_s3(self, owner):
        self.expect_upload()
        with patch("backend.files.uuid4", return_value=self.object_id):
            file_id, stored_name = self.upload_file(owner)
        self.assertEqual(stored_name, self.object_params["Key"])
        return file_id

    def test_private_file_workflow_uses_s3(self):
        owner = self.signed_in_client("owner")
        other_user = self.signed_in_client("other_user")
        file_id = self.upload_to_s3(owner)
        self.assertFalse(self.upload_folder.exists())

        self.assertEqual(other_user.get(f"/download/{file_id}").status_code, 404)
        self.assertEqual(self.post_delete(other_user, file_id).status_code, 404)

        body = BytesIO(FILE_CONTENT)
        self.stubber.add_response("get_object", {
            "Body": StreamingBody(body, len(FILE_CONTENT)),
        }, expected_params=self.object_params)
        with owner.get(f"/download/{file_id}") as download:
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download.data, FILE_CONTENT)
            self.assertEqual(
                download.headers["Content-Disposition"],
                f"attachment; filename={FILENAME}",
            )
        self.assertTrue(body.closed)

        self.stubber.add_response("delete_object", {}, expected_params=self.object_params)
        self.assertIn(b"File deleted successfully.", self.post_delete(owner, file_id).data)
        with self.app.app_context():
            self.assertIsNone(db.session.get(File, file_id))
            activities = ActivityLog.query.order_by(ActivityLog.id).all()
            self.assertEqual([entry.action for entry in activities], [
                "Uploaded", "Downloaded", "Deleted",
            ])

    def test_failed_s3_delete_can_be_retried(self):
        owner = self.signed_in_client("owner")
        file_id = self.upload_to_s3(owner)
        self.stubber.add_client_error(
            "delete_object", service_error_code="AccessDenied", http_status_code=403,
            expected_params=self.object_params,
        )

        with self.assertLogs(self.app.logger, level="ERROR"):
            response = self.post_delete(owner, file_id)
        self.assertIn(b"File deletion failed.", response.data)
        with self.app.app_context():
            self.assertIsNotNone(db.session.get(File, file_id))
            self.assertEqual(ActivityLog.query.one().action, "Uploaded")

        self.stubber.add_response("delete_object", {}, expected_params=self.object_params)
        self.assertIn(b"File deleted successfully.", self.post_delete(owner, file_id).data)

    def test_uploads_are_grouped_by_user(self):
        owner = self.signed_in_client("owner")
        other_user = self.signed_in_client("other_user")
        self.expect_upload()
        second_key = f"users/2/{self.object_id.hex}.txt"
        self.stubber.add_response("put_object", {}, expected_params={
            **self.object_params, "Key": second_key, "Body": FILE_CONTENT,
        })

        with patch("backend.files.uuid4", return_value=self.object_id):
            for client in (owner, other_user):
                self.assertIn(b"File uploaded successfully.", self.post_upload(client).data)

        with self.app.app_context():
            files = File.query.order_by(File.user_id).all()
            self.assertEqual([file.stored_name for file in files], [
                self.object_params["Key"], second_key,
            ])

    def test_existing_s3_file_uses_its_original_key(self):
        owner = self.signed_in_client("owner")
        original_key = f"{self.object_id.hex}.txt"
        with self.app.app_context():
            file = File(
                filename=FILENAME, stored_name=original_key, file_size=len(FILE_CONTENT),
                file_type="txt", user_id=User.query.filter_by(username="owner").one().id,
            )
            db.session.add(file)
            db.session.commit()
            file_id = file.id

        params = {**self.object_params, "Key": original_key}
        self.stubber.add_response("get_object", {
            "Body": StreamingBody(BytesIO(FILE_CONTENT), len(FILE_CONTENT)),
        }, expected_params=params)
        self.stubber.add_response("delete_object", {}, expected_params=params)

        with owner.get(f"/download/{file_id}") as download:
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download.data, FILE_CONTENT)
        self.assertIn(b"File deleted successfully.", self.post_delete(owner, file_id).data)

    def test_s3_upload_is_cleaned_up_when_database_write_fails(self):
        owner = self.signed_in_client("owner")
        self.expect_upload()
        self.stubber.add_response("delete_object", {}, expected_params=self.object_params)

        with (
            patch("backend.files.uuid4", return_value=self.object_id),
            patch.object(db.session, "commit", side_effect=SQLAlchemyError("test failure")),
            self.assertLogs(self.app.logger, level="ERROR"),
        ):
            response = self.post_upload(owner)

        self.assertIn(b"File upload failed.", response.data)
        with self.app.app_context():
            self.assertEqual(File.query.count(), 0)
            self.assertEqual(ActivityLog.query.count(), 0)
