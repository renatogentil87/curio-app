# Curio API — minimal FastAPI application.
#
# This is the API tier. Its whole job (eventually) is orchestration: take an HTTP
# request, call the right data store, return JSON. For now it does the smallest
# useful thing: a health check (what the load balancer pings to decide the
# container is alive) and a stub course lookup (so we can see the shape of a real
# endpoint before wiring DynamoDB).
#
# Run locally:  uvicorn app.main:app --reload --port 8000
# Then open:    http://localhost:8000/health   and   http://localhost:8000/docs

import os
import boto3
from boto3.dynamodb.conditions import Key
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.db.session import get_session
from app.identity import current_user, user_roles


# `app` is the application object. uvicorn (the web server) looks for it by the
# import path "app.main:app" — i.e. the `app` variable in this file (app/main.py).
# The title/version just show up in the auto-generated docs at /docs.
# Docs are off in the container. The API is internal only, but there is no reason
# to publish its schema. For local work, run with ENABLE_DOCS=true to get /docs.
_docs = os.environ.get("ENABLE_DOCS", "false").lower() == "true"
app = FastAPI(
    title="Curio API",
    version="0.1.0",
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
@app.get("/health")
def health():
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Course lookup (STUB)
# ---------------------------------------------------------------------------
# `{course_id}` in the path is a path parameter; FastAPI passes it in as the
# `course_id` argument, typed as a string.
CATALOG_TABLE = os.environ["CATALOG_TABLE"]
_dynamodb = boto3.resource("dynamodb")
_catalog = _dynamodb.Table(CATALOG_TABLE)


# ---------------------------------------------------------------------------
# Who am I
# ---------------------------------------------------------------------------
# Every route below needs `user: dict = Depends(current_user)`: without a
# verified identity the request gets 401 before the route runs. /health is the
# only route without it, so the target group health checks keep working.
@app.get("/me")
def me(user: dict = Depends(current_user), db: Session = Depends(get_session)):
    # Only the stable user ID and the roles. Nothing else about the person.
    # Roles come from Aurora (users.role), not the token.
    return {"sub": user["sub"], "roles": user_roles(db, user["sub"])}


@app.get("/courses/{course_id}")
def get_course(course_id: str, user: dict = Depends(current_user)):
    result = _catalog.query(
        KeyConditionExpression=Key("course_id").eq(course_id)
    )
    items = result.get("Items", [])
    if not items:
        raise HTTPException(status_code=404, detail="course not found")

    return items[0]


@app.get("/courses")
def list_courses(category: str, user: dict = Depends(current_user)):
    # Query the GSI named "category" (PK category, SK course_id).
    result = _catalog.query(
        IndexName="category",
        KeyConditionExpression=Key("category").eq(category),
    )
    # An empty list is a valid answer ("no courses in this category"):
    # return [] with 200, never an error.
    return result.get("Items", [])



# ---------------------------------------------------------------------------
# My assigned courses (Aurora)
# ---------------------------------------------------------------------------
# enrollments.user_id holds the Cognito `sub`, so the caller only ever sees
# their own rows. The value goes in as a bound parameter (:user_id), never
# formatted into the SQL string, so it can't be used for SQL injection.
#
# Order: overdue first (past due and not completed), then by due date, then
# courses with no due date last.
_MY_ENROLLMENTS_SQL = text(
    """
    SELECT enrollment_id,
           course_id,
           status,
           assigned_at,
           due_date,
           completed_at,
           (due_date < now() AND completed_at IS NULL) AS overdue
    FROM enrollments
    WHERE user_id = :user_id
    ORDER BY overdue DESC, due_date ASC NULLS LAST
    """
)


@app.get("/me/enrollments")
def my_enrollments(
    user: dict = Depends(current_user),
    db: Session = Depends(get_session),
):
    rows = [dict(row) for row in db.execute(_MY_ENROLLMENTS_SQL, {"user_id": user["sub"]}).mappings()]

    # Aurora only knows the course_id. The title and category live in the
    # DynamoDB catalog, so look each distinct course up once (one Query per
    # course, the same call GET /courses/{id} makes). A course missing from the
    # catalog still comes back, with title and category set to None.
    courses = {}
    for course_id in {row["course_id"] for row in rows}:
        items = _catalog.query(KeyConditionExpression=Key("course_id").eq(course_id)).get("Items", [])
        courses[course_id] = items[0] if items else {}

    for row in rows:
        course = courses[row["course_id"]]
        row["title"] = course.get("title")
        row["category"] = course.get("category")

    # A user with no assignments gets [] with 200, the same rule as /courses.
    # FastAPI turns the datetime values into ISO 8601 strings in the JSON.
    return rows
