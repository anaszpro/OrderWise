import json
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response

from orders import connect


router = APIRouter(prefix="/api/recordings")


def initialize_recordings(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS recordings (
            id TEXT PRIMARY KEY NOT NULL,
            original_filename TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
            audio BLOB NOT NULL,
            result_json TEXT NOT NULL
        )
    """)


def save_recording(path: Path, filename: str, result: dict) -> str:
    recording_id = str(uuid4())
    original_audio = path.read_bytes()
    result_json = json.dumps(result, ensure_ascii=False)
    with closing(connect()) as db, db:
        db.execute("""
            INSERT INTO recordings (id, original_filename, audio, result_json)
            VALUES (?, ?, ?, ?)
        """, (recording_id, filename, original_audio, result_json))
    return recording_id


@router.get("/{recording_id}")
def recording_result(recording_id: UUID) -> dict:
    with closing(connect()) as db:
        row = db.execute("""
            SELECT original_filename, created_at, result_json
            FROM recordings WHERE id = ?
        """, (str(recording_id),)).fetchone()
    if row is None:
        raise HTTPException(404, "Recording not found.")

    return {
        "recording_id": str(recording_id),
        "original_filename": row["original_filename"],
        "created_at": row["created_at"],
        "audio_url": f"/api/recordings/{recording_id}/audio",
        **json.loads(row["result_json"]),
    }


@router.get("/{recording_id}/audio")
def original_audio(recording_id: UUID) -> Response:
    with closing(connect()) as db:
        row = db.execute(
            "SELECT original_filename, audio FROM recordings WHERE id = ?",
            (str(recording_id),),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Recording not found.")

    filename = row["original_filename"].replace("\\", "/").rsplit("/", 1)[-1] or "recording"
    disposition = f"attachment; filename*=UTF-8''{quote(filename, safe='')}"
    return Response(
        content=row["audio"],
        media_type="application/octet-stream",
        headers={"Content-Disposition": disposition},
    )
