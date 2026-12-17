from tests.conftest import register_and_login


def test_register_login_and_me(client):
    headers = register_and_login(client, "grace", "long-enough-pw")
    me = client.get("/api/user/me", headers=headers).json()["data"]
    assert me["username"] == "grace" and me["role"] == "user"


def test_short_password_rejected(client):
    res = client.post("/api/auth/register", json={"username": "bob", "password": "123"})
    assert res.status_code == 422


def test_wrong_password(client):
    register_and_login(client, "grace", "long-enough-pw")
    res = client.post("/api/auth/login", json={"username": "grace", "password": "nope-nope"})
    assert res.json()["code"] == 500 and "incorrect" in res.json()["message"]


def test_user_cannot_promote_self(client):
    headers = register_and_login(client)
    client.put("/api/user/me", json={"name": "Ada", "role": "admin"}, headers=headers)
    me = client.get("/api/user/me", headers=headers).json()["data"]
    assert me["name"] == "Ada" and me["role"] == "user"


def test_no_token(client):
    assert client.get("/api/studies").status_code == 401


def test_user_cannot_deactivate_self(client):
    headers = register_and_login(client)
    client.put("/api/user/me", json={"status": 0}, headers=headers)
    me = client.get("/api/user/me", headers=headers).json()["data"]
    assert me["status"] == 1


def test_only_admin_can_change_role_and_status(client, db):
    from app.models.user import User

    user_headers = register_and_login(client, "ada", "correct-horse-1")
    admin_headers = register_and_login(client, "root", "admin-password-1")
    target = db.query(User).filter(User.username == "ada").one()

    # a normal user is refused on the admin endpoint
    res = client.put(f"/api/user/{target.id}", json={"role": "admin"}, headers=user_headers)
    assert res.json()["code"] == 403

    # promote "root" to admin directly in the database, then it may change others
    db.query(User).filter(User.username == "root").update({"role": "admin"})
    db.commit()
    res = client.put(
        f"/api/user/{target.id}", json={"role": "admin", "status": 0}, headers=admin_headers
    )
    assert res.json()["data"]["role"] == "admin" and res.json()["data"]["status"] == 0
