import importlib
import io
import json
import os
import sqlite3
import time
import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BABYLOG_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("BABYLOG_JWT_SECRET", "test-only-secret-that-is-at-least-32-bytes-long")
    monkeypatch.setenv("BABYLOG_UPDATE_SYNC_ENABLED", "0")
    import app.main as main
    importlib.reload(main)
    with TestClient(main.app) as test_client:
        yield test_client


def register(client, email):
    response = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}



def test_family_invite_can_only_be_redeemed_by_one_account(client):
    owner = register(client, "invite-owner@example.test")
    first_guest = register(client, "invite-first@example.test")
    second_guest = register(client, "invite-second@example.test")
    family_id = client.post("/api/families", headers=auth(owner), json={
        "name": "invite single use"
    }).json()["family_id"]
    invite = client.post(f"/api/families/{family_id}/invites", headers=auth(owner))
    assert invite.status_code == 200
    code = invite.json()["invite_code"]

    first_join = client.post("/api/families/join", headers=auth(first_guest), json={"code": code})
    assert first_join.status_code == 200
    second_join = client.post("/api/families/join", headers=auth(second_guest), json={"code": code})
    assert second_join.status_code == 400
    second_profile = client.get("/api/me", headers=auth(second_guest)).json()
    assert all(family["id"] != family_id for family in second_profile["families"])




def test_cookie_authenticated_mutations_require_exact_origin_scheme(client):
    register(client, "origin-check@example.test")
    login = client.post("/api/web/login", json={
        "email": "origin-check@example.test",
        "password": "correct-horse-battery",
    })
    assert login.status_code == 200

    rejected = client.post("/api/account/username", headers={
        "Origin": "https://testserver",
    }, json={
        "username": "origin-check-new",
        "current_password": "correct-horse-battery",
    })
    assert rejected.status_code == 403

    accepted = client.post("/api/account/username", headers={
        "Origin": "http://testserver",
    }, json={
        "username": "origin-check-new",
        "current_password": "correct-horse-battery",
    })
    assert accepted.status_code == 200

def test_password_change_revokes_existing_access_tokens(client):
    token = register(client, "token-revoke@example.test")
    assert client.get("/api/me", headers=auth(token)).status_code == 200
    changed = client.post("/api/account/password", headers=auth(token), json={
        "current_password": "correct-horse-battery",
        "new_password": "a-new-secure-password"
    })
    assert changed.status_code == 200
    assert client.get("/api/me", headers=auth(token)).status_code == 401
    login = client.post("/api/auth/login", json={
        "email": "token-revoke@example.test",
        "password": "a-new-secure-password"
    })
    assert login.status_code == 200
    assert client.get("/api/me", headers=auth(login.json()["access_token"])).status_code == 200


def test_login_attempts_are_rate_limited(client):
    register(client, "login-limit@example.test")
    for _ in range(8):
        response = client.post("/api/auth/login", json={
            "email": "login-limit@example.test", "password": "wrong-password"
        })
        assert response.status_code == 401
    blocked = client.post("/api/auth/login", json={
        "email": "login-limit@example.test", "password": "correct-horse-battery"
    })
    assert blocked.status_code == 429

def test_login_bucket_capacity_never_evicts_active_account_limits(client, monkeypatch):
    import app.main as main

    main._LOGIN_ATTEMPTS.clear()
    now = time.monotonic()
    target_key = "192.0.2.10:protected-account"
    target_attempts = main.deque([now - 1] * main._LOGIN_MAX_ATTEMPTS)
    main._LOGIN_ATTEMPTS[target_key] = target_attempts

    for index in range(main._LOGIN_MAX_KEYS - 1):
        main._LOGIN_ATTEMPTS[f"192.0.2.20:attacker-{index}"] = main.deque([now - 1])

    request = type("Request", (), {"client": type("Client", (), {"host": "192.0.2.10"})()})()
    with pytest.raises(main.HTTPException) as blocked:
        main._check_login_rate(request, "protected-account")
    assert blocked.value.status_code == 429
    assert main._LOGIN_ATTEMPTS[target_key] is target_attempts
    assert len(main._LOGIN_ATTEMPTS) == main._LOGIN_MAX_KEYS

    new_request = type("Request", (), {"client": type("Client", (), {"host": "192.0.2.30"})()})()
    with pytest.raises(main.HTTPException) as capacity_blocked:
        main._check_login_rate(new_request, "new-identifier")
    assert capacity_blocked.value.status_code == 429
    assert main._LOGIN_ATTEMPTS[target_key] is target_attempts
    main._LOGIN_ATTEMPTS.clear()


def test_login_rate_limit_is_shared_across_username_and_email_aliases(client):
    created = client.post("/api/auth/register", json={
        "username": "alias-user",
        "email": "alias-user@example.test",
        "password": "correct-horse-battery",
    })
    assert created.status_code == 200, created.text

    for _ in range(8):
        response = client.post("/api/auth/login", json={
            "username": "alias-user", "password": "wrong-password"
        })
        assert response.status_code == 401

    # The web login endpoint and email alias must use the same account bucket.
    blocked = client.post("/api/web/login", json={
        "email": "alias-user@example.test", "password": "correct-horse-battery"
    })
    assert blocked.status_code == 429


def test_photo_upload_rejects_mismatched_file_content(client):
    token = register(client, "photo-mime@example.test")
    family_id = client.post("/api/families", headers=auth(token), json={"name": "photos"}).json()["family_id"]
    response = client.post("/api/photos/upload", headers=auth(token), params={
        "family_id": family_id, "photo_id": str(uuid.uuid4())
    }, files={"file": ("not-a-photo.jpg", b"this is not jpeg", "image/jpeg")})
    assert response.status_code == 415


def test_photo_upload_cannot_reassign_another_familys_photo_id(client):
    owner_one = register(client, "photo-family-one@example.test")
    owner_two = register(client, "photo-family-two@example.test")
    family_one = client.post("/api/families", headers=auth(owner_one), json={"name": "family one"}).json()["family_id"]
    family_two = client.post("/api/families", headers=auth(owner_two), json={"name": "family two"}).json()["family_id"]
    photo_id = str(uuid.uuid4())
    original = bytes([255, 216, 255]) + b"original-photo"
    uploaded = client.post("/api/photos/upload", headers=auth(owner_one), params={
        "family_id": family_one, "photo_id": photo_id
    }, files={"file": ("photo.jpg", original, "image/jpeg")})
    assert uploaded.status_code == 200, uploaded.text

    import app.main as main
    with main.connect() as db:
        original_meta = db.execute("SELECT family_id,relative_path FROM photos WHERE id=?", (photo_id,)).fetchone()
    original_path = main.PHOTO_DIR / original_meta["relative_path"]
    assert original_path.read_bytes() == original

    collision = client.post("/api/photos/upload", headers=auth(owner_two), params={
        "family_id": family_two, "photo_id": photo_id
    }, files={"file": ("photo.jpg", bytes([255, 216, 255]) + b"attacker", "image/jpeg")})
    assert collision.status_code == 409

    with main.connect() as db:
        after = db.execute("SELECT family_id,relative_path FROM photos WHERE id=?", (photo_id,)).fetchone()
    assert after["family_id"] == family_one
    assert after["relative_path"] == original_meta["relative_path"]
    assert original_path.read_bytes() == original
    assert client.get(f"/api/photos/{photo_id}", headers=auth(owner_one), params={"family_id": family_one}).content == original
    assert client.get(f"/api/photos/{photo_id}", headers=auth(owner_two), params={"family_id": family_two}).status_code == 404


def test_health_and_auth(client):
    assert client.get("/health").json()["status"] == "ok"
    token = register(client, "parent1@example.test")
    assert client.get("/api/me", headers=auth(token)).status_code == 200
    assert client.post("/api/auth/login", json={
        "email": "parent1@example.test", "password": "correct-horse-battery"
    }).status_code == 200


def test_family_invite_and_membership_sync(client):
    owner = register(client, "parent1@example.test")
    guest = register(client, "parent2@example.test")
    family = client.post("/api/families", headers=auth(owner), json={"name": "家庭"}).json()
    family_id = family["family_id"]
    invite = client.post(f"/api/families/{family_id}/invites", headers=auth(owner))
    assert invite.status_code == 200
    joined = client.post("/api/families/join", headers=auth(guest), json={"code": invite.json()["invite_code"]})
    assert joined.status_code == 200
    assert client.post("/api/families/join", headers=auth(guest), json={"code": invite.json()["invite_code"]}).status_code == 400

    change_id = str(uuid.uuid4())
    operation_id = str(uuid.uuid4())
    body = {"family_id": family_id, "changes": [{
        "operation_id": operation_id, "entity_type": "event", "entity_id": change_id,
        "operation": "upsert", "payload": {"eventType": "FEEDING", "amountMl": 120},
        "base_version": 0
    }]}
    pushed = client.post("/api/sync/push", headers=auth(owner), json=body)
    assert pushed.status_code == 200
    assert len(pushed.json()["accepted"]) == 1
    assert pushed.json()["accepted"][0]["version"] == 1

    duplicate = client.post("/api/sync/push", headers=auth(owner), json=body)
    assert duplicate.status_code == 200
    assert duplicate.json()["accepted"][0]["duplicate"] is True
    assert duplicate.json()["accepted"][0]["version"] == 1

    pulled = client.get("/api/sync/pull", headers=auth(guest), params={"family_id": family_id, "cursor": 0})
    assert pulled.status_code == 200
    assert pulled.json()["items"][0]["payload"]["amountMl"] == 120

    stale = {**body, "changes": [{**body["changes"][0], "operation_id": str(uuid.uuid4()), "payload": {"amountMl": 150}}]}
    conflict = client.post("/api/sync/push", headers=auth(guest), json=stale)
    assert conflict.status_code == 200
    assert conflict.json()["conflicts"][0]["reason"] == "version_conflict"
    assert conflict.json()["conflicts"][0]["server_version"] == 1

    # Retrying the unchanged local payload with the returned version is safe.
    rebased = {**stale, "changes": [{
        **stale["changes"][0], "base_version": conflict.json()["conflicts"][0]["server_version"]
    }]}
    retried = client.post("/api/sync/push", headers=auth(guest), json=rebased)
    assert retried.status_code == 200
    assert len(retried.json()["accepted"]) == 1
    assert retried.json()["accepted"][0]["version"] == 2


def test_family_data_isolation(client):
    first = register(client, "first@example.test")
    second = register(client, "second@example.test")
    family_id = client.post("/api/families", headers=auth(first), json={"name": "private"}).json()["family_id"]
    response = client.get("/api/sync/pull", headers=auth(second), params={"family_id": family_id})
    assert response.status_code == 403


def test_sync_status_fingerprint_tracks_active_versions_and_family_access(client):
    owner = register(client, "sync-status@example.test")
    outsider = register(client, "sync-outsider@example.test")
    family_id = client.post("/api/families", headers=auth(owner), json={"name": "status"}).json()["family_id"]

    empty = client.get("/api/sync/status", headers=auth(owner), params={"family_id": family_id})
    assert empty.status_code == 200
    assert empty.json()["active_count"] == 0
    empty_digest = empty.json()["digest"]
    assert len(empty_digest) == 64

    entity_id = str(uuid.uuid4())
    pushed = client.post("/api/sync/push", headers=auth(owner), json={"family_id": family_id, "changes": [{
        "operation_id": str(uuid.uuid4()), "entity_type": "event", "entity_id": entity_id,
        "operation": "upsert", "payload": {"eventType": "FEEDING"}, "base_version": 0
    }]})
    assert pushed.status_code == 200
    status = client.get("/api/sync/status", headers=auth(owner), params={"family_id": family_id})
    assert status.status_code == 200
    assert status.json()["active_count"] == 1
    assert status.json()["active_counts"] == {"event": 1}
    assert status.json()["digest"] != empty_digest

    denied = client.get("/api/sync/status", headers=auth(outsider), params={"family_id": family_id})
    assert denied.status_code == 403

    deleted = client.post("/api/sync/push", headers=auth(owner), json={"family_id": family_id, "changes": [{
        "operation_id": str(uuid.uuid4()), "entity_type": "event", "entity_id": entity_id,
        "operation": "delete", "payload": {"id": entity_id}, "base_version": 1
    }]})
    assert deleted.status_code == 200
    after_delete = client.get("/api/sync/status", headers=auth(owner), params={"family_id": family_id})
    assert after_delete.json()["active_count"] == 0
    assert after_delete.json()["digest"] == empty_digest


def test_baby_avatar_upload_download_and_delete(client):
    token = register(client, "baby-avatar@example.test")
    family_id = client.post("/api/families", headers=auth(token), json={"name": "avatar"}).json()["family_id"]
    baby_id = str(uuid.uuid4())
    uploaded = client.post(
        f"/api/babies/{baby_id}/avatar", headers=auth(token), params={"family_id": family_id},
        files={"file": ("avatar.jpg", b"\xff\xd8\xffavatar", "image/jpeg")}
    )
    assert uploaded.status_code == 200, uploaded.text
    downloaded = client.get(f"/api/babies/{baby_id}/avatar", headers=auth(token), params={"family_id": family_id})
    assert downloaded.status_code == 200
    assert downloaded.content == b"\xff\xd8\xffavatar"
    deleted = client.delete(f"/api/babies/{baby_id}/avatar", headers=auth(token), params={"family_id": family_id})
    assert deleted.status_code == 200
    assert client.get(f"/api/babies/{baby_id}/avatar", headers=auth(token), params={"family_id": family_id}).status_code == 404


def test_baby_avatar_replacement_preserves_previous_file_when_atomic_publish_fails(client, monkeypatch):
    from app import main

    token = register(client, "avatar-replacement-atomic@example.test")
    family_id = client.post(
        "/api/families", headers=auth(token), json={"name": "avatar replacement"}
    ).json()["family_id"]
    baby_id = str(uuid.uuid4())
    params = {"family_id": family_id}
    endpoint = f"/api/babies/{baby_id}/avatar"
    original_bytes = b"\xff\xd8\xfforiginal-avatar"
    first = client.post(
        endpoint, headers=auth(token), params=params,
        files={"file": ("avatar.jpg", original_bytes, "image/jpeg")},
    )
    assert first.status_code == 200, first.text
    avatar_path = main.AVATAR_DIR / family_id / f"{baby_id}.jpg"
    assert avatar_path.read_bytes() == original_bytes

    original_replace = main.Path.replace

    def fail_publish(self, target):
        if self.parent == avatar_path.parent and self.name.endswith(".jpg.part"):
            raise OSError("simulated atomic avatar publish failure")
        return original_replace(self, target)

    monkeypatch.setattr(main.Path, "replace", fail_publish)
    with pytest.raises(OSError, match="simulated atomic avatar publish failure"):
        client.post(
            endpoint, headers=auth(token), params=params,
            files={"file": ("avatar-new.jpg", b"\xff\xd8\xffreplacement-avatar", "image/jpeg")},
        )

    assert avatar_path.read_bytes() == original_bytes
    assert not list(avatar_path.parent.glob("*.part"))
    assert not list(avatar_path.parent.glob(".*.jpg.part"))

    monkeypatch.setattr(main.Path, "replace", original_replace)
    replacement_bytes = b"\xff\xd8\xffreplacement-avatar"
    replaced = client.post(
        endpoint, headers=auth(token), params=params,
        files={"file": ("avatar-new.jpg", replacement_bytes, "image/jpeg")},
    )
    assert replaced.status_code == 200, replaced.text
    assert avatar_path.read_bytes() == replacement_bytes
    assert not list(avatar_path.parent.glob("*.part"))
    assert not list(avatar_path.parent.glob(".*.jpg.part"))


def test_photo_upload_and_download(client):
    token = register(client, "photos@example.test")
    family_id = client.post("/api/families", headers=auth(token), json={"name": "photos"}).json()["family_id"]
    photo_id = str(uuid.uuid4())
    uploaded = client.post(
        "/api/photos/upload", headers=auth(token),
        params={"family_id": family_id, "photo_id": photo_id},
        files={"file": ("test.jpg", b"\xff\xd8\xfftest-image", "image/jpeg")}
    )
    assert uploaded.status_code == 200, uploaded.text
    downloaded = client.get(f"/api/photos/{photo_id}", headers=auth(token), params={"family_id": family_id})
    assert downloaded.status_code == 200
    assert downloaded.content == b"\xff\xd8\xfftest-image"

def test_photo_upload_replacement_preserves_previous_file_when_metadata_commit_fails(client):
    from app import main

    token = register(client, "photo-replacement-atomic@example.test")
    family_id = client.post("/api/families", headers=auth(token), json={"name": "photos"}).json()["family_id"]
    photo_id = str(uuid.uuid4())
    params = {"family_id": family_id, "photo_id": photo_id}
    original_bytes = b"\xff\xd8\xfforiginal-photo"
    first = client.post(
        "/api/photos/upload", headers=auth(token), params=params,
        files={"file": ("original.jpg", original_bytes, "image/jpeg")},
    )
    assert first.status_code == 200, first.text

    with main.connect() as db:
        original_row = db.execute(
            "SELECT relative_path FROM photos WHERE id=? AND family_id=?",
            (photo_id, family_id),
        ).fetchone()
        db.execute("""
            CREATE TRIGGER reject_photo_metadata_replacement
            BEFORE INSERT ON photos
            BEGIN
                SELECT RAISE(ABORT, 'simulated metadata write failure');
            END
        """)
    original_path = main.PHOTO_DIR / original_row["relative_path"]
    assert original_path.is_file()

    with pytest.raises(sqlite3.IntegrityError, match="simulated metadata write failure"):
        client.post(
            "/api/photos/upload", headers=auth(token), params=params,
            files={"file": ("replacement.jpg", b"\xff\xd8\xffreplacement-photo", "image/jpeg")},
        )

    assert original_path.is_file()
    assert client.get(
        f"/api/photos/{photo_id}", headers=auth(token), params={"family_id": family_id}
    ).content == original_bytes
    with main.connect() as db:
        unchanged = db.execute(
            "SELECT relative_path FROM photos WHERE id=? AND family_id=?",
            (photo_id, family_id),
        ).fetchone()
        db.execute("DROP TRIGGER reject_photo_metadata_replacement")
    assert unchanged["relative_path"] == original_row["relative_path"]
    assert not list((main.PHOTO_DIR / family_id).glob("*.part"))

    replacement_bytes = b"\xff\xd8\xffreplacement-photo"
    replaced = client.post(
        "/api/photos/upload", headers=auth(token), params=params,
        files={"file": ("replacement.jpg", replacement_bytes, "image/jpeg")},
    )
    assert replaced.status_code == 200, replaced.text
    with main.connect() as db:
        current = db.execute(
            "SELECT relative_path FROM photos WHERE id=? AND family_id=?",
            (photo_id, family_id),
        ).fetchone()
    current_path = main.PHOTO_DIR / current["relative_path"]
    assert current_path.is_file()
    assert current_path != original_path
    assert not original_path.exists()
    assert client.get(
        f"/api/photos/{photo_id}", headers=auth(token), params={"family_id": family_id}
    ).content == replacement_bytes
    assert not list((main.PHOTO_DIR / family_id).glob("*.part"))


def test_photo_metadata_sync_and_delete(client):
    token = register(client, "photo-sync@example.test")
    family_id = client.post("/api/families", headers=auth(token), json={"name": "photos"}).json()["family_id"]
    photo_id = str(uuid.uuid4())
    uploaded = client.post(
        "/api/photos/upload", headers=auth(token),
        params={"family_id": family_id, "photo_id": photo_id},
        files={"file": ("test.jpg", b"\xff\xd8\xffphoto-bytes", "image/jpeg")}
    )
    assert uploaded.status_code == 200

    metadata = {"id": photo_id, "babyId": str(uuid.uuid4()), "caption": "满月", "takenAt": 123456789,
                "createdAt": 123456789, "updatedAt": 123456789, "mimeType": "image/jpeg"}
    pushed = client.post("/api/sync/push", headers=auth(token), json={"family_id": family_id, "changes": [{
        "operation_id": str(uuid.uuid4()), "entity_type": "photo", "entity_id": photo_id,
        "operation": "upsert", "payload": metadata, "base_version": 0
    }]})
    assert pushed.status_code == 200
    assert pushed.json()["accepted"][0]["version"] == 1

    pulled = client.get("/api/sync/pull", headers=auth(token), params={"family_id": family_id, "cursor": 0})
    assert pulled.json()["items"][0]["entity_type"] == "photo"
    assert pulled.json()["items"][0]["payload"]["caption"] == "满月"

    deleted = client.post("/api/sync/push", headers=auth(token), json={"family_id": family_id, "changes": [{
        "operation_id": str(uuid.uuid4()), "entity_type": "photo", "entity_id": photo_id,
        "operation": "delete", "payload": {"id": photo_id}, "base_version": 1
    }]})
    assert deleted.status_code == 200
    assert deleted.json()["accepted"][0]["version"] == 2
    assert client.get(f"/api/photos/{photo_id}", headers=auth(token), params={"family_id": family_id}).status_code == 404
    pulled = client.get("/api/sync/pull", headers=auth(token), params={"family_id": family_id, "cursor": 0})
    assert pulled.json()["items"][-1]["operation"] == "delete"


def test_sync_push_retries_are_idempotent_but_operation_ids_cannot_be_reused(client):
    token = register(client, "sync-idempotency@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    baby_id = str(uuid.uuid4())
    operation_id = str(uuid.uuid4())
    original_payload = {"id": baby_id, "displayName": "原始名字", "hasAvatar": False}
    original_change = {
        "operation_id": operation_id, "entity_type": "baby", "entity_id": baby_id,
        "operation": "upsert", "payload": original_payload, "base_version": 0
    }
    first = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id, "changes": [original_change]
    })
    assert first.status_code == 200, first.text
    assert first.json()["accepted"][0]["version"] == 1

    retried = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id, "changes": [original_change]
    })
    assert retried.status_code == 200, retried.text
    assert retried.json()["accepted"] == [{
        "operation_id": operation_id, "duplicate": True, "version": 1
    }]

    reused = dict(original_change)
    reused["payload"] = {"id": baby_id, "displayName": "不应覆盖原数据", "hasAvatar": False}
    rejected = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id, "changes": [reused]
    })
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["conflicts"][0]["reason"] == "operation_id_reused"
    pulled = client.get("/api/sync/pull", headers=auth(token), params={
        "family_id": family_id, "cursor": 0
    })
    assert len(pulled.json()["items"]) == 1
    assert pulled.json()["items"][0]["payload"]["displayName"] == "原始名字"


def test_sync_push_rejects_repeated_operation_ids_in_one_batch(client):
    token = register(client, "sync-duplicate-batch@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    baby_id = str(uuid.uuid4())
    change = {
        "operation_id": str(uuid.uuid4()), "entity_type": "baby", "entity_id": baby_id,
        "operation": "upsert", "payload": {"id": baby_id, "displayName": "宝宝", "hasAvatar": False},
        "base_version": 0
    }
    response = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id, "changes": [change, change]
    })
    assert response.status_code == 422
    pulled = client.get("/api/sync/pull", headers=auth(token), params={
        "family_id": family_id, "cursor": 0
    })
    assert pulled.status_code == 200
    assert pulled.json()["items"] == []


def test_pull_skips_photo_upsert_after_photo_was_deleted(client):
    token = register(client, "deleted-photo@example.test")
    family_id = client.post("/api/families", headers=auth(token), json={"name": "photos"}).json()["family_id"]
    photo_id = str(uuid.uuid4())
    uploaded = client.post(
        "/api/photos/upload", headers=auth(token),
        params={"family_id": family_id, "photo_id": photo_id},
        files={"file": ("old.jpg", b"\xff\xd8\xffold-photo-bytes", "image/jpeg")}
    )
    assert uploaded.status_code == 200, uploaded.text

    metadata = {"id": photo_id, "babyId": str(uuid.uuid4()), "caption": "已删除照片",
                "takenAt": 123456789, "createdAt": 123456789, "updatedAt": 123456789,
                "mimeType": "image/jpeg"}
    pushed = client.post("/api/sync/push", headers=auth(token), json={"family_id": family_id, "changes": [{
        "operation_id": str(uuid.uuid4()), "entity_type": "photo", "entity_id": photo_id,
        "operation": "upsert", "payload": metadata, "base_version": 0
    }]})
    assert pushed.status_code == 200

    deleted = client.post("/api/sync/push", headers=auth(token), json={"family_id": family_id, "changes": [{
        "operation_id": str(uuid.uuid4()), "entity_type": "photo", "entity_id": photo_id,
        "operation": "delete", "payload": {"id": photo_id}, "base_version": 1
    }]})
    assert deleted.status_code == 200

    pulled = client.get("/api/sync/pull", headers=auth(token), params={"family_id": family_id, "cursor": 0})
    assert pulled.status_code == 200
    assert [item["operation"] for item in pulled.json()["items"]] == ["delete"]
    assert pulled.json()["items"][0]["entity_id"] == photo_id
    assert pulled.json()["scanned_count"] == 2
    assert pulled.json()["next_cursor"] > 0


def test_owner_authoritative_snapshot_replaces_family_records(client):
    owner = register(client, "snapshot-owner@example.test")
    member = register(client, "snapshot-member@example.test")
    family_id = client.post("/api/families", headers=auth(owner), json={"name": "snapshot"}).json()["family_id"]
    invite = client.post(f"/api/families/{family_id}/invites", headers=auth(owner)).json()["invite_code"]
    assert client.post("/api/families/join", headers=auth(member), json={"code": invite}).status_code == 200

    baby_id = str(uuid.uuid4())
    old_event_id = str(uuid.uuid4())
    for entity_type, entity_id, payload in [
        ("baby", baby_id, {"id": baby_id, "displayName": "旧名字", "hasAvatar": False}),
        ("event", old_event_id, {"id": old_event_id, "babyId": baby_id, "eventType": "FEEDING", "amountMl": 90}),
    ]:
        pushed = client.post("/api/sync/push", headers=auth(owner), json={"family_id": family_id, "changes": [{
            "operation_id": str(uuid.uuid4()), "entity_type": entity_type, "entity_id": entity_id,
            "operation": "upsert", "payload": payload, "base_version": 0
        }]})
        assert pushed.status_code == 200

    denied = client.post("/api/sync/authoritative-snapshot", headers=auth(member), json={
        "family_id": family_id, "items": []
    })
    assert denied.status_code == 403

    new_event_id = str(uuid.uuid4())
    snapshot = client.post("/api/sync/authoritative-snapshot", headers=auth(owner), json={
        "family_id": family_id,
        "items": [
            {"operation_id": str(uuid.uuid4()), "entity_type": "baby", "entity_id": baby_id,
             "operation": "upsert", "payload": {"id": baby_id, "displayName": "第一台手机", "hasAvatar": False}},
            {"operation_id": str(uuid.uuid4()), "entity_type": "event", "entity_id": new_event_id,
             "operation": "upsert", "payload": {"id": new_event_id, "babyId": baby_id, "eventType": "FEEDING", "amountMl": 120}},
        ]
    })
    assert snapshot.status_code == 200, snapshot.text
    assert snapshot.json()["replaced"] is True
    assert snapshot.json()["changes"] == 3

    pulled = client.get("/api/sync/pull", headers=auth(member), params={"family_id": family_id, "cursor": 0})
    assert pulled.status_code == 200
    latest = {}
    for item in pulled.json()["items"]:
        latest[(item["entity_type"], item["entity_id"])] = item
    assert latest[("baby", baby_id)]["payload"]["displayName"] == "第一台手机"
    assert latest[("event", old_event_id)]["operation"] == "delete"
    assert latest[("event", new_event_id)]["payload"]["amountMl"] == 120


def test_same_account_devices_resolve_to_one_automatic_family(client):
    token = register(client, "same-account@example.test")

    first = client.get("/api/me", headers=auth(token))
    assert first.status_code == 200
    first_families = first.json()["families"]
    assert len(first_families) == 1
    family_id = first_families[0]["id"]

    login = client.post("/api/auth/login", json={
        "email": "same-account@example.test", "password": "correct-horse-battery"
    })
    assert login.status_code == 200
    second = client.get("/api/me", headers=auth(login.json()["access_token"]))
    assert second.status_code == 200
    assert len(second.json()["families"]) == 1
    assert second.json()["families"][0]["id"] == family_id


def test_username_account_login_and_security_changes(client):
    registered = client.post("/api/auth/register", json={
        "username": "family_parent", "password": "correct-horse-battery"
    })
    assert registered.status_code == 200, registered.text
    token = registered.json()["access_token"]
    assert registered.json()["username"] == "family_parent"

    profile = client.get("/api/me", headers=auth(token))
    assert profile.status_code == 200
    assert profile.json()["username"] == "family_parent"

    login = client.post("/api/auth/login", json={
        "username": "FAMILY_PARENT", "password": "correct-horse-battery"
    })
    assert login.status_code == 200

    renamed = client.post("/api/account/username", headers=auth(token), json={
        "username": "baby_family", "current_password": "correct-horse-battery"
    })
    assert renamed.status_code == 200
    assert renamed.json()["username"] == "baby_family"
    assert client.post("/api/auth/login", json={
        "username": "family_parent", "password": "correct-horse-battery"
    }).status_code == 401

    changed = client.post("/api/account/password", headers=auth(token), json={
        "current_password": "correct-horse-battery", "new_password": "new-secure-password"
    })
    assert changed.status_code == 200
    assert client.post("/api/auth/login", json={
        "username": "baby_family", "password": "correct-horse-battery"
    }).status_code == 401
    assert client.post("/api/auth/login", json={
        "username": "baby_family", "password": "new-secure-password"
    }).status_code == 200


def test_legacy_email_account_can_login_and_change_username(client):
    token = register(client, "legacy-parent@example.test")
    login = client.post("/api/auth/login", json={
        "email": "legacy-parent@example.test", "password": "correct-horse-battery"
    })
    assert login.status_code == 200
    changed = client.post("/api/account/username", headers=auth(token), json={
        "username": "legacy_parent", "current_password": "correct-horse-battery"
    })
    assert changed.status_code == 200
    # Existing email-based login remains valid for older app versions.
    assert client.post("/api/auth/login", json={
        "email": "legacy-parent@example.test", "password": "correct-horse-battery"
    }).status_code == 200


def test_nas_app_update_metadata_and_download(client, tmp_path):
    from app import main

    update_dir = tmp_path / "updates"
    update_dir.mkdir()
    apk_bytes = b"fake-signed-apk-content"
    apk_name = "BabyLog-v1.2.3.apk"
    (update_dir / apk_name).write_bytes(apk_bytes)
    digest = __import__("hashlib").sha256(apk_bytes).hexdigest()
    (update_dir / "latest.json").write_text(__import__("json").dumps({
        "available": True, "tag": "v1.2.3", "version": "1.2.3",
        "name": "BabyLog v1.2.3", "notes": "更新说明", "size": len(apk_bytes),
        "sha256": digest, "file_name": apk_name,
        "download_path": "/api/app-update/download"
    }), "utf-8")
    (update_dir / "status.json").write_text(__import__("json").dumps({
        "last_check": 100, "last_success": 100, "last_error": None,
        "current_tag": "v1.2.3"
    }), "utf-8")

    latest = client.get("/api/app-update/latest")
    assert latest.status_code == 200
    assert latest.json()["available"] is True
    assert latest.json()["version"] == "1.2.3"
    assert latest.json()["sha256"] == digest
    assert latest.json()["sync_status"]["last_error"] is None

    status = client.get("/api/app-update/status")
    assert status.status_code == 200
    assert status.json()["current_tag"] == "v1.2.3"

    download = client.get("/api/app-update/download")
    assert download.status_code == 200
    assert download.content == apk_bytes
    assert download.headers["x-checksum-sha256"] == digest


def test_nas_app_update_download_rejects_missing_or_unsafe_file(client, tmp_path):
    from app import main

    missing = client.get("/api/app-update/download")
    assert missing.status_code == 404

    update_dir = tmp_path / "updates"
    update_dir.mkdir(exist_ok=True)
    (update_dir / "latest.json").write_text(__import__("json").dumps({
        "available": True, "file_name": "../outside.apk"
    }), "utf-8")
    assert client.get("/api/app-update/download").status_code == 404


def test_nas_release_mirror_downloads_official_release_and_hashes_apk(client, tmp_path, monkeypatch):
    import hashlib
    import json
    from app import main

    apk_bytes = b"release-apk-payload"
    release = {
        "draft": False,
        "prerelease": False,
        "tag_name": "v9.8.7",
        "name": "BabyLog v9.8.7",
        "body": "更新说明",
        "published_at": "2026-11-15T00:00:00Z",
        "assets": [{
            "name": "BabyLog-v9.8.7.apk",
            "browser_download_url": "https://github.com/rinzaki007/BabyLog/releases/download/v9.8.7/BabyLog-v9.8.7.apk",
            "size": len(apk_bytes)
        }]
    }

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload
            self.read_once = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, size=-1):
            if self.read_once:
                return b""
            self.read_once = True
            return self.payload

    responses = [FakeResponse(json.dumps(release).encode()), FakeResponse(apk_bytes)]
    def fake_urlopen(request, timeout):
        assert timeout in (25, 60)
        return responses.pop(0)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    metadata = main.refresh_app_release()

    assert metadata["tag"] == "v9.8.7"
    assert metadata["sha256"] == hashlib.sha256(apk_bytes).hexdigest()
    assert (tmp_path / "updates" / "BabyLog-v9.8.7.apk").read_bytes() == apk_bytes
    assert json.loads((tmp_path / "updates" / "latest.json").read_text("utf-8"))["version"] == "9.8.7"
    assert json.loads((tmp_path / "updates" / "status.json").read_text("utf-8"))["last_error"] is None


def test_nas_release_metadata_retries_transient_tls_disconnect(monkeypatch):
    import urllib.request
    from app import main

    attempts = {"count": 0}

    class FakeResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, size=-1):
            return b'{"tag_name":"v1.0.0"}'

    def flaky_urlopen(request, timeout):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise OSError("SSL: UNEXPECTED_EOF_WHILE_READING")
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", flaky_urlopen)
    monkeypatch.setattr(main.time, "sleep", lambda _seconds: None)
    request = urllib.request.Request("https://api.github.com/test")
    assert main._read_update_url_retry(request, timeout=5, max_bytes=1024) == b'{"tag_name":"v1.0.0"}'
    assert attempts["count"] == 2


def test_nas_release_asset_retries_transient_tls_disconnect(tmp_path, monkeypatch):
    import hashlib
    import urllib.request
    from app import main

    payload = b"apk-after-retry"
    attempts = {"count": 0}

    class FakeResponse:
        def __init__(self):
            self.read_once = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, size=-1):
            if self.read_once:
                return b""
            self.read_once = True
            return payload

    def flaky_urlopen(request, timeout):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise OSError("SSL: UNEXPECTED_EOF_WHILE_READING")
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", flaky_urlopen)
    monkeypatch.setattr(main.time, "sleep", lambda _seconds: None)
    temp = tmp_path / "release.apk.part"
    size, digest = main._download_update_asset_retry(
        urllib.request.Request("https://github.com/rinzaki007/BabyLog/releases/download/test.apk"),
        temp, len(payload), hashlib.sha256(payload).hexdigest()
    )
    assert attempts["count"] == 2
    assert size == len(payload)
    assert digest == hashlib.sha256(payload).hexdigest()
    assert temp.read_bytes() == payload


def test_nas_release_rate_limit_uses_reset_header_without_repeating_api_call(monkeypatch):
    import email.message
    import urllib.error
    import urllib.request
    from app import main

    headers = email.message.Message()
    headers["X-RateLimit-Remaining"] = "0"
    headers["X-RateLimit-Reset"] = "1700000120"
    error = urllib.error.HTTPError(
        "https://api.github.com/releases/latest", 403, "rate limited", headers,
        __import__("io").BytesIO(b'{"message":"API rate limit exceeded"}')
    )
    attempts = {"count": 0}
    def limited_urlopen(request, timeout):
        attempts["count"] += 1
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", limited_urlopen)
    monkeypatch.setattr(main.time, "time", lambda: 1700000000)
    monkeypatch.setattr(main.time, "sleep", lambda _seconds: pytest.fail("rate limits must not be retried immediately"))
    request = urllib.request.Request("https://api.github.com/releases/latest")
    with pytest.raises(main.GitHubRateLimitError) as caught:
        main._read_update_url_retry(request, timeout=5, max_bytes=1024)
    assert attempts["count"] == 1
    assert caught.value.retry_at == 1700000125

    secondary = urllib.error.HTTPError(
        "https://api.github.com/releases/latest", 403, "secondary rate limit",
        email.message.Message(), __import__("io").BytesIO(b'{"message":"secondary rate limit"}')
    )
    assert main._rate_limit_retry_at(secondary, 0) == 1700000060
    assert main._rate_limit_retry_at(secondary, 2) == 1700000240


def test_nas_release_rate_limit_falls_back_to_atom_and_downloads_apk(client, tmp_path, monkeypatch):
    import hashlib
    import io
    import json
    import email.message
    import urllib.error
    import urllib.request
    from app import main

    monkeypatch.setenv("BABYLOG_GITHUB_TOKEN", "test-read-only-token")
    apk_bytes = b"apk-from-atom-fallback"
    feed = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>BabyLog v9.8.8</title>
        <id>tag:github.com,2008:Repository/123/v9.8.8</id>
        <updated>2026-11-15T04:00:00Z</updated>
        <link rel="alternate" href="https://github.com/rinzaki007/BabyLog/releases/tag/v9.8.8"/>
        <content type="html">修复更新镜像同步</content>
      </entry>
    </feed>""".encode("utf-8")
    calls = []

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload
            self.read_once = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, size=-1):
            if self.read_once:
                return b""
            self.read_once = True
            return self.payload

    def fake_urlopen(request, timeout):
        url = request.full_url
        calls.append((url, request.headers))
        if "api.github.com" in url:
            assert request.get_header("Authorization") == "Bearer test-read-only-token"
            headers = email.message.Message()
            headers["X-RateLimit-Remaining"] = "0"
            headers["X-RateLimit-Reset"] = str(int(main.time.time()) + 600)
            raise urllib.error.HTTPError(
                url, 403, "rate limit exceeded", headers,
                io.BytesIO(b'{"message":"API rate limit exceeded"}')
            )
        if url == main.UPDATE_RELEASE_FEED:
            return FakeResponse(feed)
        if url.endswith("/v9.8.8/app-release.apk"):
            return FakeResponse(apk_bytes)
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    metadata = main.refresh_app_release()

    assert metadata["tag"] == "v9.8.8"
    assert metadata["size"] == len(apk_bytes)
    assert metadata["sha256"] == hashlib.sha256(apk_bytes).hexdigest()
    assert (tmp_path / "updates" / "BabyLog-v9.8.8.apk").read_bytes() == apk_bytes
    status = json.loads((tmp_path / "updates" / "status.json").read_text("utf-8"))
    assert status["source"] == "github_atom_fallback"
    assert status["api_retry_at"] > int(main.time.time())
    assert status["last_error"] is None
    assert any(url == main.UPDATE_RELEASE_FEED for url, _headers in calls)


def test_nas_release_respects_persisted_backoff_and_manual_check_cooldown(client, tmp_path, monkeypatch):
    import json
    from app import main

    update_dir = tmp_path / "updates"
    update_dir.mkdir()
    now = int(main.time.time())
    (update_dir / "status.json").write_text(json.dumps({
        "next_retry_at": now + 900,
        "manual_check_after": now + 60,
        "failure_count": 4
    }), "utf-8")

    def unexpected_urlopen(*args, **kwargs):
        pytest.fail("a request must not be sent during the persisted backoff window")

    monkeypatch.setattr("urllib.request.urlopen", unexpected_urlopen)
    with pytest.raises(main.UpdateDeferredError):
        main.refresh_app_release()
    response = client.post("/api/app-update/check")
    assert response.status_code == 200
    assert response.json()["checked"] is False
    assert "过于频繁" in response.json()["message"]


def test_web_dashboard_login_overview_and_complete_export(client):
    token = register(client, "web-dashboard@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    baby_id = str(uuid.uuid4())
    event_id = str(uuid.uuid4())
    pushed = client.post("/api/sync/push", headers=auth(token), json={"family_id": family_id, "changes": [
        {"operation_id": str(uuid.uuid4()), "entity_type": "baby", "entity_id": baby_id,
         "operation": "upsert", "payload": {"id": baby_id, "displayName": "小宝", "birthTime": 123456789}, "base_version": 0},
        {"operation_id": str(uuid.uuid4()), "entity_type": "event", "entity_id": event_id,
         "operation": "upsert", "payload": {"id": event_id, "eventType": "FEEDING", "occurredAt": 123456789,
                                             "payloadJson": "{\"amountMl\":120}"}, "base_version": 0}
    ]})
    assert pushed.status_code == 200

    # The dashboard shell is public; all personal data APIs require the account session.
    assert client.get("/").status_code == 200
    assert client.get("/api/web/overview").status_code == 401

    logged_in = client.post("/api/web/login", json={
        "email": "web-dashboard@example.test", "password": "correct-horse-battery"
    })
    assert logged_in.status_code == 200
    assert "babylog_session" in logged_in.headers.get("set-cookie", "")
    overview = client.get("/api/web/overview")
    assert overview.status_code == 200, overview.text
    assert overview.json()["counts"] == {"babies": 1, "events": 1, "photos": 0}
    assert overview.json()["babies"][0]["payload"]["displayName"] == "小宝"

    exported = client.get("/api/web/export")
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("application/zip")
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        backup = json.loads(archive.read("backup.json"))
        assert archive.getinfo("backup.json").compress_type == zipfile.ZIP_DEFLATED
    assert backup["format"] == "babylog-backup"
    assert backup["format_version"] == 2
    assert {item["entity_type"] for item in backup["records"]} == {"baby", "event"}
    assert len(backup["records"]) == 2




def test_web_console_refuses_to_guess_when_account_belongs_to_multiple_families(client):
    token = register(client, "web-multi-family@example.test")
    first_family = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    second = client.post("/api/families", headers=auth(token), json={"name": "第二个家庭"})
    assert second.status_code == 200, second.text
    second_family = second.json()["family_id"]
    assert second_family != first_family

    login = client.post("/api/web/login", json={
        "email": "web-multi-family@example.test", "password": "correct-horse-battery"
    })
    assert login.status_code == 200

    # The web console has no family selector yet. It must fail closed rather
    # than silently export, import, or display whichever family sorts first.
    for path in ("/api/web/overview", "/api/web/statistics", "/api/web/export"):
        response = client.get(path)
        assert response.status_code == 409, (path, response.text)
        assert "多个家庭" in response.json()["detail"]

    # Explicitly scoped sync APIs remain available for both memberships.
    assert client.get("/api/sync/status", headers=auth(token), params={"family_id": first_family}).status_code == 200
    assert client.get("/api/sync/status", headers=auth(token), params={"family_id": second_family}).status_code == 200


def test_web_export_can_exclude_or_include_photo_assets(client):
    token = register(client, "web-export-options@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    baby_id = str(uuid.uuid4())
    photo_id = str(uuid.uuid4())
    event_id = str(uuid.uuid4())

    avatar = client.post(
        f"/api/babies/{baby_id}/avatar", headers=auth(token),
        params={"family_id": family_id},
        files={"file": ("avatar.jpg", bytes([255, 216, 255]) + b"avatar", "image/jpeg")}
    )
    assert avatar.status_code == 200, avatar.text

    photo = client.post(
        "/api/photos/upload", headers=auth(token),
        params={"family_id": family_id, "photo_id": photo_id},
        files={"file": ("photo.jpg", bytes([255, 216, 255]) + b"photo", "image/jpeg")}
    )
    assert photo.status_code == 200, photo.text

    pushed = client.post("/api/sync/push", headers=auth(token), json={"family_id": family_id, "changes": [
        {"operation_id": str(uuid.uuid4()), "entity_type": "baby", "entity_id": baby_id,
         "operation": "upsert", "payload": {"id": baby_id, "displayName": "小宝", "hasAvatar": True}, "base_version": 0},
        {"operation_id": str(uuid.uuid4()), "entity_type": "event", "entity_id": event_id,
         "operation": "upsert", "payload": {"id": event_id, "eventType": "FEEDING", "amountMl": 120}, "base_version": 0},
        {"operation_id": str(uuid.uuid4()), "entity_type": "photo", "entity_id": photo_id,
         "operation": "upsert", "payload": {"id": photo_id, "babyId": baby_id, "caption": "满月",
                                             "takenAt": 123456789, "createdAt": 123456789,
                                             "updatedAt": 123456789, "mimeType": "image/jpeg"}, "base_version": 0},
    ]})
    assert pushed.status_code == 200, pushed.text

    login = client.post("/api/web/login", json={
        "email": "web-export-options@example.test", "password": "correct-horse-battery"
    })
    assert login.status_code == 200

    data_only = client.get("/api/web/export")
    assert data_only.status_code == 200
    with zipfile.ZipFile(io.BytesIO(data_only.content)) as archive:
        manifest = json.loads(archive.read("backup.json"))
        assert {item["entity_type"] for item in manifest["records"]} == {"baby", "event"}
        baby = next(item for item in manifest["records"] if item["entity_type"] == "baby")
        assert baby["payload"]["hasAvatar"] is False
        assert set(archive.namelist()) == {"backup.json"}

    complete = client.get("/api/web/export?include_photos=true")
    assert complete.status_code == 200
    with zipfile.ZipFile(io.BytesIO(complete.content)) as archive:
        manifest = json.loads(archive.read("backup.json"))
        assert {item["entity_type"] for item in manifest["records"]} == {"baby", "event", "photo"}
        assert "photos/" + photo_id + ".jpg" in archive.namelist()
        assert "avatars/" + baby_id + ".jpg" in archive.namelist()
        for item in manifest["records"]:
            if item.get("asset_path"):
                asset_bytes = archive.read(item["asset_path"])
                assert item["asset_sha256"] == __import__("hashlib").sha256(asset_bytes).hexdigest()


def test_web_export_fails_closed_when_referenced_media_is_missing(client):
    from app import main

    token = register(client, "web-export-missing-media@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    baby_id = str(uuid.uuid4())
    photo_id = str(uuid.uuid4())

    avatar = client.post(
        f"/api/babies/{baby_id}/avatar", headers=auth(token),
        params={"family_id": family_id},
        files={"file": ("avatar.jpg", bytes([255, 216, 255]) + b"avatar", "image/jpeg")}
    )
    assert avatar.status_code == 200, avatar.text
    photo = client.post(
        "/api/photos/upload", headers=auth(token),
        params={"family_id": family_id, "photo_id": photo_id},
        files={"file": ("photo.jpg", bytes([255, 216, 255]) + b"photo", "image/jpeg")}
    )
    assert photo.status_code == 200, photo.text
    pushed = client.post("/api/sync/push", headers=auth(token), json={"family_id": family_id, "changes": [
        {"operation_id": str(uuid.uuid4()), "entity_type": "baby", "entity_id": baby_id,
         "operation": "upsert", "payload": {"id": baby_id, "displayName": "小宝", "hasAvatar": True}, "base_version": 0},
        {"operation_id": str(uuid.uuid4()), "entity_type": "photo", "entity_id": photo_id,
         "operation": "upsert", "payload": {"id": photo_id, "babyId": baby_id, "caption": "照片",
                                             "takenAt": 123456789, "createdAt": 123456789,
                                             "updatedAt": 123456789, "mimeType": "image/jpeg"}, "base_version": 0},
    ]})
    assert pushed.status_code == 200, pushed.text
    login = client.post("/api/web/login", json={
        "email": "web-export-missing-media@example.test", "password": "correct-horse-battery"
    })
    assert login.status_code == 200

    with main.connect() as db:
        photo_row = db.execute("SELECT relative_path FROM photos WHERE id=?", (photo_id,)).fetchone()
    photo_path = main.PHOTO_DIR / photo_row["relative_path"]
    avatar_path = main.AVATAR_DIR / family_id / f"{baby_id}.jpg"

    photo_path.unlink()
    missing_photo = client.get("/api/web/export?include_photos=true")
    assert missing_photo.status_code == 409
    assert "照片文件缺失" in missing_photo.json()["detail"]

    photo_path.parent.mkdir(parents=True, exist_ok=True)
    photo_path.write_bytes(bytes([255, 216, 255]) + b"restored")
    avatar_path.unlink()
    missing_avatar = client.get("/api/web/export?include_photos=true")
    assert missing_avatar.status_code == 409
    assert "头像文件缺失" in missing_avatar.json()["detail"]

def test_web_dashboard_pagination_date_filters_and_safe_import(client):
    source_token = register(client, "web-import-source@example.test")
    family_id = client.get("/api/me", headers=auth(source_token)).json()["families"][0]["id"]
    baby_id = str(uuid.uuid4())
    changes = [{"operation_id": str(uuid.uuid4()), "entity_type": "baby", "entity_id": baby_id,
                "operation": "upsert", "payload": {"id": baby_id, "displayName": "来源宝宝", "hasAvatar": True}, "base_version": 0}]
    avatar_bytes = b"\xff\xd8\xffbaby-avatar-image"
    avatar_upload = client.post(f"/api/babies/{baby_id}/avatar?family_id={family_id}", headers=auth(source_token), files={"file": ("avatar.jpg", avatar_bytes, "image/jpeg")})
    assert avatar_upload.status_code == 200
    event_ids = []
    for stamp in (1000, 2000, 3000):
        event_id = str(uuid.uuid4()); event_ids.append(event_id)
        changes.append({"operation_id": str(uuid.uuid4()), "entity_type": "event", "entity_id": event_id,
            "operation": "upsert", "payload": {"id": event_id, "eventType": "FEEDING", "occurredAt": stamp,
                "payloadJson": '{"amountMl":120}'}, "base_version": 0})
    photo_id = str(uuid.uuid4())
    photo_bytes = b"\xff\xd8\xffbaby-photo-image"
    photo_upload = client.post(f"/api/photos/upload?family_id={family_id}&photo_id={photo_id}", headers=auth(source_token), files={"file": ("photo.jpg", photo_bytes, "image/jpeg")})
    assert photo_upload.status_code == 200
    changes.append({"operation_id": str(uuid.uuid4()), "entity_type": "photo", "entity_id": photo_id,
        "operation": "upsert", "payload": {"id": photo_id, "takenAt": 2500, "caption": "导入测试照片"}, "base_version": 0})
    pushed = client.post("/api/sync/push", headers=auth(source_token), json={"family_id": family_id, "changes": changes})
    assert pushed.status_code == 200
    source_login = client.post("/api/web/login", json={"email": "web-import-source@example.test", "password": "correct-horse-battery"})
    assert source_login.status_code == 200
    exported = client.get("/api/web/export?include_photos=true")
    assert exported.status_code == 200

    target_token = register(client, "web-import-target@example.test")
    target_login = client.post("/api/web/login", json={"email": "web-import-target@example.test", "password": "correct-horse-battery"})
    assert target_login.status_code == 200
    preview = client.post("/api/web/import/preview", headers={"Origin": "http://testserver", "Content-Type": "application/zip"}, content=exported.content)
    assert preview.status_code == 200, preview.text
    assert preview.json()["new_count"] == 5
    assert preview.json()["photo_count"] == 1
    assert preview.json()["format_version"] == 2
    assert preview.json()["integrity_verified"] is True
    imported = client.post("/api/web/import", headers={"Origin": "http://testserver", "Content-Type": "application/zip"}, content=exported.content)
    assert imported.status_code == 200, imported.text
    assert imported.json() == {"imported": 5, "skipped_existing": 0}
    target_family = client.get("/api/me", headers=auth(target_token)).json()["families"][0]["id"]
    target_overview = client.get("/api/web/overview?photo_limit=10")
    imported_photo_id = target_overview.json()["photos"][0]["id"]
    assert imported_photo_id != photo_id
    restored_photo = client.get(f"/api/photos/{imported_photo_id}?family_id={target_family}")
    assert restored_photo.status_code == 200 and restored_photo.content == photo_bytes
    restored_avatar = client.get(f"/api/babies/{baby_id}/avatar?family_id={target_family}")
    assert restored_avatar.status_code == 200 and restored_avatar.content == avatar_bytes
    repeated = client.post("/api/web/import", headers={"Origin": "http://testserver", "Content-Type": "application/zip"}, content=exported.content)
    assert repeated.status_code == 200
    assert repeated.json() == {"imported": 0, "skipped_existing": 5}
    overview = client.get("/api/web/overview?event_limit=1&event_offset=1")
    assert overview.status_code == 200
    assert overview.json()["pagination"]["events"]["total"] == 3
    assert len(overview.json()["events"]) == 1
    filtered = client.get("/api/web/overview?event_from=1500&event_to=2500&event_limit=10")
    assert filtered.status_code == 200
    assert [item["payload"]["occurredAt"] for item in filtered.json()["events"]] == [2000]
    assert filtered.json()["counts"]["events"] == 3


@pytest.mark.parametrize(("entity_type", "asset_path", "payload"), [
    ("photo", "photos/00000000-0000-0000-0000-000000000001.jpg",
     {"id": "00000000-0000-0000-0000-000000000001"}),
    ("baby", "avatars/00000000-0000-0000-0000-000000000002.jpg",
     {"id": "00000000-0000-0000-0000-000000000002", "hasAvatar": True}),
])
def test_web_import_rejects_media_with_invalid_image_signature(tmp_path, entity_type, asset_path, payload):
    from app import main

    entity_id = payload["id"]
    backup = {
        "format": "babylog-backup",
        "format_version": 1,
        "records": [{
            "entity_type": entity_type,
            "entity_id": entity_id,
            "payload": payload,
            "asset_path": asset_path,
        }],
    }
    archive_path = tmp_path / "invalid-media.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("backup.json", json.dumps(backup))
        # A valid ZIP entry and CRC, but not a JPEG image.
        archive.writestr(asset_path, b"this is not a JPEG image")

    with pytest.raises(main.HTTPException) as error:
        main._parse_web_backup(archive_path)
    assert error.value.status_code == 400
    assert "图片格式不符" in error.value.detail



def test_web_import_rejects_media_sha256_mismatch(tmp_path):
    from app import main

    entity_id = "00000000-0000-0000-0000-000000000001"
    asset_path = f"photos/{entity_id}.jpg"
    manifest = {
        "format": "babylog-backup",
        "format_version": 2,
        "records": [{
            "entity_type": "photo",
            "entity_id": entity_id,
            "payload": {"id": entity_id},
            "asset_path": asset_path,
            "asset_sha256": "0" * 64,
        }],
    }
    archive_path = tmp_path / "bad-digest.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("backup.json", json.dumps(manifest))
        archive.writestr(asset_path, b"\xff\xd8\xffvalid-jpeg-signature")

    with pytest.raises(main.HTTPException) as error:
        main._parse_web_backup(archive_path)
    assert error.value.status_code == 400
    assert "SHA-256" in error.value.detail


def test_web_import_rejects_v2_asset_without_sha256(tmp_path):
    from app import main

    entity_id = "00000000-0000-0000-0000-000000000001"
    asset_path = f"photos/{entity_id}.jpg"
    manifest = {
        "format": "babylog-backup",
        "format_version": 2,
        "records": [{
            "entity_type": "photo",
            "entity_id": entity_id,
            "payload": {"id": entity_id},
            "asset_path": asset_path,
        }],
    }
    archive_path = tmp_path / "missing-digest.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("backup.json", json.dumps(manifest))
        archive.writestr(asset_path, b"\xff\xd8\xffvalid-jpeg-signature")

    with pytest.raises(main.HTTPException) as error:
        main._parse_web_backup(archive_path)
    assert error.value.status_code == 400
    assert "SHA-256" in error.value.detail


def test_web_import_rejects_invalid_archive_without_changing_existing_data(client):
    token = register(client, "web-import-invalid@example.test")
    client.post("/api/web/login", json={"email": "web-import-invalid@example.test", "password": "correct-horse-battery"})
    invalid = client.post("/api/web/import", headers={"Origin": "http://testserver", "Content-Type": "application/zip"}, content=b"not a zip")
    assert invalid.status_code == 400
    overview = client.get("/api/web/overview")
    assert overview.status_code == 200
    assert overview.json()["counts"] == {"babies": 0, "events": 0, "photos": 0}


def test_web_import_rejects_empty_raw_body_and_oversized_content_length(client):
    register(client, "web-import-limits@example.test")
    client.post("/api/web/login", json={"email": "web-import-limits@example.test", "password": "correct-horse-battery"})
    headers = {"Origin": "http://testserver", "Content-Type": "application/zip"}
    empty = client.post("/api/web/import/preview", headers=headers, content=b"")
    assert empty.status_code == 400
    oversized = client.post("/api/web/import/preview", headers={**headers, "Content-Length": str(512 * 1024 * 1024 + 1)}, content=b"x")
    assert oversized.status_code == 413

def test_web_cookie_auth_rejects_cross_origin_mutations(client):
    register(client, "web-csrf@example.test")
    login = client.post("/api/web/login", json={
        "email": "web-csrf@example.test", "password": "correct-horse-battery"
    })
    assert login.status_code == 200
    denied = client.post("/api/families", headers={"Origin": "https://attacker.example"},
                         json={"name": "不应创建"})
    assert denied.status_code == 403
    allowed = client.post("/api/families", headers={"Origin": "http://testserver"},
                          json={"name": "我的家庭"})
    assert allowed.status_code == 200



def test_web_statistics_and_all_event_categories_are_visible(client):
    import time

    token = register(client, "web-statistics@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    now = int(time.time() * 1000)
    samples = [
        ("FEEDING", {"method": "配方奶", "amountMl": 120}),
        ("DIAPER", {"urine": True, "stool": False}),
        ("SLEEP", {"durationMinutes": 90}),
        ("GROWTH", {"weightGrams": 6500, "lengthCm": 62.5, "headCircumferenceCm": 41}),
        ("SOLID_FOOD", {"foodName": "米粉", "amount": 10, "unit": "g", "eatingStatus": "正常"}),
        ("SUPPLEMENT", {"supplementName": "维生素D3", "amount": 1, "unit": "滴"}),
        ("VACCINE", {"vaccineName": "乙肝疫苗", "dose": "第 1 剂", "clinic": "社区门诊"}),
    ]
    changes = []
    for event_type, details in samples + [("FEEDING", {"amountMl": 200})]:
        event_id = str(uuid.uuid4())
        occurred_at = now if details.get("amountMl") != 200 else now - 100 * 86400000
        changes.append({
            "operation_id": str(uuid.uuid4()),
            "entity_type": "event",
            "entity_id": event_id,
            "operation": "upsert",
            "payload": {
                "id": event_id,
                "eventType": event_type,
                "occurredAt": occurred_at,
                "payloadJson": json.dumps(details, ensure_ascii=False),
            },
            "base_version": 0,
        })

    pushed = client.post(
        "/api/sync/push",
        headers=auth(token),
        json={"family_id": family_id, "changes": changes},
    )
    assert pushed.status_code == 200, pushed.text

    overview = client.get("/api/web/overview?event_limit=20", headers=auth(token))
    assert overview.status_code == 200
    assert overview.json()["counts"]["events"] == len(samples) + 1
    assert {item["payload"]["eventType"] for item in overview.json()["events"]} == {
        event_type for event_type, _details in samples
    }
    assert next(item for item in overview.json()["events"]
                if item["payload"]["eventType"] == "SUPPLEMENT")["details"]["supplementName"] == "维生素D3"

    stats = client.get("/api/web/statistics?days=7", headers=auth(token))
    assert stats.status_code == 200, stats.text
    body = stats.json()
    assert body["days"] == 7
    assert body["totals"]["feeding_count"] == 1
    assert body["totals"]["milk_ml"] == 120
    assert body["totals"]["sleep_minutes"] == 90
    assert body["totals"]["solid_food_count"] == 1
    assert body["totals"]["supplement_count"] == 1
    assert body["totals"]["diaper_count"] == 1
    assert body["totals"]["vaccine_count"] == 1
    assert body["totals"]["growth_count"] == 1
    assert body["type_counts"]["SOLID_FOOD"] == 1
    assert body["type_counts"]["SUPPLEMENT"] == 1
    assert len(body["daily"]) == 7
    assert "no-store" in stats.headers["Cache-Control"]
    assert sum(day["milk_ml"] for day in body["daily"]) == 120
    assert body["growth"][-1]["weight_kg"] == 6.5
    assert body["growth"][-1]["length_cm"] == 62.5

    assert client.get("/api/web/statistics?days=14", headers=auth(token)).status_code == 422
    assert client.get("/api/web/statistics?days=30").status_code == 401


def test_web_page_uses_app_icon_and_exposes_statistics_tab(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "/static/babylog-icon.svg" in page.text
    assert "统计报表" in page.text
    icon = client.get("/static/babylog-icon.svg")
    assert icon.status_code == 200
    assert "<svg" in icon.text


def test_web_overview_filters_events_by_multiple_categories(client):
    token = register(client, "web-event-filter@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    changes = []
    for event_type in ("FEEDING", "DIAPER", "GROWTH", "SUPPLEMENT", "SOLID_FOOD"):
        event_id = str(uuid.uuid4())
        changes.append({
            "operation_id": str(uuid.uuid4()),
            "entity_type": "event",
            "entity_id": event_id,
            "operation": "upsert",
            "payload": {
                "id": event_id,
                "babyId": "baby-filter-test",
                "eventType": event_type,
                "occurredAt": int(time.time() * 1000),
                "payloadJson": json.dumps({"amountMl": 90, "supplementName": "D3"}),
            },
            "base_version": 0,
        })
    pushed = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id, "changes": changes
    })
    assert pushed.status_code == 200, pushed.text

    login = client.post("/api/web/login", json={
        "email": "web-event-filter@example.test", "password": "correct-horse-battery"
    })
    assert login.status_code == 200

    filtered = client.get("/api/web/overview?event_types=DIAPER,SUPPLEMENT&event_limit=20")
    assert filtered.status_code == 200, filtered.text
    assert {item["payload"]["eventType"] for item in filtered.json()["events"]} == {"DIAPER", "SUPPLEMENT"}
    assert filtered.json()["pagination"]["events"]["total"] == 2

    invalid = client.get("/api/web/overview?event_types=FEEDING,UNKNOWN")
    assert invalid.status_code == 422


def test_web_statistics_growth_curve_keeps_measurements_outside_daily_window(client):
    token = register(client, "web-growth-history@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    now = int(time.time() * 1000)
    changes = []
    for days_ago, weight in ((240, 4200), (120, 5600), (2, 6800)):
        event_id = str(uuid.uuid4())
        changes.append({
            "operation_id": str(uuid.uuid4()),
            "entity_type": "event",
            "entity_id": event_id,
            "operation": "upsert",
            "payload": {
                "id": event_id,
                "babyId": "baby-growth-history",
                "eventType": "GROWTH",
                "occurredAt": now - days_ago * 86400000,
                "payloadJson": json.dumps({
                    "weightGrams": weight,
                    "lengthCm": 54 + (240 - days_ago) * 0.04,
                    "headCircumferenceCm": 36 + (240 - days_ago) * 0.02,
                }),
            },
            "base_version": 0,
        })
    pushed = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id, "changes": changes
    })
    assert pushed.status_code == 200, pushed.text

    stats = client.get("/api/web/statistics?days=7", headers=auth(token))
    assert stats.status_code == 200
    growth = stats.json()["growth"]
    assert len(growth) == 3
    assert [point["weight_kg"] for point in growth] == [4.2, 5.6, 6.8]
    assert all(point["baby_id"] == "baby-growth-history" for point in growth)


def test_web_photo_download_routes_support_single_and_zip_downloads_without_cross_family_access(client):
    token = register(client, "web-photo-download@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    photo_id = str(uuid.uuid4())
    photo_bytes = b"\xff\xd8\xffBabyLog-original-photo"
    uploaded = client.post(
        "/api/photos/upload",
        headers=auth(token),
        params={"family_id": family_id, "photo_id": photo_id},
        files={"file": ("original.jpg", photo_bytes, "image/jpeg")},
    )
    assert uploaded.status_code == 200, uploaded.text

    pushed = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id,
        "changes": [{
            "operation_id": str(uuid.uuid4()),
            "entity_type": "photo",
            "entity_id": photo_id,
            "operation": "upsert",
            "payload": {
                "id": photo_id,
                "babyId": "baby-photo-download",
                "caption": "月龄照片",
                "takenAt": int(time.time() * 1000),
            },
            "base_version": 0,
        }],
    })
    assert pushed.status_code == 200, pushed.text

    login = client.post("/api/web/login", json={
        "email": "web-photo-download@example.test", "password": "correct-horse-battery"
    })
    assert login.status_code == 200

    single = client.get(f"/api/web/photos/{photo_id}/download")
    assert single.status_code == 200
    assert single.content == photo_bytes
    assert "attachment" in single.headers.get("content-disposition", "").lower()

    zipped = client.post(
        "/api/web/photos/download",
        headers={"Origin": "http://testserver"},
        json={"photo_ids": [photo_id, photo_id]},
    )
    assert zipped.status_code == 200, zipped.text
    with zipfile.ZipFile(io.BytesIO(zipped.content)) as archive:
        names = archive.namelist()
        assert len(names) == 1
        assert archive.read(names[0]) == photo_bytes

    other_token = register(client, "web-photo-other-family@example.test")
    other_login = client.post("/api/web/login", json={
        "email": "web-photo-other-family@example.test", "password": "correct-horse-battery"
    })
    assert other_login.status_code == 200
    forbidden = client.get(f"/api/web/photos/{photo_id}/download")
    assert forbidden.status_code == 404


def test_web_dashboard_groups_overview_and_album_instead_of_a_separate_babies_tab(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "最近添加记录" in page.text
    assert "成长测量与生长曲线" in page.text
    assert "成长相册 · 时间线" in page.text
    assert "日常照护趋势" in page.text
    assert '["babies","宝宝档案"]' not in page.text
    assert "打包下载所选照片" in page.text
    assert "contextmenu" in page.text


def test_web_import_rolls_back_database_and_new_media_when_later_media_collides(client):
    source_token = register(client, "web-import-rollback-source@example.test")
    source_family = client.get("/api/me", headers=auth(source_token)).json()["families"][0]["id"]
    baby_one = "00000000-0000-0000-0000-000000000001"
    baby_two = "00000000-0000-0000-0000-000000000002"

    for baby_id, content in ((baby_one, b"\xff\xd8\xfffirst-avatar"), (baby_two, b"\xff\xd8\xffsecond-avatar")):
        uploaded = client.post(
            f"/api/babies/{baby_id}/avatar?family_id={source_family}",
            headers=auth(source_token),
            files={"file": ("avatar.jpg", content, "image/jpeg")},
        )
        assert uploaded.status_code == 200, uploaded.text

    pushed = client.post("/api/sync/push", headers=auth(source_token), json={
        "family_id": source_family,
        "changes": [
            {"operation_id": str(uuid.uuid4()), "entity_type": "baby", "entity_id": baby_id,
             "operation": "upsert", "payload": {"id": baby_id, "displayName": baby_id, "hasAvatar": True},
             "base_version": 0}
            for baby_id in (baby_one, baby_two)
        ],
    })
    assert pushed.status_code == 200, pushed.text
    assert client.post("/api/web/login", json={
        "email": "web-import-rollback-source@example.test", "password": "correct-horse-battery"
    }).status_code == 200
    exported = client.get("/api/web/export?include_photos=true")
    assert exported.status_code == 200

    target_token = register(client, "web-import-rollback-target@example.test")
    target_family = client.get("/api/me", headers=auth(target_token)).json()["families"][0]["id"]
    import app.main as main
    target_folder = main.AVATAR_DIR / target_family
    target_folder.mkdir(parents=True, exist_ok=True)
    protected_file = target_folder / f"{baby_two}.jpg"
    protected_file.write_bytes(b"pre-existing-user-file")

    assert client.post("/api/web/login", json={
        "email": "web-import-rollback-target@example.test", "password": "correct-horse-battery"
    }).status_code == 200
    imported = client.post(
        "/api/web/import",
        headers={"Origin": "http://testserver", "Content-Type": "application/zip"},
        content=exported.content,
    )
    assert imported.status_code == 409
    overview = client.get("/api/web/overview")
    assert overview.status_code == 200
    assert overview.json()["counts"] == {"babies": 0, "events": 0, "photos": 0}
    assert not (target_folder / f"{baby_one}.jpg").exists()
    assert protected_file.read_bytes() == b"pre-existing-user-file"



def test_web_import_keeps_v1_data_only_backup_compatible_when_optional_fields_are_absent(client):
    token = register(client, "web-import-v1-compat@example.test")
    assert client.post("/api/web/login", json={
        "email": "web-import-v1-compat@example.test", "password": "correct-horse-battery"
    }).status_code == 200

    baby_id = str(uuid.uuid4())
    event_id = str(uuid.uuid4())
    # Early v1 backups may omit server bookkeeping fields. Data-only exports
    # also intentionally omit avatar files and clear hasAvatar on the manifest.
    manifest = {
        "format": "babylog-backup",
        "format_version": 1,
        "exported_at": 1,
        "family_name": "旧设备家庭",
        "records": [
            {
                "entity_type": "baby",
                "entity_id": baby_id,
                "payload": {"id": baby_id, "displayName": "旧备份宝宝", "hasAvatar": True},
            },
            {
                "entity_type": "event",
                "entity_id": event_id,
                "payload": {
                    "id": event_id,
                    "eventType": "FEEDING",
                    "occurredAt": 123456789,
                    "payloadJson": json.dumps({"amountMl": 120}),
                },
            },
        ],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("backup.json", json.dumps(manifest, ensure_ascii=False))

    headers = {"Origin": "http://testserver", "Content-Type": "application/zip"}
    imported = client.post("/api/web/import", headers=headers, content=buffer.getvalue())
    assert imported.status_code == 200, imported.text
    assert imported.json() == {"imported": 2, "skipped_existing": 0}

    overview = client.get("/api/web/overview?event_limit=10")
    assert overview.status_code == 200
    assert overview.json()["counts"] == {"babies": 1, "events": 1, "photos": 0}
    baby = overview.json()["babies"][0]["payload"]
    assert baby["id"] == baby_id
    assert baby["displayName"] == "旧备份宝宝"
    assert baby["hasAvatar"] is False
    event = overview.json()["events"][0]["payload"]
    assert event["id"] == event_id
    assert event["eventType"] == "FEEDING"
    assert json.loads(event["payloadJson"])["amountMl"] == 120

    repeated = client.post("/api/web/import", headers=headers, content=buffer.getvalue())
    assert repeated.status_code == 200
    assert repeated.json() == {"imported": 0, "skipped_existing": 2}


def test_web_import_rejects_unsupported_backup_version_without_mutating_data(client):
    register(client, "web-import-future-version@example.test")
    assert client.post("/api/web/login", json={
        "email": "web-import-future-version@example.test", "password": "correct-horse-battery"
    }).status_code == 200

    manifest = {
        "format": "babylog-backup",
        "format_version": 999,
        "records": [],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("backup.json", json.dumps(manifest))

    response = client.post(
        "/api/web/import",
        headers={"Origin": "http://testserver", "Content-Type": "application/zip"},
        content=buffer.getvalue(),
    )
    assert response.status_code == 400
    overview = client.get("/api/web/overview")
    assert overview.status_code == 200
    assert overview.json()["counts"] == {"babies": 0, "events": 0, "photos": 0}

@pytest.mark.parametrize("snapshot_mode", ["omitted", "explicit_delete"])
def test_authoritative_snapshot_removes_deleted_photo_file_only_after_commit(client, snapshot_mode):
    from app import main as server_main

    token = register(client, f"snapshot-photo-{snapshot_mode}@example.test")
    family_id = client.post(
        "/api/families", headers=auth(token), json={"name": "snapshot photo"}
    ).json()["family_id"]
    photo_id = str(uuid.uuid4())
    uploaded = client.post(
        "/api/photos/upload",
        headers=auth(token),
        params={"family_id": family_id, "photo_id": photo_id},
        files={"file": ("photo.jpg", b"\xff\xd8\xffphoto-data", "image/jpeg")},
    )
    assert uploaded.status_code == 200, uploaded.text

    pushed = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id,
        "changes": [{
            "operation_id": str(uuid.uuid4()),
            "entity_type": "photo",
            "entity_id": photo_id,
            "operation": "upsert",
            "payload": {"id": photo_id, "takenAt": 123456789},
            "base_version": 0,
        }],
    })
    assert pushed.status_code == 200
    with server_main.connect() as db:
        photo_meta = db.execute(
            "SELECT relative_path FROM photos WHERE id=? AND family_id=?",
            (photo_id, family_id),
        ).fetchone()
    photo_path = server_main.PHOTO_DIR / photo_meta["relative_path"]
    assert photo_path.is_file()

    items = []
    if snapshot_mode == "explicit_delete":
        items = [{
            "operation_id": str(uuid.uuid4()),
            "entity_type": "photo",
            "entity_id": photo_id,
            "operation": "delete",
            "payload": {"id": photo_id},
        }]

    replaced = client.post("/api/sync/authoritative-snapshot", headers=auth(token), json={
        "family_id": family_id,
        "items": items,
    })
    assert replaced.status_code == 200, replaced.text
    assert not photo_path.exists()
    assert client.get(
        f"/api/photos/{photo_id}", headers=auth(token), params={"family_id": family_id}
    ).status_code == 404


@pytest.mark.parametrize("snapshot_mode", ["omitted", "explicit_delete"])
def test_authoritative_snapshot_removes_deleted_avatar_file(client, snapshot_mode):
    from app import main as server_main

    token = register(client, f"snapshot-avatar-{snapshot_mode}@example.test")
    family_id = client.post(
        "/api/families", headers=auth(token), json={"name": "snapshot avatar"}
    ).json()["family_id"]
    baby_id = str(uuid.uuid4())
    uploaded = client.post(
        f"/api/babies/{baby_id}/avatar",
        headers=auth(token),
        params={"family_id": family_id},
        files={"file": ("avatar.jpg", b"\xff\xd8\xffavatar-data", "image/jpeg")},
    )
    assert uploaded.status_code == 200, uploaded.text

    pushed = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id,
        "changes": [{
            "operation_id": str(uuid.uuid4()),
            "entity_type": "baby",
            "entity_id": baby_id,
            "operation": "upsert",
            "payload": {"id": baby_id, "displayName": "宝宝", "hasAvatar": True},
            "base_version": 0,
        }],
    })
    assert pushed.status_code == 200
    avatar_path = server_main.AVATAR_DIR / family_id / f"{baby_id}.jpg"
    assert avatar_path.is_file()

    items = []
    if snapshot_mode == "explicit_delete":
        items = [{
            "operation_id": str(uuid.uuid4()),
            "entity_type": "baby",
            "entity_id": baby_id,
            "operation": "delete",
            "payload": {"id": baby_id},
        }]

    replaced = client.post("/api/sync/authoritative-snapshot", headers=auth(token), json={
        "family_id": family_id,
        "items": items,
    })
    assert replaced.status_code == 200, replaced.text
    assert not avatar_path.exists()
    assert client.get(
        f"/api/babies/{baby_id}/avatar",
        headers=auth(token),
        params={"family_id": family_id},
    ).status_code == 404


def test_sync_push_deleting_baby_removes_nas_avatar_after_commit(client):
    from app import main as server_main

    token = register(client, "sync-delete-avatar@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    baby_id = str(uuid.uuid4())
    uploaded = client.post(
        f"/api/babies/{baby_id}/avatar?family_id={family_id}",
        headers=auth(token),
        files={"file": ("avatar.jpg", b"\xff\xd8\xffsynced-avatar", "image/jpeg")},
    )
    assert uploaded.status_code == 200, uploaded.text

    created = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id,
        "changes": [{
            "operation_id": str(uuid.uuid4()),
            "entity_type": "baby",
            "entity_id": baby_id,
            "operation": "upsert",
            "payload": {"id": baby_id, "displayName": "宝宝", "hasAvatar": True},
            "base_version": 0,
        }],
    })
    assert created.status_code == 200, created.text
    avatar_path = server_main.AVATAR_DIR / family_id / f"{baby_id}.jpg"
    assert avatar_path.is_file()

    deleted = client.post("/api/sync/push", headers=auth(token), json={
        "family_id": family_id,
        "changes": [{
            "operation_id": str(uuid.uuid4()),
            "entity_type": "baby",
            "entity_id": baby_id,
            "operation": "delete",
            "payload": {"id": baby_id},
            "base_version": 1,
        }],
    })
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["accepted"]
    assert not avatar_path.exists()
    assert client.get(
        f"/api/babies/{baby_id}/avatar",
        headers=auth(token),
        params={"family_id": family_id},
    ).status_code == 404


def test_web_import_cleans_partial_media_temp_file_after_interrupted_copy(client, monkeypatch):
    token = register(client, "web-import-partial-copy@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    assert client.post("/api/web/login", json={
        "email": "web-import-partial-copy@example.test", "password": "correct-horse-battery"
    }).status_code == 200
    baby_id = str(uuid.uuid4())
    manifest = {
        "format": "babylog-backup",
        "format_version": 1,
        "exported_at": 1,
        "family_name": "测试家庭",
        "records": [{
            "entity_type": "baby",
            "entity_id": baby_id,
            "payload": {"id": baby_id, "displayName": "测试宝宝", "hasAvatar": True},
            "version": 1,
            "updated_at": 1,
            "asset_path": f"avatars/{baby_id}.jpg",
        }],
    }
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        archive.writestr("backup.json", json.dumps(manifest))
        archive.writestr(f"avatars/{baby_id}.jpg", bytes([255, 216, 255]) + b"avatar-content")

    import app.main as main

    def interrupted_copy(source, output, length=0):
        output.write(b"partial-avatar")
        raise OSError("simulated interrupted media copy")

    monkeypatch.setattr(main.shutil, "copyfileobj", interrupted_copy)
    with pytest.raises(OSError, match="simulated interrupted media copy"):
        client.post(
            "/api/web/import",
            headers={"Origin": "http://testserver", "Content-Type": "application/zip"},
            content=archive_bytes.getvalue(),
        )

    avatar_folder = main.AVATAR_DIR / family_id
    assert not (avatar_folder / f"{baby_id}.jpg").exists()
    assert not list(avatar_folder.glob("*.import"))
    overview = client.get("/api/web/overview", headers=auth(token))
    assert overview.status_code == 200
    assert overview.json()["counts"] == {"babies": 0, "events": 0, "photos": 0}


def test_uploaded_photo_and_avatar_are_fsynced_before_publish(client, monkeypatch):
    token = register(client, "media-fsync@example.test")
    family_id = client.get("/api/me", headers=auth(token)).json()["families"][0]["id"]
    import app.main as main

    original_fsync = main.os.fsync
    synced = []
    synced_directories = []

    def track_fsync(fd):
        synced.append(fd)
        return original_fsync(fd)

    def track_directory_sync(path):
        synced_directories.append(main.Path(path))
        # Keep this test focused on ordering/call coverage; the helper's actual
        # directory-fsync behavior is verified separately below.

    monkeypatch.setattr(main.os, "fsync", track_fsync)
    monkeypatch.setattr(main, "_fsync_directory", track_directory_sync)
    photo = client.post(
        "/api/photos/upload",
        headers=auth(token),
        params={"family_id": family_id, "photo_id": str(uuid.uuid4())},
        files={"file": ("photo.jpg", bytes([255, 216, 255]) + b"photo", "image/jpeg")},
    )
    assert photo.status_code == 200, photo.text

    avatar_id = str(uuid.uuid4())
    avatar = client.post(
        f"/api/babies/{avatar_id}/avatar",
        headers=auth(token),
        params={"family_id": family_id},
        files={"file": ("avatar.jpg", bytes([255, 216, 255]) + b"avatar", "image/jpeg")},
    )
    assert avatar.status_code == 200, avatar.text
    assert len(synced) == 2
    assert main.DATA_DIR in synced_directories
    assert main.PHOTO_DIR in synced_directories
    assert main.PHOTO_DIR / family_id in synced_directories
    assert main.AVATAR_DIR in synced_directories
    assert main.AVATAR_DIR / family_id in synced_directories


def test_directory_fsync_syncs_directory_descriptor(client, monkeypatch):
    import app.main as main

    synced_modes = []
    original_fsync = main.os.fsync

    def track_fsync(fd):
        synced_modes.append(main.os.fstat(fd).st_mode)
        return original_fsync(fd)

    monkeypatch.setattr(main.os, "fsync", track_fsync)
    folder = main.DATA_DIR / "directory-fsync-test"
    folder.mkdir()
    main._fsync_directory(folder)
    import stat
    assert len(synced_modes) == 1
    assert stat.S_ISDIR(synced_modes[0])


def test_startup_media_temp_cleanup_removes_only_recognized_stale_files(client):
    from app import main

    family_id = str(uuid.uuid4())
    photo_folder = main.PHOTO_DIR / family_id
    avatar_folder = main.AVATAR_DIR / family_id
    photo_folder.mkdir(parents=True, exist_ok=True)
    avatar_folder.mkdir(parents=True, exist_ok=True)

    photo_part = photo_folder / f".{uuid.uuid4()}-Ab12Cd.part"
    avatar_part = avatar_folder / f".{uuid.uuid4()}-XyZ789.jpg.part"
    import_temp = photo_folder / f"{uuid.uuid4()}.webp.import"
    recent_part = photo_folder / f".{uuid.uuid4()}-Recent1.part"
    real_photo = photo_folder / f"{uuid.uuid4()}-original.jpg"
    unknown_temp = photo_folder / "user-upload.part"
    real_avatar = avatar_folder / f"{uuid.uuid4()}.jpg"

    for path in (photo_part, avatar_part, import_temp, recent_part, real_photo, unknown_temp, real_avatar):
        path.write_bytes(b"keep-or-clean")
    old_time = 1_700_000_000
    for path in (photo_part, avatar_part, import_temp, unknown_temp):
        os.utime(path, (old_time, old_time))
    os.utime(recent_part, (1_800_000_000, 1_800_000_000))

    removed = main._cleanup_stale_media_temps(now=1_800_000_000)

    assert removed == 3
    assert not photo_part.exists()
    assert not avatar_part.exists()
    assert not import_temp.exists()
    assert recent_part.is_file()
    assert real_photo.is_file()
    assert unknown_temp.is_file()
    assert real_avatar.is_file()


def test_media_temp_cleanup_preserves_recent_import_and_symlink(client):
    from app import main

    folder = main.PHOTO_DIR / str(uuid.uuid4())
    folder.mkdir(parents=True, exist_ok=True)
    recent_import = folder / f"{uuid.uuid4()}.jpg.import"
    target = folder / "outside-data.bin"
    link = folder / f".{uuid.uuid4()}-Link123.part"
    recent_import.write_bytes(b"recent")
    target.write_bytes(b"important")
    now = int(time.time())
    os.utime(recent_import, (now, now))
    try:
        link.symlink_to(target)
        os.utime(link, (now - 48 * 60 * 60, now - 48 * 60 * 60), follow_symlinks=False)
    except (OSError, NotImplementedError):
        link = None

    main._cleanup_stale_media_temps(now=now)

    assert recent_import.is_file()
    assert target.read_bytes() == b"important"
    if link is not None:
        assert link.is_symlink()


def test_orphan_media_cleanup_removes_only_old_unreferenced_known_media(client):
    from app import main

    family_id = str(uuid.uuid4())
    referenced_baby_id = str(uuid.uuid4())
    orphan_baby_id = str(uuid.uuid4())
    photo_folder = main.PHOTO_DIR / family_id
    avatar_folder = main.AVATAR_DIR / family_id
    photo_folder.mkdir(parents=True, exist_ok=True)
    avatar_folder.mkdir(parents=True, exist_ok=True)

    referenced_photo_id = str(uuid.uuid4())
    orphan_photo_id = str(uuid.uuid4())
    referenced_photo = photo_folder / f"{referenced_photo_id}-{uuid.uuid4().hex}.jpg"
    orphan_photo = photo_folder / f"{orphan_photo_id}-{uuid.uuid4().hex}.jpg"
    imported_orphan = photo_folder / f"{uuid.uuid4()}.webp"
    recent_orphan = photo_folder / f"{uuid.uuid4()}.png"
    unknown_file = photo_folder / "user-photo.jpg"
    referenced_avatar = avatar_folder / f"{referenced_baby_id}.jpg"
    orphan_avatar = avatar_folder / f"{orphan_baby_id}.jpg"

    for path in (referenced_photo, orphan_photo, imported_orphan, recent_orphan,
                 unknown_file, referenced_avatar, orphan_avatar):
        path.write_bytes(b"media")
    now = int(time.time())
    old_time = now - 48 * 60 * 60
    for path in (referenced_photo, orphan_photo, imported_orphan, unknown_file,
                 referenced_avatar, orphan_avatar):
        os.utime(path, (old_time, old_time))
    os.utime(recent_orphan, (now, now))

    with main.connect() as db:
        db.execute("INSERT INTO photos VALUES (?,?,?,?,?,?)", (
            referenced_photo_id, family_id,
            str(referenced_photo.relative_to(main.PHOTO_DIR)),
            "image/jpeg", referenced_photo.stat().st_size, now
        ))
        db.execute("INSERT INTO records VALUES (?,?,?,?,?,?,0)", (
            family_id, "baby", referenced_baby_id,
            json.dumps({"id": referenced_baby_id, "hasAvatar": True}), 1, now
        ))

    removed = main._cleanup_orphan_media_files(now=now)

    assert removed == {"photos": 2, "avatars": 1}
    assert referenced_photo.is_file()
    assert referenced_avatar.is_file()
    assert not orphan_photo.exists()
    assert not imported_orphan.exists()
    assert not orphan_avatar.exists()
    assert recent_orphan.is_file()
    assert unknown_file.is_file()


def test_orphan_avatar_cleanup_fails_closed_on_unreadable_baby_record(client):
    from app import main

    family_id = str(uuid.uuid4())
    baby_id = str(uuid.uuid4())
    folder = main.AVATAR_DIR / family_id
    folder.mkdir(parents=True, exist_ok=True)
    avatar = folder / f"{baby_id}.jpg"
    avatar.write_bytes(b"keep")
    old_time = int(time.time()) - 48 * 60 * 60
    os.utime(avatar, (old_time, old_time))

    with main.connect() as db:
        db.execute("INSERT INTO records VALUES (?,?,?,?,?,?,0)", (
            family_id, "baby", baby_id, "{invalid-json", 1, old_time
        ))

    main._cleanup_orphan_media_files(now=int(time.time()))

    assert avatar.is_file()


def test_web_logout_rejects_cross_origin_requests(client):
    register(client, "logout-origin@example.test")
    login = client.post("/api/web/login", json={
        "email": "logout-origin@example.test",
        "password": "correct-horse-battery",
    })
    assert login.status_code == 200
    assert client.cookies.get("babylog_session")

    rejected = client.post("/api/web/logout", headers={"Origin": "https://attacker.example"})
    assert rejected.status_code == 403
    assert client.cookies.get("babylog_session")

    accepted = client.post("/api/web/logout", headers={"Origin": "http://testserver"})
    assert accepted.status_code == 200
    assert not client.cookies.get("babylog_session")



def test_login_rate_limit_reserves_in_flight_attempts_atomically(client, monkeypatch):
    import app.main as main
    from fastapi import HTTPException

    monkeypatch.setattr(main, "_login_rate_key", lambda request, identifier: "shared-test-key")
    request = object()

    for _ in range(main._LOGIN_MAX_ATTEMPTS):
        main._check_login_rate(request, "account")
    with pytest.raises(HTTPException) as blocked:
        main._check_login_rate(request, "account")
    assert blocked.value.status_code == 429

    for _ in range(main._LOGIN_MAX_ATTEMPTS):
        main._finish_login_attempt(request, "account", False)
    with pytest.raises(HTTPException) as failed_attempts_blocked:
        main._check_login_rate(request, "account")
    assert failed_attempts_blocked.value.status_code == 429


def test_login_rate_limit_releases_reservation_without_counting_internal_error(client, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "_login_rate_key", lambda request, identifier: "internal-error-key")
    request = object()
    main._check_login_rate(request, "account")
    main._finish_login_attempt(request, "account", None)
    assert main._LOGIN_IN_FLIGHT.get("internal-error-key", 0) == 0
    assert not main._LOGIN_ATTEMPTS.get("internal-error-key")


def test_login_rate_limit_capacity_never_evicts_active_buckets(client, monkeypatch):
    import app.main as main
    from fastapi import HTTPException

    monkeypatch.setattr(main, "_login_rate_key", lambda request, identifier: identifier)
    request = object()
    main._LOGIN_ATTEMPTS["protected-account"].extend([time.monotonic()] * main._LOGIN_MAX_ATTEMPTS)
    for index in range(main._LOGIN_MAX_KEYS - 1):
        main._LOGIN_ATTEMPTS[f"filler-{index}"].append(time.monotonic())

    with pytest.raises(HTTPException) as blocked:
        main._check_login_rate(request, "attacker-controlled-new-id")
    assert blocked.value.status_code == 429
    assert len(main._LOGIN_ATTEMPTS["protected-account"]) == main._LOGIN_MAX_ATTEMPTS


def test_two_devices_exchange_records_photos_and_recover_from_offline_version_conflict(client):
    # Two independently authenticated devices/users share one family space.
    device_a = register(client, "two-device-a@example.test")
    device_b = register(client, "two-device-b@example.test")
    family_id = client.post(
        "/api/families", headers=auth(device_a), json={"name": "two device acceptance"}
    ).json()["family_id"]
    invite = client.post(
        f"/api/families/{family_id}/invites", headers=auth(device_a)
    )
    assert invite.status_code == 200
    joined = client.post(
        "/api/families/join", headers=auth(device_b),
        json={"code": invite.json()["invite_code"]},
    )
    assert joined.status_code == 200

    def push(token, changes):
        response = client.post(
            "/api/sync/push", headers=auth(token),
            json={"family_id": family_id, "changes": changes},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def pull(token, cursor):
        response = client.get(
            "/api/sync/pull", headers=auth(token),
            params={"family_id": family_id, "cursor": cursor},
        )
        assert response.status_code == 200, response.text
        return response.json()

    baby_id = str(uuid.uuid4())
    baby_payload = {
        "id": baby_id, "displayName": "设备 A 创建的宝宝",
        "birthTime": 1_700_000_000_000, "createdAt": 1_700_000_000_000,
        "updatedAt": 1_700_000_000_000, "hasAvatar": False,
    }
    created = push(device_a, [{
        "operation_id": str(uuid.uuid4()), "entity_type": "baby",
        "entity_id": baby_id, "operation": "upsert",
        "payload": baby_payload, "base_version": 0,
    }])
    assert created["accepted"][0]["version"] == 1

    # Device B receives the first device's record and stores its own cursor.
    first_pull_b = pull(device_b, 0)
    assert len(first_pull_b["items"]) == 1
    assert first_pull_b["items"][0]["payload"]["displayName"] == "设备 A 创建的宝宝"
    cursor_b = first_pull_b["next_cursor"]

    # Photo bytes and metadata travel through the same family sync flow.
    photo_id = str(uuid.uuid4())
    photo_bytes = bytes([255, 216, 255]) + b"two-device-photo"
    uploaded = client.post(
        "/api/photos/upload", headers=auth(device_a),
        params={"family_id": family_id, "photo_id": photo_id},
        files={"file": ("baby.jpg", photo_bytes, "image/jpeg")},
    )
    assert uploaded.status_code == 200, uploaded.text
    photo_payload = {
        "id": photo_id, "babyId": baby_id, "caption": "双设备照片",
        "takenAt": 1_700_000_000_000, "createdAt": 1_700_000_000_000,
        "updatedAt": 1_700_000_000_000, "mimeType": "image/jpeg",
    }
    photo_push = push(device_a, [{
        "operation_id": str(uuid.uuid4()), "entity_type": "photo",
        "entity_id": photo_id, "operation": "upsert",
        "payload": photo_payload, "base_version": 0,
    }])
    assert photo_push["accepted"][0]["version"] == 1

    photo_pull_b = pull(device_b, cursor_b)
    assert [(item["entity_type"], item["entity_id"]) for item in photo_pull_b["items"]] == [
        ("photo", photo_id)
    ]
    downloaded = client.get(
        f"/api/photos/{photo_id}", headers=auth(device_b),
        params={"family_id": family_id},
    )
    assert downloaded.status_code == 200
    assert downloaded.content == photo_bytes
    cursor_b = photo_pull_b["next_cursor"]

    # Device B records an event; device A receives only changes after its cursor.
    event_id = str(uuid.uuid4())
    event_push = push(device_b, [{
        "operation_id": str(uuid.uuid4()), "entity_type": "event",
        "entity_id": event_id, "operation": "upsert",
        "payload": {
            "id": event_id, "babyId": baby_id, "eventType": "FEEDING",
            "occurredAt": 1_700_000_100_000, "payloadJson": '{"amountMl":120}',
        },
        "base_version": 0,
    }])
    assert event_push["accepted"][0]["version"] == 1
    event_pull_a = pull(device_a, first_pull_b["next_cursor"])
    assert [(item["entity_type"], item["entity_id"]) for item in event_pull_a["items"]] == [
        ("photo", photo_id), ("event", event_id)
    ]

    # Device A was offline with version 1 while device B advanced the baby to v2.
    device_b_payload = {**baby_payload, "displayName": "设备 B 在线修改"}
    update_b = push(device_b, [{
        "operation_id": str(uuid.uuid4()), "entity_type": "baby",
        "entity_id": baby_id, "operation": "upsert",
        "payload": device_b_payload, "base_version": 1,
    }])
    assert update_b["accepted"][0]["version"] == 2

    offline_payload = {**baby_payload, "displayName": "设备 A 离线期间的修改"}
    offline_operation = {
        "operation_id": str(uuid.uuid4()), "entity_type": "baby",
        "entity_id": baby_id, "operation": "upsert",
        "payload": offline_payload, "base_version": 1,
    }
    conflict = push(device_a, [offline_operation])
    assert conflict["conflicts"] == [{
        "operation_id": offline_operation["operation_id"],
        "entity_id": baby_id, "server_version": 2, "reason": "version_conflict",
    }]

    # Rebase keeps device A's local payload; retry is idempotent and creates v3.
    rebased = {
        **offline_operation,
        "base_version": conflict["conflicts"][0]["server_version"],
    }
    accepted = push(device_a, [rebased])
    assert accepted["accepted"][0]["version"] == 3
    duplicate = push(device_a, [rebased])
    assert duplicate["accepted"] == [{
        "operation_id": offline_operation["operation_id"],
        "duplicate": True, "version": 3,
    }]

    # Device B catches up incrementally and observes the final authoritative version.
    final_pull_b = pull(device_b, cursor_b)
    baby_updates = [
        item for item in final_pull_b["items"]
        if item["entity_type"] == "baby" and item["entity_id"] == baby_id
    ]
    assert [item["version"] for item in baby_updates] == [2, 3]
    assert baby_updates[-1]["payload"]["displayName"] == "设备 A 离线期间的修改"
    assert final_pull_b["next_cursor"] > cursor_b

    # Re-reading from the saved cursor must not replay already acknowledged changes.
    empty_pull_b = pull(device_b, final_pull_b["next_cursor"])
    assert empty_pull_b["items"] == []
    assert empty_pull_b["next_cursor"] == final_pull_b["next_cursor"]
