import argparse
import json
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import median
from time import perf_counter

from jiwer import process_words

from evaluate import normalize
from menu import initialize_menu, read_menu
from orders import connect
from speech import ORDER_MODEL, get_model, transcribe_audio
from ticket import build_ticket


def text_key(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def address_key(address: str | None) -> str:
    return text_key(
        (address or "").replace(",", " ").replace("\u060c", " ").strip(" .\u06d4")
    )


def load_manifest(path: Path) -> list[dict]:
    samples = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(samples, list) or not samples:
        raise ValueError("The manifest must contain a nonempty JSON list.")

    for index, sample in enumerate(samples, start=1):
        if not isinstance(sample, dict):
            raise ValueError(f"Entry {index}: expected a JSON object.")

        audio = sample.get("audio")
        reference = sample.get("reference")
        items = sample.get("expected_items")
        address = sample.get("expected_address")

        if not isinstance(audio, str) or not audio.strip():
            raise ValueError(f"Entry {index}: enter the audio filename.")
        if not isinstance(reference, str) or not normalize(reference):
            raise ValueError(f"Entry {index}: enter a human-checked reference transcript.")
        if not isinstance(items, dict) or any(
            not text_key(name) or type(quantity) is not int or quantity < 1
            for name, quantity in items.items()
        ):
            raise ValueError(f"Entry {index}: expected_items must map menu names to positive integers.")
        if "expected_address" not in sample or (address is not None and not isinstance(address, str)):
            raise ValueError(f"Entry {index}: set expected_address to text or null.")

    return samples


def evaluate_orders(manifest: Path) -> dict:
    samples = load_manifest(manifest)
    with closing(connect()) as db:
        initialize_menu(db)
        menu = read_menu(db, orderable_only=True)
    get_model(for_order=True)

    rows = []
    references = []
    hypotheses = []
    times = []

    for sample in samples:
        reference = normalize(sample["reference"])
        references.append(reference)
        row = {
            "audio": sample["audio"],
            "reference": sample["reference"],
            "expected_items": sample["expected_items"],
            "expected_address": sample["expected_address"],
        }

        started = perf_counter()
        try:
            speech = transcribe_audio(
                manifest.parent / sample["audio"],
                include_recording_details=True,
                for_order=True,
            )
        except (ValueError, OSError, RuntimeError) as error:
            hypotheses.append("")
            rows.append({
                **row,
                "error": str(error),
                "items_exact": False,
                "address_exact": False,
                "order_exact": False,
            })
            continue

        elapsed = perf_counter() - started
        times.append(elapsed)
        hypothesis = normalize(speech["text"])
        hypotheses.append(hypothesis)

        draft = build_ticket(speech["text"], menu)
        actual_items = Counter()
        for item in draft["items"]:
            actual_items[item["name"]] += item["quantity"]

        items_exact = {
            text_key(name): quantity for name, quantity in actual_items.items()
        } == {
            text_key(name): quantity for name, quantity in sample["expected_items"].items()
        }
        address_exact = address_key(draft["delivery_address"]) == address_key(
            sample["expected_address"]
        )
        duration = speech["duration_seconds"]

        rows.append({
            **row,
            "transcript": speech["text"],
            "language": speech["language"],
            "wer_percent": round(100 * process_words(reference, hypothesis).wer, 2),
            "draft_items": dict(actual_items),
            "draft_address": draft["delivery_address"],
            "items_exact": items_exact,
            "address_exact": address_exact,
            "order_exact": items_exact and address_exact,
            "processing_seconds": round(elapsed, 3),
            "real_time_factor": round(elapsed / duration, 3) if duration else None,
        })

    return {
        "configuration": f"{ORDER_MODEL}, CPU int8, menu vocabulary, VAD, original audio",
        "samples": len(rows),
        "successful": len(times),
        "failed": len(rows) - len(times),
        "wer_percent": round(100 * process_words(references, hypotheses).wer, 2),
        "exact_items": sum(row["items_exact"] for row in rows),
        "exact_addresses": sum(row["address_exact"] for row in rows),
        "exact_orders": sum(row["order_exact"] for row in rows),
        "median_processing_seconds": round(median(times), 3) if times else None,
        "results": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate OrderWise drafts before staff edits.")
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()

    try:
        report = evaluate_orders(args.manifest)
        output = args.manifest.with_suffix(".orderwise.results.json")
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(status=1, message=f"Error: {error}\n")

    count = report["samples"]
    print(f"Report: {output.resolve()}")
    print(f"Processed: {report['successful']}/{count}")
    print(f"WER: {report['wer_percent']}%")
    print(f"Exact dishes and quantities: {report['exact_items']}/{count}")
    print(f"Exact addresses: {report['exact_addresses']}/{count}")
    print(f"Complete orders: {report['exact_orders']}/{count}")
