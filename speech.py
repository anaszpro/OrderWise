import argparse
import json
from functools import lru_cache
from pathlib import Path

from av import open as open_audio
from av.error import FFmpegError
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from faster_whisper.vad import get_speech_timestamps


ORDER_MODEL = "dropbox-dash/faster-whisper-large-v3-turbo"
ORDER_VOCABULARY = (
    "naan, chapati, paratha, salad, chicken karahi, white boneless karahi, "
    "makhni karahi, zinger roll, chicken garlic mayo roll, malai boti, "
    "boneless boti, beef kabab, Boom Boom roll, "
    "\u0686\u06a9\u0646 \u0645\u0644\u0627\u0626\u06cc \u0628\u0648\u0679\u06cc, "
    "\u0622\u062f\u06be\u06cc \u0686\u06a9\u0646 \u06a9\u0691\u0627\u06c1\u06cc, "
    "\u0646\u0627\u0646, \u0686\u067e\u0627\u062a\u06cc, \u0631\u0648\u0679\u06cc, "
    "\u067e\u0631\u0627\u0679\u06be\u0627, \u067e\u0631\u0627\u0679\u06be\u06d2, \u0633\u0644\u0627\u062f"
)


@lru_cache(maxsize=2)
def get_model(*, for_order: bool = False) -> WhisperModel:
    name = ORDER_MODEL if for_order else "base"
    return WhisperModel(name, device="cpu", compute_type="int8")


def transcribe_audio(
    audio_path: str | Path, *, enhance: bool = False,
    include_recording_details: bool = False, for_order: bool = False,
) -> dict:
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

    if enhance:
        from noisereduce import reduce_noise

        audio = reduce_noise(
            y=audio, sr=16_000, stationary=False,
            prop_decrease=0.75, n_fft=512, n_jobs=1,
        ).astype(audio.dtype, copy=False)

    model = get_model(for_order=True) if for_order else get_model()
    segments, info = model.transcribe(
        audio,
        beam_size=1,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        hotwords=ORDER_VOCABULARY if for_order else None,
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

    result = {
        "language": info.language,
        "enhancement_applied": enhance,
        "duration_seconds": round(info.duration, 2),
        "text": " ".join(segment["text"] for segment in transcript_segments),
        "segments": transcript_segments,
    }

    if for_order:
        result["asr_model"] = ORDER_MODEL

    if include_recording_details:
        with open_audio(str(path), mode="r", metadata_errors="ignore") as container:
            codec = container.streams.audio[0].codec_context
            result["source_audio"] = {
                "format": container.format.name,
                "sample_rate_hz": codec.sample_rate,
                "channels": codec.channels,
                "size_bytes": path.stat().st_size,
            }
        result["processing_sample_rate_hz"] = 16_000
        result["speech_intervals"] = [
            {
                "start_seconds": round(interval["start"] / 16_000, 3),
                "end_seconds": round(interval["end"] / 16_000, 3),
            }
            for interval in get_speech_timestamps(audio, info.vad_options)
        ]

    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Transcribe an OrderWise voice note.")
    parser.add_argument("audio_path", type=Path)
    parser.add_argument("--enhance", action="store_true")
    args = parser.parse_args()

    try:
        result = transcribe_audio(args.audio_path, enhance=args.enhance)
    except (ValueError, OSError) as error:
        parser.exit(status=1, message=f"Error: {error}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))