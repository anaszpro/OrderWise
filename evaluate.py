import argparse
import json
import unicodedata
from pathlib import Path
from time import perf_counter

from jiwer import process_words

from speech import get_model, transcribe_audio


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    chars = (" " if unicodedata.category(char).startswith("P") else char for char in text)
    return " ".join("".join(chars).split())


def evaluate(manifest: Path, *, enhance: bool = False) -> dict:
    samples = json.loads(manifest.read_text(encoding="utf-8-sig"))
    get_model()

    results = []
    references = []
    hypotheses = []

    for sample in samples:
        filename = sample["audio"]
        reference = normalize(sample["reference"])
        if not reference:
            results.append({"audio": filename, "error": "Add a human-checked reference transcript."})
            continue

        started = perf_counter()
        try:
            transcription = transcribe_audio(manifest.parent / filename, enhance=enhance)
        except (ValueError, OSError, RuntimeError) as error:
            results.append({"audio": filename, "error": str(error)})
            continue

        elapsed = perf_counter() - started
        duration = transcription["duration_seconds"]
        hypothesis = normalize(transcription["text"])
        references.append(reference)
        hypotheses.append(hypothesis)

        results.append({
            "audio": filename,
            "reference": sample["reference"],
            "transcript": transcription["text"],
            "language": transcription["language"],
            "enhancement_applied": transcription["enhancement_applied"],
            "wer_percent": round(100 * process_words(reference, hypothesis).wer, 2),
            "processing_seconds": round(elapsed, 3),
            "real_time_factor": round(elapsed / duration, 3) if duration > 0 else None,
        })

    corpus_wer = process_words(references, hypotheses).wer if references else None
    return {
        "configuration": (
            "Whisper base, CPU int8, VAD enabled, "
            + ("spectral gating (non-stationary, prop_decrease=0.75, n_fft=512)" if enhance else "original audio")
        ),
        "successful": len(references),
        "failed": len(results) - len(references),
        "wer_percent_on_successful_clips": round(100 * corpus_wer, 2) if corpus_wer is not None else None,
        "results": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate the OrderWise speech baseline.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--enhance", action="store_true", help="Evaluate noise reduction")
    args = parser.parse_args()

    report = evaluate(args.manifest, enhance=args.enhance)
    suffix = ".enhanced.results.json" if args.enhance else ".results.json"
    output = args.manifest.with_suffix(suffix)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Report saved to {output.resolve()}")
    print(f"Processed {report['successful']} successfully, {report['failed']} failed.")