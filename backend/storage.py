from contextlib import closing, contextmanager
from io import BytesIO

from botocore.exceptions import BotoCoreError, ClientError
from flask import send_file, send_from_directory
from werkzeug.exceptions import NotFound


class LocalStorage:
    def __init__(self, folder):
        self.folder = folder
        self.folder.mkdir(exist_ok=True)

    def key_for(self, user_id, name):
        return name

    def save(self, name, file):
        path = self.folder / name
        file.save(path)
        return path.stat().st_size

    def download(self, name, filename):
        return send_from_directory(
            self.folder, name, as_attachment=True, download_name=filename
        )

    def delete(self, name):
        (self.folder / name).unlink(missing_ok=True)


class S3Storage:
    def __init__(self, client, bucket):
        self.client = client
        self.bucket = bucket

    def key_for(self, user_id, name):
        return f"users/{user_id}/{name}"

    def save(self, name, file):
        # Flask limits uploads to 5 MiB, so one request can send the whole file.
        content = file.read()
        with s3_request():
            self.client.put_object(Bucket=self.bucket, Key=name, Body=content)
        return len(content)

    def download(self, name, filename):
        with s3_request():
            obj = self.client.get_object(Bucket=self.bucket, Key=name)
            with closing(obj["Body"]) as body:
                content = BytesIO(body.read())

        return send_file(
            content,
            as_attachment=True,
            download_name=filename,
            etag=obj.get("ETag", "").strip('"') or False,
            last_modified=obj.get("LastModified"),
        )

    def delete(self, name):
        with s3_request():
            self.client.delete_object(Bucket=self.bucket, Key=name)


@contextmanager
def s3_request():
    try:
        yield
    except ClientError as error:
        if error.response["Error"]["Code"] == "NoSuchKey":
            raise NotFound() from error
        raise OSError("S3 request failed") from error
    except BotoCoreError as error:
        raise OSError("S3 request failed") from error
