import os

from dotenv import load_dotenv
from sqlalchemy import URL

from backend.application import create_app
from backend.models import db as db

load_dotenv()

app = create_app({
    "SQLALCHEMY_DATABASE_URI": URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME")
    ),
    "SECRET_KEY": os.getenv("SECRET_KEY"),
    "STORAGE_BACKEND": os.getenv("STORAGE_BACKEND", "local"),
    "S3_BUCKET": os.getenv("S3_BUCKET"),
})


if __name__ == "__main__":
    app.run(debug=True)
