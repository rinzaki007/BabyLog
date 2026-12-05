import json
import sqlite3
import uuid

from app.verify_data import verify_data


def create_restored_data_dir(root):
    family_id = str(uuid.uuid4())
    baby_id = str(uuid.uuid4())
    photo_id = str(uuid.uuid4())
    photo_bytes = b"\xff\xd8\xffbaby-photo"
    avatar_bytes = b"\xff\xd8\xffbaby-avatar"

    photo_folder = root / "photos" / family_id
    avatar_folder = root / "avatars" / family_id
    photo_folder.mkdir(parents=True)
    avatar_folder.mkdir(parents=True)
    photo_path = photo_folder / f"{photo_id}.jpg"
    avatar_path = avatar_folder / f"{baby_id}.jpg"
    photo_path.write_bytes(photo_bytes)
    avatar_path.write_bytes(avatar_bytes)

    with sqlite3.connect(root / "babylog.db") as db:
        db.executescript(
            """
            CREATE TABLE users (id TEXT PRIMARY KEY);
            CREATE TABLE families (id TEXT PRIMARY KEY);
            CREATE TABLE family_members (family_id TEXT, user_id TEXT);
            CREATE TABLE invites (id TEXT PRIMARY KEY);
            CREATE TABLE changes (seq INTEGER PRIMARY KEY);
            CREATE TABLE web_import_mappings (family_id TEXT, source_photo_id TEXT);
            CREATE TABLE records (
                family_id TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                version INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                deleted INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (family_id, entity_type, entity_id)
            );
            CREATE TABLE photos (
                id TEXT PRIMARY KEY,
                family_id TEXT NOT NULL,
                relative_path TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );
            """
        )
        db.execute(
            "INSERT INTO records VALUES (?, 'baby', ?, ?, 1, 1, 0)",
            (family_id, baby_id, json.dumps({"id": baby_id, "hasAvatar": True})),
        )
        db.execute(
            "INSERT INTO records VALUES (?, 'photo', ?, ?, 1, 1, 0)",
            (family_id, photo_id, json.dumps({"id": photo_id, "babyId": baby_id})),
        )
        db.execute(
            "INSERT INTO photos VALUES (?, ?, ?, 'image/jpeg', ?, 1)",
            (photo_id, family_id, f"{family_id}/{photo_id}.jpg", len(photo_bytes)),
        )

    return {
        "family_id": family_id,
        "baby_id": baby_id,
        "photo_id": photo_id,
        "photo_path": photo_path,
        "avatar_path": avatar_path,
    }


def test_verify_data_accepts_a_restored_database_with_all_media(tmp_path):
    create_restored_data_dir(tmp_path)

    result = verify_data(tmp_path)

    assert result["status"] == "ok"
    assert result["database"] == "ok"
    assert result["sqlite_integrity"] == "ok"
    assert result["active_photo_records"] == 1
    assert result["verified_photos"] == 1
    assert result["verified_avatars"] == 1
    assert result["errors"] == []


def test_verify_data_reports_missing_photo_and_avatar_files(tmp_path):
    media = create_restored_data_dir(tmp_path)
    media["photo_path"].unlink()
    media["avatar_path"].unlink()

    result = verify_data(tmp_path)

    assert result["status"] == "error"
    assert result["verified_photos"] == 0
    assert result["verified_avatars"] == 0
    assert any("photo" in error and "missing" in error for error in result["errors"])
    assert any("avatar" in error and "missing" in error for error in result["errors"])


def test_verify_data_rejects_photo_size_or_content_mismatch(tmp_path):
    media = create_restored_data_dir(tmp_path)
    media["photo_path"].write_bytes(b"x" * len(b"\xff\xd8\xffbaby-photo"))

    result = verify_data(tmp_path)

    assert result["status"] == "error"
    assert any("file size mismatch" in error or "does not match MIME" in error
               for error in result["errors"])


def test_verify_data_rejects_photo_paths_outside_the_data_directory(tmp_path):
    media = create_restored_data_dir(tmp_path)
    with sqlite3.connect(tmp_path / "babylog.db") as db:
        db.execute(
            "UPDATE photos SET relative_path = ? WHERE id = ?",
            ("../../outside.jpg", media["photo_id"]),
        )

    result = verify_data(tmp_path)

    assert result["status"] == "error"
    assert any("unsafe relative media path" in error for error in result["errors"])


def test_verify_data_rejects_photo_path_under_another_family(tmp_path):
    media = create_restored_data_dir(tmp_path)
    other_family = str(uuid.uuid4())
    other_folder = tmp_path / "photos" / other_family
    other_folder.mkdir()
    misplaced = other_folder / media["photo_path"].name
    misplaced.write_bytes(media["photo_path"].read_bytes())
    with sqlite3.connect(tmp_path / "babylog.db") as db:
        db.execute(
            "UPDATE photos SET relative_path = ? WHERE id = ?",
            (f"{other_family}/{misplaced.name}", media["photo_id"]),
        )

    result = verify_data(tmp_path)

    assert result["status"] == "error"
    assert any("not inside its family's photo directory" in error for error in result["errors"])


def test_verify_data_reports_invalid_photo_size_metadata(tmp_path):
    media = create_restored_data_dir(tmp_path)
    with sqlite3.connect(tmp_path / "babylog.db") as db:
        db.execute(
            "UPDATE photos SET size_bytes = ? WHERE id = ?",
            ("not-a-number", media["photo_id"]),
        )

    result = verify_data(tmp_path)

    assert result["status"] == "error"
    assert any("media size metadata is invalid" in error for error in result["errors"])


def test_verify_data_reports_missing_or_unreadable_database(tmp_path):
    missing = verify_data(tmp_path)
    assert missing["status"] == "error"
    assert any("database file is missing" in error for error in missing["errors"])

    (tmp_path / "babylog.db").write_bytes(b"not a SQLite database")
    unreadable = verify_data(tmp_path)
    assert unreadable["status"] == "error"
    assert any("database could not be read" in error for error in unreadable["errors"])
