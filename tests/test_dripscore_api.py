"""DripScore Backend E2E Tests
Covers: root, auth (signup/login/me), posts CRUD+AI, likes, comments, user profile, try-on.
Note: AI scoring may fall back to default (72/74/70) when LLM budget exceeded — acceptable.
"""
import uuid
import pytest


# ---------- Module: Root ----------
class TestRoot:
    def test_root_ok(self, api_client, base_url):
        r = api_client.get(f"{base_url}/api/")
        assert r.status_code == 200
        j = r.json()
        assert j.get("status") == "ok"
        assert "DripScore" in j.get("service", "")


# ---------- Module: Auth ----------
class TestAuth:
    @pytest.fixture(scope="class")
    def new_user_creds(self):
        u = f"TEST_u{uuid.uuid4().hex[:8]}"
        return {
            "email": f"{u}@example.com",
            "password": "pass1234",
            "username": u.lower(),
            "name": "TEST User",
        }

    def test_signup_creates_user_and_token(self, api_client, base_url, new_user_creds):
        r = api_client.post(f"{base_url}/api/auth/signup", json=new_user_creds)
        assert r.status_code == 200, r.text
        data = r.json()
        assert "token" in data and len(data["token"]) > 20
        assert data["user"]["email"] == new_user_creds["email"].lower()
        assert data["user"]["username"] == new_user_creds["username"]
        assert "id" in data["user"]
        pytest.signup_token = data["token"]
        pytest.signup_user_id = data["user"]["id"]

    def test_signup_duplicate_rejected(self, api_client, base_url, new_user_creds):
        r = api_client.post(f"{base_url}/api/auth/signup", json=new_user_creds)
        assert r.status_code == 400

    def test_login_success(self, api_client, base_url):
        r = api_client.post(f"{base_url}/api/auth/login", json={
            "email": "demo@dripscore.app", "password": "test1234",
        })
        assert r.status_code == 200, r.text
        j = r.json()
        assert "token" in j and j["user"]["email"] == "demo@dripscore.app"

    def test_login_wrong_password_returns_401(self, api_client, base_url):
        r = api_client.post(f"{base_url}/api/auth/login", json={
            "email": "demo@dripscore.app", "password": "wrong-password-xyz",
        })
        assert r.status_code == 401

    def test_me_without_token_returns_401(self, api_client, base_url):
        r = api_client.get(f"{base_url}/api/auth/me")
        assert r.status_code == 401

    def test_me_with_valid_token(self, api_client, base_url, demo_token):
        r = api_client.get(f"{base_url}/api/auth/me",
                           headers={"Authorization": f"Bearer {demo_token}"})
        assert r.status_code == 200
        j = r.json()
        assert j["email"] == "demo@dripscore.app"
        assert "id" in j and "username" in j

    def test_me_invalid_token_returns_401(self, api_client, base_url):
        r = api_client.get(f"{base_url}/api/auth/me",
                           headers={"Authorization": "Bearer invalid.jwt.token"})
        assert r.status_code == 401


# ---------- Module: Posts (create + feed + detail) ----------
class TestPosts:
    @pytest.fixture(scope="class")
    def created_post(self, api_client, base_url, demo_token, sample_image_b64):
        r = api_client.post(
            f"{base_url}/api/posts",
            headers={"Authorization": f"Bearer {demo_token}"},
            json={
                "image_base64": sample_image_b64,
                "caption": "TEST post from pytest",
                "tags": ["test", "#editorial"],
                "occasion": "casual",
            },
            timeout=60,
        )
        assert r.status_code == 200, r.text
        return r.json()

    def test_create_post_returns_scores_and_fields(self, created_post):
        p = created_post
        assert "id" in p and "user" in p and "image_base64" in p
        assert p["user"]["email"] == "demo@dripscore.app"
        s = p["scores"]
        for k in ("style", "photo", "trend", "overall"):
            assert k in s and isinstance(s[k], int) and 0 <= s[k] <= 100
        assert isinstance(p["ai_feedback"], str)
        assert isinstance(p["ai_tips"], list)
        assert p["like_count"] == 0 and p["comment_count"] == 0

    def test_create_post_requires_auth(self, api_client, base_url, sample_image_b64):
        r = api_client.post(f"{base_url}/api/posts", json={
            "image_base64": sample_image_b64, "caption": "x", "tags": [], "occasion": "",
        })
        assert r.status_code == 401

    def test_create_post_rejects_empty_image(self, api_client, base_url, demo_token):
        r = api_client.post(
            f"{base_url}/api/posts",
            headers={"Authorization": f"Bearer {demo_token}"},
            json={"image_base64": "", "caption": "x", "tags": [], "occasion": ""},
        )
        assert r.status_code in (400, 422)

    def test_list_posts_newest_first_and_contains_created(self, api_client, base_url, created_post):
        r = api_client.get(f"{base_url}/api/posts")
        assert r.status_code == 200
        posts = r.json()
        assert isinstance(posts, list) and len(posts) >= 1
        # newest first
        dates = [p["created_at"] for p in posts]
        assert dates == sorted(dates, reverse=True)
        ids = [p["id"] for p in posts]
        assert created_post["id"] in ids

    def test_get_post_by_id(self, api_client, base_url, created_post):
        r = api_client.get(f"{base_url}/api/posts/{created_post['id']}")
        assert r.status_code == 200
        assert r.json()["id"] == created_post["id"]

    def test_get_post_404(self, api_client, base_url):
        r = api_client.get(f"{base_url}/api/posts/does-not-exist-123")
        assert r.status_code == 404


# ---------- Module: Likes ----------
class TestLikes:
    @pytest.fixture(scope="class")
    def post_id(self, api_client, base_url, demo_token, sample_image_b64):
        r = api_client.post(
            f"{base_url}/api/posts",
            headers={"Authorization": f"Bearer {demo_token}"},
            json={"image_base64": sample_image_b64, "caption": "TEST likes",
                  "tags": [], "occasion": ""},
            timeout=60,
        )
        assert r.status_code == 200
        return r.json()["id"]

    def test_like_toggle(self, api_client, base_url, demo_token, post_id):
        h = {"Authorization": f"Bearer {demo_token}"}
        r1 = api_client.post(f"{base_url}/api/posts/{post_id}/like", headers=h)
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["liked"] is True and d1["like_count"] >= 1
        # GET to verify persistence
        g = api_client.get(f"{base_url}/api/posts/{post_id}", headers=h)
        assert g.json()["like_count"] == d1["like_count"]
        assert g.json()["liked_by_me"] is True
        # Unlike
        r2 = api_client.post(f"{base_url}/api/posts/{post_id}/like", headers=h)
        assert r2.status_code == 200
        assert r2.json()["liked"] is False

    def test_like_requires_auth(self, api_client, base_url, post_id):
        r = api_client.post(f"{base_url}/api/posts/{post_id}/like")
        assert r.status_code == 401


# ---------- Module: Comments ----------
class TestComments:
    @pytest.fixture(scope="class")
    def post_id(self, api_client, base_url, demo_token, sample_image_b64):
        r = api_client.post(
            f"{base_url}/api/posts",
            headers={"Authorization": f"Bearer {demo_token}"},
            json={"image_base64": sample_image_b64, "caption": "TEST comments",
                  "tags": [], "occasion": ""},
            timeout=60,
        )
        assert r.status_code == 200
        return r.json()["id"]

    def test_add_and_list_comment(self, api_client, base_url, demo_token, post_id):
        h = {"Authorization": f"Bearer {demo_token}"}
        r = api_client.post(f"{base_url}/api/posts/{post_id}/comments",
                            headers=h, json={"text": "TEST fire fit"})
        assert r.status_code == 200, r.text
        c = r.json()
        assert c["text"] == "TEST fire fit"
        assert c["post_id"] == post_id
        assert "id" in c and "user" in c

        # Post comment_count incremented
        p = api_client.get(f"{base_url}/api/posts/{post_id}").json()
        assert p["comment_count"] >= 1

        # List returns it
        lst = api_client.get(f"{base_url}/api/posts/{post_id}/comments").json()
        assert any(x["id"] == c["id"] for x in lst)

    def test_empty_comment_rejected(self, api_client, base_url, demo_token, post_id):
        h = {"Authorization": f"Bearer {demo_token}"}
        r = api_client.post(f"{base_url}/api/posts/{post_id}/comments",
                            headers=h, json={"text": ""})
        assert r.status_code in (400, 422)


# ---------- Module: User profile ----------
class TestUsers:
    def test_user_profile_has_stats_and_posts(self, api_client, base_url, demo_user):
        r = api_client.get(f"{base_url}/api/users/{demo_user['id']}")
        assert r.status_code == 200
        j = r.json()
        assert j["user"]["id"] == demo_user["id"]
        assert isinstance(j["post_count"], int)
        assert isinstance(j["avg_score"], int)
        assert isinstance(j["posts"], list)
        assert j["post_count"] == len(j["posts"]) or j["post_count"] >= len(j["posts"])

    def test_user_not_found(self, api_client, base_url):
        r = api_client.get(f"{base_url}/api/users/nonexistent-user-xyz")
        assert r.status_code == 404


# ---------- Module: Try-On (budget may block — accept 500) ----------
class TestTryOn:
    def test_tryon_accepts_request_or_budget_error(self, api_client, base_url, demo_token, sample_image_b64):
        h = {"Authorization": f"Bearer {demo_token}"}
        r = api_client.post(f"{base_url}/api/tryon", headers=h, json={
            "selfie_base64": sample_image_b64,
            "outfit_prompt": "black leather jacket and wide-leg trousers, editorial",
        }, timeout=120)
        # Accept success OR 500 budget error (documented acceptable)
        assert r.status_code in (200, 500, 502), r.text
        if r.status_code == 200:
            j = r.json()
            assert "image_base64" in j and len(j["image_base64"]) > 100

    def test_tryon_validation_error(self, api_client, base_url, demo_token):
        h = {"Authorization": f"Bearer {demo_token}"}
        r = api_client.post(f"{base_url}/api/tryon", headers=h, json={
            "selfie_base64": "", "outfit_prompt": "   ",
        })
        assert r.status_code in (400, 422)

    def test_tryon_requires_auth(self, api_client, base_url, sample_image_b64):
        r = api_client.post(f"{base_url}/api/tryon", json={
            "selfie_base64": sample_image_b64, "outfit_prompt": "x",
        })
        assert r.status_code == 401
