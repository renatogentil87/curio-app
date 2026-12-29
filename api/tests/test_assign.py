"""Tests for POST /enrollments (a manager or admin assigns a course).

The database is a fake that answers the three queries this route makes: the
caller's role (require_roles), the learner lookup by email, and the INSERT.
The DynamoDB catalog is the FakeCatalog from conftest.py. Nothing calls AWS.
"""
from datetime import date, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

import app.main as main
from app.db.session import get_session

FUTURE = (date.today() + timedelta(days=30)).isoformat()


class Result:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def __iter__(self):
        return iter(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None


class FakeDb:
    def __init__(self, caller_role="manager", learners=None, insert_error=None):
        self.caller_role = caller_role
        self.learners = {"learnera@example.com": "learner-sub-1"} if learners is None else learners
        self.insert_error = insert_error
        self.inserted, self.committed, self.rolled_back = None, False, False

    def execute(self, sql, params):
        sql = str(sql)
        if "SELECT role FROM users" in sql:
            return Result([{"role": self.caller_role}] if self.caller_role else [])
        if "WHERE email" in sql:
            sub = self.learners.get(params["email"])
            return Result([{"user_id": sub}] if sub else [])
        if "INSERT INTO enrollments" in sql:
            if self.insert_error:
                raise IntegrityError("INSERT", params, Exception(self.insert_error))
            self.inserted = params
            return Result([{"enrollment_id": 7, "status": "assigned", **params}])
        raise AssertionError(f"unexpected SQL: {sql}")

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


@pytest.fixture
def db():
    fake = FakeDb()
    main.app.dependency_overrides[get_session] = lambda: fake
    yield fake
    main.app.dependency_overrides.clear()


def body(**overrides):
    b = {"email": "learnera@example.com", "course_id": "c-net-101", "due_date": FUTURE}
    b.update(overrides)
    return b


def test_manager_assigns_a_course(client, auth, db):
    r = client.post("/enrollments", json=body(), headers=auth(claims={"sub": "manager-sub"}))
    assert r.status_code == 201
    assert db.committed
    # The learner comes from the body; the manager is only assigned_by.
    assert db.inserted == {
        "user_id": "learner-sub-1",
        "course_id": "c-net-101",
        "assigned_by": "manager-sub",
        "due_date": date.fromisoformat(FUTURE),
    }
    assert r.json()["enrollment_id"] == 7


def test_admin_can_assign(client, auth, db):
    db.caller_role = "admin"
    assert client.post("/enrollments", json=body(), headers=auth()).status_code == 201


@pytest.mark.parametrize("role", ["learner", "instructor", None])
def test_other_roles_get_403(client, auth, db, role):
    db.caller_role = role
    assert client.post("/enrollments", json=body(), headers=auth()).status_code == 403
    assert db.inserted is None


def test_no_identity_is_401(client, db):
    assert client.post("/enrollments", json=body()).status_code == 401


@pytest.mark.parametrize("missing", ["email", "course_id", "due_date"])
def test_missing_field_is_400(client, auth, db, missing):
    b = body()
    del b[missing]
    assert client.post("/enrollments", json=b, headers=auth()).status_code == 400


@pytest.mark.parametrize("due", ["31/01/2027", "tomorrow", date.today().isoformat(),
                                 (date.today() - timedelta(days=1)).isoformat()])
def test_bad_or_past_due_date_is_400(client, auth, db, due):
    assert client.post("/enrollments", json=body(due_date=due), headers=auth()).status_code == 400
    assert db.inserted is None


def test_unknown_course_is_400(client, auth, db):
    r = client.post("/enrollments", json=body(course_id="c-nope"), headers=auth())
    assert r.status_code == 400
    assert db.inserted is None


def test_unknown_learner_is_400(client, auth, db):
    r = client.post("/enrollments", json=body(email="nobody@example.com"), headers=auth())
    assert r.status_code == 400
    assert db.inserted is None


def test_already_assigned_is_409(client, auth, db):
    db.insert_error = 'duplicate key value violates unique constraint "uq_enrollment_user_course"'
    r = client.post("/enrollments", json=body(), headers=auth())
    assert r.status_code == 409
    assert db.rolled_back and not db.committed


def test_other_integrity_error_is_not_reported_as_duplicate(client, auth, db):
    # For example assigned_by breaking its foreign key: a real error, not 409.
    db.insert_error = 'violates foreign key constraint "fk_enrollments_assigned_by"'
    with pytest.raises(IntegrityError):
        client.post("/enrollments", json=body(), headers=auth())
    assert db.rolled_back
