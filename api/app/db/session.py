"""Database connection for the API.

Flow: secret ARN (env var) -> Secrets Manager -> username + password
      + DB_HOST, DB_PORT, DB_NAME (env vars) -> SQLAlchemy engine -> one session per request.
"""
import json
import os
from functools import lru_cache

import boto3
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker
from urllib3 import response


def _get_db_credentials() -> dict:
    client = boto3.client("secretsmanager")
    response = client.get_secret_value(SecretId=os.environ["DB_SECRET_ARN"])
    secret = json.loads(response["SecretString"])
    return {"username": secret["username"], "password": secret["password"]}


@lru_cache(maxsize=1)
def _get_session_factory() -> sessionmaker:
    """Build the engine once per process, the first time a request needs the database."""
    creds = _get_db_credentials()
    url = URL.create(
        "postgresql+psycopg2",
        username=creds["username"],
        password=creds["password"],
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        database=os.environ["DB_NAME"],
    )
    # pool_pre_ping checks a pooled connection before using it, so a connection
    # Aurora closed (scale-down, failover) is replaced instead of failing the request.
    engine = create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)
    return sessionmaker(bind=engine)


def get_session():
    """FastAPI dependency: one session per request, always closed afterwards."""
    session = _get_session_factory()()
    try:
        yield session
    finally:
        session.close()