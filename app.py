from contextlib import closing
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from menu import initialize_menu, read_menu
from menu_admin import router as menu_admin_router
from orders import connect, initialize_orders_db, router as orders_router
from recordings import initialize_recordings, router as recordings_router, save_recording
from speech import transcribe_audio
from ticket import build_ticket


app = FastAPI(title="OrderWise")
ROOT = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

initialize_orders_db()
with closing(connect()) as db:
    initialize_menu(db)
    initialize_recordings(db)

app.include_router(orders_router)
app.include_router(menu_admin_router)
app.include_router(recordings_router)


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(ROOT / "index.html")


@app.get("/api/menu")
def menu_catalog() -> list[dict]:
    with closing(connect()) as db:
        return read_menu(db)


@app.post("/api/tickets/draft")
def draft_ticket(audio: Annotated[UploadFile, File()]) -> dict:
    with TemporaryDirectory() as directory:
        path = Path(directory) / "voice-note"
        with path.open("wb") as target:
            copyfileobj(audio.file, target)

        started = perf_counter()
        try:
            transcription = transcribe_audio(path, include_recording_details=True, for_order=True)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

        elapsed = perf_counter() - started
        duration = transcription["duration_seconds"]
        transcription["processing_seconds"] = round(elapsed, 3)
        transcription["real_time_factor"] = round(elapsed / duration, 3) if duration else None

        with closing(connect()) as db:
            menu = read_menu(db, orderable_only=True)

        ticket = build_ticket(transcription["text"], menu)
        recording_id = save_recording(path, audio.filename or "voice-note", transcription)

    return {
        "ticket": ticket,
        "menu": menu,
        "recording_id": recording_id,
        "duration_seconds": duration,
    }
