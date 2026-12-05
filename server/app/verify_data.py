"""Read-only verification for a restored BabyLog NAS data directory.

Run inside the container with:
    python -m app.verify_data --data-dir /data
"""

from __future__ import annotations

import argparse
import json
from contextlib import closing
import os
import sqlite3
import uuid
from pathlib import Path
from typing import Any


def _safe_media_file(root: Path, relative_path: Any, label: str, errors: list[str]) -> Path | None:
    if not isinstance(relative_path, str) or not relative_path.strip():
        errors.append(f"{label}: media path is empty")
        return None

    relative = Path(relative_path)
    if relative.is_absolute() or "\\" in relative_path or ".." in relative.parts:
        errors.append(f"{label}: unsafe relative media path: {relative_path}")
        return None

    root_resolved = root.resolve()
    candidate = root / relative
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            errors.append(f"{label}: media path contains a symbolic link: {relative_path}")
            return None
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        errors.append(f"{label}: media file is missing: {relative_path}")
        return None

    if root_resolved not in resolved.parents or candidate.is_symlink():
        errors.append(f"{label}: media path escapes its data directory: {relative_path}")
        return None
    if not resolved.is_file():
        errors.append(f"{label}: media path is not a file: {relative_path}")
        return None
    return resolved


def _image_signature_matches(mime_type: str, header: bytes) -> bool:
    normalized = mime_type.strip().lower()
    if normalized == "image/jpeg":
        return header.startswith(b"\xff\xd8\xff")
    if normalized == "image/png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if normalized == "image/webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    if normalized in {"image/heic", "image/heif"}:
        return (
            len(header) >= 12
            and header[4:8] == b"ftyp"
            and header[8:12] in {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}
        )
    return False


def verify_data(data_dir: str | Path) -> dict[str, Any]:
    """Check SQLite integrity and every active photo/avatar reference without writes."""
    root = Path(data_dir).expanduser()
    db_path = root / "babylog.db"
    photo_root = root / "photos"
    avatar_root = root / "avatars"
    errors: list[str] = []
    result: dict[str, Any] = {
        "status": "error",
        "database": "missing",
        "sqlite_integrity": "not_checked",
        "active_photo_records": 0,
        "verified_photos": 0,
        "verified_avatars": 0,
        "errors": errors,
    }

    if not root.is_dir():
        errors.append(f"data directory does not exist: {root}")
        return result
    if not db_path.is_file():
        errors.append(f"database file is missing: {db_path}")
        return result

    try:
        database_uri = db_path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(database_uri, uri=True, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only = ON")
            integrity_rows = db.execute("PRAGMA integrity_check").fetchall()
            integrity_messages = [str(row[0]) for row in integrity_rows]
            if integrity_messages == ["ok"]:
                result["sqlite_integrity"] = "ok"
                result["database"] = "ok"
            else:
                result["sqlite_integrity"] = "failed"
                errors.extend(f"SQLite integrity_check: {message}" for message in integrity_messages)

            tables = {
                row["name"]
                for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            }
            missing_tables = {
                "users", "families", "family_members", "invites",
                "records", "changes", "photos", "web_import_mappings",
            } - tables
            if missing_tables:
                errors.append("required database tables are missing: " + ", ".join(sorted(missing_tables)))
                return result

            photo_records = db.execute(
                "SELECT family_id, entity_id FROM records "
                "WHERE entity_type = 'photo' AND deleted = 0 ORDER BY family_id, entity_id"
            ).fetchall()
            result["active_photo_records"] = len(photo_records)

            for record in photo_records:
                photo_id = str(record["entity_id"])
                family_id = str(record["family_id"])
                metadata = db.execute(
                    "SELECT relative_path, mime_type, size_bytes FROM photos WHERE id = ? AND family_id = ?",
                    (photo_id, family_id),
                ).fetchone()
                label = f"photo {photo_id}"
                if metadata is None:
                    errors.append(f"{label}: active record has no matching media metadata")
                    continue

                relative_photo_path = metadata["relative_path"]
                relative_parts = Path(relative_photo_path).parts if isinstance(relative_photo_path, str) else ()
                if len(relative_parts) != 2 or relative_parts[0] != family_id:
                    errors.append(f"{label}: media path is not inside its family's photo directory")
                    continue

                media_path = _safe_media_file(photo_root, relative_photo_path, label, errors)
                if media_path is None:
                    continue

                try:
                    expected_size = int(metadata["size_bytes"])
                except (TypeError, ValueError, OverflowError):
                    errors.append(f"{label}: media size metadata is invalid")
                    continue
                actual_size = media_path.stat().st_size
                if expected_size <= 0 or actual_size != expected_size:
                    errors.append(
                        f"{label}: file size mismatch (database={expected_size}, file={actual_size})"
                    )
                    continue

                with media_path.open("rb") as media:
                    header = media.read(32)
                mime_type = str(metadata["mime_type"] or "")
                if not _image_signature_matches(mime_type, header):
                    errors.append(f"{label}: file content does not match MIME type {mime_type!r}")
                    continue
                result["verified_photos"] += 1

            baby_records = db.execute(
                "SELECT family_id, entity_id, payload FROM records "
                "WHERE entity_type = 'baby' AND deleted = 0 ORDER BY family_id, entity_id"
            ).fetchall()
            for baby in baby_records:
                try:
                    payload = json.loads(baby["payload"])
                except (TypeError, ValueError):
                    errors.append(f"baby {baby['entity_id']}: payload is not valid JSON")
                    continue
                if not isinstance(payload, dict) or payload.get("hasAvatar") is not True:
                    continue

                try:
                    family_id = str(uuid.UUID(str(baby["family_id"])))
                    baby_id = str(uuid.UUID(str(baby["entity_id"])))
                except (ValueError, TypeError, AttributeError):
                    errors.append(f"baby {baby['entity_id']}: invalid family or baby ID for avatar path")
                    continue

                avatar_path = _safe_media_file(
                    avatar_root,
                    f"{family_id}/{baby_id}.jpg",
                    f"avatar for baby {baby_id}",
                    errors,
                )
                if avatar_path is None:
                    continue
                with avatar_path.open("rb") as media:
                    header = media.read(32)
                if not header.startswith(b"\xff\xd8\xff"):
                    errors.append(f"avatar for baby {baby_id}: file is not a valid JPEG")
                    continue
                result["verified_avatars"] += 1

    except sqlite3.Error as error:
        errors.append(f"database could not be read: {error}")
    except OSError as error:
        errors.append(f"data directory could not be inspected: {error}")

    if not errors and result["sqlite_integrity"] == "ok":
        result["status"] = "ok"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only integrity check for a restored BabyLog NAS data directory."
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("BABYLOG_DATA_DIR", "/data"),
        help="Restored BabyLog data directory (default: BABYLOG_DATA_DIR or /data)",
    )
    args = parser.parse_args()
    result = verify_data(args.data_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
