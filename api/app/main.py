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

from datetime import date, datetime

import os
import boto3
from boto3.dynamodb.conditions import Key
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db.session import get_session
from app.identity import current_user, user_roles, require_roles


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


@app.get("/me")
def me(user: dict = Depends(current_user), db: Session = Depends(get_session)):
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

_FIND_LEARNER_SQL = text(
    "SELECT user_id FROM users WHERE email = :email"
)

_ASSIGN_SQL = text(
    """
    INSERT INTO enrollments (user_id, course_id, assigned_by, due_date)
    VALUES (:user_id, :course_id, :assigned_by, :due_date)
    RETURNING enrollment_id, user_id, course_id, status, assigned_by, assigned_at, due_date
    """
)

@app.get("/me/enrollments")
def my_enrollments(
    user: dict = Depends(current_user),
    db: Session = Depends(get_session),
):
    rows = [dict(row) for row in db.execute(_MY_ENROLLMENTS_SQL, {"user_id": user["sub"]}).mappings()]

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

@app.post("/enrollments", status_code=201)
def post_enrollments(
    body: dict,
    user: dict = Depends(require_roles("manager", "admin")),
    db: Session = Depends(get_session),
):
    # The learner and the course come from the request body. `user` is the
    # MANAGER (the caller), only used for assigned_by.
    email = body.get("email")
    course_id = body.get("course_id")
    due_date_text = body.get("due_date")

    if not email or not course_id or not due_date_text:
        raise HTTPException(status_code=400, detail="email, course_id and due_date are required")

    try:
        due_date = date.fromisoformat(due_date_text)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="due_date must be a date like 2027-01-31")

    if due_date <= date.today():
        raise HTTPException(status_code=400, detail="due_date must be in the future")

    # The course must exist in the DynamoDB catalog.
    result = _catalog.query(KeyConditionExpression=Key("course_id").eq(course_id))
    if not result.get("Items", []):
        raise HTTPException(status_code=400, detail="course not found")

    result = db.execute(_FIND_LEARNER_SQL, {"email": email})

    learners = []
    for row in result.mappings():
        learners.append(dict(row))

    if not learners:
        raise HTTPException(status_code=400, detail="No user with that email")

    learner_id = learners[0]["user_id"]

    try:
        result = db.execute(_ASSIGN_SQL, {
            "user_id": learner_id,
            "course_id": course_id,
            "assigned_by": user["sub"],
            "due_date": due_date,
        })
        created = dict(result.mappings().first())
        db.commit()
    except IntegrityError as e:
        db.rollback()
        # Only the unique (user_id, course_id) constraint means "already
        # assigned". Any other integrity error (for example a manager with no
        # users row, so assigned_by breaks its foreign key) is a real error.
        if "uq_enrollment_user_course" in str(e.orig):
            raise HTTPException(status_code=409, detail="This course is already assigned to that user")
        raise

    return created





