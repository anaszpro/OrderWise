import argparse
import json
from functools import lru_cache
from pathlib import Path

from av.error import FFmpegError
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio


@lru_cache(maxsize=1)
def get_model() -> WhisperModel:
    return WhisperModel("base", device="cpu", compute_type="int8")


def transcribe_audio(audio_path: str | Path) -> dict:
    path = Path(audio_path)
    if not path.is_file():
        raise ValueError(f"Audio file not found: {path}")
    if path.stat().st_size == 0:
        raise ValueError("The audio file is empty.")

    try:
        audio = decode_audio(str(path), sampling_rate=16_000)
    except (FFmpegError, IndexError) as error:
        raise ValueError("Could not decode an audio track from this file.") from error

    if audio.size == 0:
        raise ValueError("The file contains no audio samples.")

    segments, info = get_model().transcribe(
        audio,
        beam_size=1,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )

    transcript_segments = []
    for segment in segments:
        text = segment.text.strip()
        if text:
            transcript_segments.append({
                "start_seconds": round(segment.start, 2),
                "end_seconds": round(segment.end, 2),
                "text": text,
            })

    if not transcript_segments:
        raise ValueError("No speech could be transcribed.")

    return {
        "language": info.language,
        "duration_seconds": round(info.duration, 2),
        "text": " ".join(segment["text"] for segment in transcript_segments),
        "segments": transcript_segments,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Transcribe an OrderWise voice note.")
    parser.add_argument("audio_path", type=Path)
    args = parser.parse_args()

    try:
        result = transcribe_audio(args.audio_path)
    except (ValueError, OSError) as error:
        parser.exit(status=1, message=f"Error: {error}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))