from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from speech import transcribe_audio
from ticket import DEMO_MENU, build_ticket


app = FastAPI(title="OrderWise")
ROOT = Path(__file__).resolve().parent


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(ROOT / "index.html")


@app.post("/api/tickets/draft")
def draft_ticket(audio: Annotated[UploadFile, File()]) -> dict:
    with TemporaryDirectory() as directory:
        path = Path(directory) / "voice-note"
        with path.open("wb") as target:
            copyfileobj(audio.file, target)

        try:
            transcription = transcribe_audio(path)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    return {
        "ticket": build_ticket(transcription["text"], DEMO_MENU),
        "menu": DEMO_MENU,
    }