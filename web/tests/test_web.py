import pytest
from cryptography.hazmat.primitives.asymmetric import ec

PAGES = ["/courses", "/courses?category=Networking", "/courses/c-net-101"]


# ---------- Public pages: no sign-in, nothing personal ----------

def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_landing_page_is_public_and_lists_subjects(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Learning that fits your work" in r.text
    for subject in ("Networking", "Security", "Programming"):
        assert subject in r.text
    assert 'action="/logout"' not in r.text


def test_no_environment_label_by_default(client):
    r = client.get("/")
    assert 'class="env"' not in r.text
    assert ">dev<" not in r.text


def test_environment_label_comes_from_setting(client, monkeypatch):
    import app.main as main

    monkeypatch.setitem(main.templates.env.globals, "env_label", "stage")
    r = client.get("/")
    assert '<span class="env" title="Environment">stage</span>' in r.text

    monkeypatch.setitem(main.templates.env.globals, "env_label", "<b>x</b>")
    r = client.get("/")
    assert "<b>x</b>" not in r.text


def test_signed_out_page_is_public(client):
    r = client.get("/signed-out")
    assert r.status_code == 200
    assert "Enjoy your break" in r.text
    assert 'action="/logout"' not in r.text


def test_public_pages_never_call_the_api(client, fake_api):
    client.get("/")
    client.get("/signed-out")
    assert fake_api.received == []


# ---------- Sign-in and sign-out ----------

def test_sign_in_sends_signed_in_user_to_their_trainings(client):
    r = client.get("/sign-in", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/my-trainings"


def test_logout_expires_every_alb_cookie_shard_and_goes_to_cognito(client):
    r = client.post("/logout", follow_redirects=False)
    assert r.status_code == 303
    location = r.headers["location"]
    assert location.startswith("https://test-domain.auth.ca-central-1.amazoncognito.com/logout?")
    assert "client_id=test-client" in location
    assert "logout_uri=" in location and "redirect_uri" not in location
    cookies = r.headers.get_list("set-cookie")
    for i in range(4):
        assert any(c.startswith(f"AWSELBAuthSessionCookie-{i}=") and "Max-Age=0" in c and "Path=/" in c
                   for c in cookies)


def test_logout_is_post_only(client):
    assert client.get("/logout").status_code == 405


# ---------- Signed-in pages ----------

@pytest.mark.parametrize("path", PAGES)
def test_pages_need_a_verified_identity(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", PAGES)
def test_forged_identity_is_401(client, signed_in, path):
    other = ec.generate_private_key(ec.SECP256R1())
    assert client.get(path, headers=signed_in(key=other)).status_code == 401
    assert client.get(path, headers=signed_in(signer="arn:evil")).status_code == 401


def test_signed_in_page_shows_user_and_sign_out(client, signed_in):
    r = client.get("/courses", headers=signed_in())
    assert r.status_code == 200
    assert "Lea" in r.text
    assert 'action="/logout"' in r.text
    assert r.headers["cache-control"] == "no-store"


def test_display_name_falls_back_and_never_shows_none(client, signed_in):
    r = client.get("/courses", headers=signed_in(claims={"sub": "u2", "username": "test-learner"}))
    assert "test-learner" in r.text
    assert ">None<" not in r.text


def test_search_shows_courses(client, signed_in):
    r = client.get("/courses?category=Networking", headers=signed_in())
    assert r.status_code == 200
    assert "VPC Basics" in r.text


def test_unknown_category_is_400(client, signed_in, fake_api):
    assert client.get("/courses?category=Cooking", headers=signed_in()).status_code == 400
    assert page_calls(fake_api) == []


def test_course_page(client, signed_in):
    assert client.get("/courses/c-net-101", headers=signed_in()).status_code == 200


def test_unknown_course_is_404(client, signed_in):
    assert client.get("/courses/nope", headers=signed_in()).status_code == 404


# ---------- The web-to-API hop ----------

def test_identity_reaches_the_api_through_the_internal_alb(client, signed_in, fake_api):
    headers = signed_in()
    client.get("/courses?category=Networking", headers=headers)
    client.get("/courses/c-net-101", headers=headers)
    token = headers["x-amzn-oidc-data"]
    assert page_calls(fake_api) == [("/courses", token), ("/courses/c-net-101", token)]


@pytest.mark.parametrize("path", ["/courses?category=Networking", "/courses/c-net-101"])
def test_api_refusing_identity_is_shown_as_sign_in_not_outage(client, signed_in, fake_api, path):
    fake_api.mode = "401"
    r = client.get(path, headers=signed_in())
    assert r.status_code == 401
    assert "sign in again" in r.text


@pytest.mark.parametrize("mode", ["500", "timeout"])
@pytest.mark.parametrize("path", ["/courses?category=Networking", "/courses/c-net-101"])
def test_api_failures_are_503(client, signed_in, fake_api, mode, path):
    fake_api.mode = mode
    assert client.get(path, headers=signed_in()).status_code == 503


# ---------- Your trainings (the signed-in home page) ----------

def test_my_trainings_needs_a_verified_identity(client):
    assert client.get("/my-trainings").status_code == 401


def test_my_trainings_shows_the_three_tabs_with_counts(client, signed_in):
    r = client.get("/my-trainings", headers=signed_in())
    assert r.status_code == 200
    assert "Welcome back, Lea" in r.text
    for tab in ("Assigned", "Overdue", "Completed"):
        assert tab in r.text
    for key in ("assigned", "overdue", "completed"):
        assert f'href="?tab={key}"' in r.text
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("tab,empty_text", [
    ("assigned", "Nothing assigned right now"),
    ("overdue", "all caught up"),
    ("completed", "No completed trainings yet"),
])
def test_each_tab_shows_its_own_empty_state(client, signed_in, tab, empty_text):
    r = client.get(f"/my-trainings?tab={tab}", headers=signed_in())
    assert empty_text in r.text
    assert f'href="?tab={tab}" aria-current="page"' in r.text


def test_unknown_tab_falls_back_to_assigned(client, signed_in):
    r = client.get("/my-trainings?tab=<script>", headers=signed_in())
    assert r.status_code == 200
    assert 'href="?tab=assigned" aria-current="page"' in r.text
    assert "<script>" not in r.text


def test_keyword_search_is_shown_but_disabled_until_opensearch(client, signed_in):
    r = client.get("/my-trainings", headers=signed_in())
    assert 'id="q"' in r.text and "Coming soon" in r.text
    assert 'placeholder="Search trainings by title or topic" disabled' in r.text
    # The working way to find courses is still there.
    assert 'href="/courses?category=Networking"' in r.text


def test_my_trainings_calls_the_api_with_the_identity(client, signed_in, fake_api):
    client.get("/my-trainings", headers=signed_in())
    assert len(page_calls(fake_api)) == 1
    path, identity = page_calls(fake_api)[0]
    assert path == "/me/enrollments"
    assert identity  # the signed token was forwarded


ENROLLMENTS = [
    {"course_id": "c-net-101", "title": "Networking Fundamentals", "category": "Networking",
     "status": "assigned", "due_date": "2020-01-01T00:00:00+00:00", "completed_at": None, "overdue": True},
    {"course_id": "c-sec-101", "title": "Security Basics", "category": "Security",
     "status": "assigned", "due_date": "2099-01-01T00:00:00+00:00", "completed_at": None, "overdue": False},
    {"course_id": "c-py-101", "title": "Python for Ops", "category": "Programming",
     "status": "completed", "due_date": "2020-01-01T00:00:00+00:00",
     "completed_at": "2019-12-20T00:00:00+00:00", "overdue": False},
]


@pytest.mark.parametrize("tab,shown,hidden", [
    ("assigned", "Security Basics", "Networking Fundamentals"),
    ("overdue", "Networking Fundamentals", "Security Basics"),
    ("completed", "Python for Ops", "Security Basics"),
])
def test_enrollments_land_in_the_right_tab(client, signed_in, fake_api, tab, shown, hidden):
    fake_api.enrollments = ENROLLMENTS
    r = client.get(f"/my-trainings?tab={tab}", headers=signed_in())
    assert r.status_code == 200
    assert shown in r.text and hidden not in r.text
    # Each tab count shows one.
    for key in ("assigned", "overdue", "completed"):
        assert f'<span class="count count-{key}">1</span>' in r.text


def test_completed_but_past_due_is_not_overdue(client, signed_in, fake_api):
    fake_api.enrollments = [ENROLLMENTS[2]]
    r = client.get("/my-trainings?tab=overdue", headers=signed_in())
    assert "all caught up" in r.text


@pytest.mark.parametrize("mode,status", [("500", 503), ("timeout", 503), ("401", 401)])
def test_api_failure_still_renders_the_page_with_an_error(client, signed_in, fake_api, mode, status):
    fake_api.mode = mode
    r = client.get("/my-trainings", headers=signed_in())
    assert r.status_code == status
    assert "We couldn't load your trainings." in r.text
    assert "Your trainings" in r.text


def test_signed_in_header_links_home_to_trainings(client, signed_in):
    r = client.get("/courses", headers=signed_in())
    assert '<a class="brand" href="/my-trainings">' in r.text
    assert 'href="/my-trainings"' in r.text and "Your trainings" in r.text


def test_public_pages_logo_still_goes_to_landing(client):
    assert '<a class="brand" href="/">' in client.get("/").text


# ---------- Header roles: from the API's /me (Aurora), not the token ----------

def page_calls(fake_api):
    """API calls a page made, without the header's /me role lookup."""
    return [c for c in fake_api.received if c[0] != "/me"]


def test_header_shows_roles_from_the_api(client, signed_in, fake_api):
    fake_api.roles = ["admin"]
    r = client.get("/my-trainings", headers=signed_in())
    assert '<span class="badge badge-blue">admin</span>' in r.text
    me_calls = [c for c in fake_api.received if c[0] == "/me"]
    assert len(me_calls) == 1 and me_calls[0][1]  # the signed token was forwarded


def test_header_says_no_role_when_the_user_has_none(client, signed_in, fake_api):
    fake_api.roles = []
    assert "no role" in client.get("/my-trainings", headers=signed_in()).text


def test_header_hides_roles_when_the_api_fails(client, signed_in, fake_api):
    fake_api.mode = "500"
    r = client.get("/my-trainings", headers=signed_in())
    assert "no role" not in r.text
    assert 'aria-label="Roles"' not in r.text


# ---------- Assign a course (managers and admins) ----------

SAME_SITE = {"origin": "http://testserver"}
FORM = {"email": "learnera@example.com", "course_id": "c-net-101", "due_date": "2099-01-31"}


@pytest.mark.parametrize("role", ["manager", "admin"])
def test_assign_page_for_managers_and_admins(client, signed_in, fake_api, role):
    fake_api.roles = [role]
    r = client.get("/assign", headers=signed_in())
    assert r.status_code == 200
    assert 'name="email"' in r.text and 'value="c-net-101"' in r.text  # the form and the course picker
    assert 'href="/assign"' in r.text                                   # the header link


def test_assign_page_is_403_for_learners_and_hides_the_link(client, signed_in, fake_api):
    fake_api.roles = ["learner"]
    r = client.get("/assign", headers=signed_in())
    assert r.status_code == 403
    assert 'name="email"' not in r.text
    assert 'href="/assign"' not in client.get("/my-trainings", headers=signed_in()).text


def test_assign_page_is_503_when_roles_cant_be_checked(client, signed_in, fake_api):
    fake_api.mode = "500"
    assert client.get("/assign", headers=signed_in()).status_code == 503


def test_assign_page_needs_sign_in(client):
    assert client.get("/assign").status_code == 401


def test_manager_assigns_a_course(client, signed_in, fake_api):
    fake_api.roles = ["manager"]
    headers = signed_in()
    r = client.post("/assign", data=FORM, headers={**headers, **SAME_SITE})
    assert r.status_code == 200
    assert "Assigned" in r.text
    assert fake_api.assigned == [FORM]
    calls = [c for c in fake_api.received if c[0] == "/enrollments"]
    assert calls[0][1] == headers["x-amzn-oidc-data"]  # identity forwarded


@pytest.mark.parametrize("origin", [None, "https://evil.example.com", "null"])
def test_assign_post_from_another_site_is_refused(client, signed_in, fake_api, origin):
    fake_api.roles = ["manager"]
    extra = {} if origin is None else {"origin": origin}
    r = client.post("/assign", data=FORM, headers={**signed_in(), **extra})
    assert r.status_code == 403
    assert fake_api.assigned == []


def test_assign_post_accepts_a_same_site_referer(client, signed_in, fake_api):
    fake_api.roles = ["manager"]
    r = client.post("/assign", data=FORM, headers={**signed_in(), "referer": "http://testserver/assign"})
    assert r.status_code == 200
    assert fake_api.assigned == [FORM]


def test_learner_cannot_post_an_assignment(client, signed_in, fake_api):
    fake_api.roles = ["learner"]
    r = client.post("/assign", data=FORM, headers={**signed_in(), **SAME_SITE})
    assert r.status_code == 403
    assert fake_api.assigned == []


def test_assign_missing_field_is_400_without_calling_the_api(client, signed_in, fake_api):
    fake_api.roles = ["manager"]
    r = client.post("/assign", data={**FORM, "email": ""}, headers={**signed_in(), **SAME_SITE})
    assert r.status_code == 400
    assert fake_api.assigned == []


@pytest.mark.parametrize("status,detail", [
    (409, "This course is already assigned to that user"),
    (400, "No user with that email"),
])
def test_assign_shows_the_apis_message(client, signed_in, fake_api, status, detail):
    fake_api.roles = ["manager"]
    fake_api.assign_answer = (status, {"detail": detail})
    r = client.post("/assign", data=FORM, headers={**signed_in(), **SAME_SITE})
    assert r.status_code == status
    assert detail in r.text
    assert 'value="learnera@example.com"' in r.text  # the form is refilled


def test_assign_api_failure_is_503(client, signed_in, fake_api):
    fake_api.roles = ["manager"]
    fake_api.assign_answer = (500, {})
    r = client.post("/assign", data=FORM, headers={**signed_in(), **SAME_SITE})
    assert r.status_code == 503
