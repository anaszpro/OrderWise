import argparse
import json
import re
from pathlib import Path


DEMO_MENU = [
    {
        "id": 1,
        "name": "Chicken Fried Rice",
        "unit_price_pkr": 650,
        "aliases": ["fried rice", "چکن فرائیڈ رائس", "فرائیڈ رائس"],
    },
    {
        "id": 2,
        "name": "Chicken Chest Piece",
        "unit_price_pkr": 350,
        "aliases": ["chest piece", "چکن چیسٹ پیس", "چیسٹ پیس"],
    },
]

NUMBER_WORDS = {
    "a": 1, "an": 1,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "ek": 1, "aik": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5,
    "ایک": 1, "دو": 2, "تین": 3, "چار": 4, "پانچ": 5,
}


def build_ticket(transcript: str, menu: list[dict]) -> dict:
    text = " ".join(transcript.split())
    menu_by_alias = {}
    for item in menu:
        for name in [item["name"], *item.get("aliases", [])]:
            alias = " ".join(name.casefold().split())
            if alias:
                menu_by_alias[alias] = item

    if not menu_by_alias:
        return {
            "transcript": transcript,
            "items": [],
            "total_pkr": 0,
            "unmatched_text": [text] if text else [],
        }

    aliases = sorted(menu_by_alias, key=len, reverse=True)
    item_pattern = "|".join(re.escape(alias) for alias in aliases)
    number_pattern = "|".join(NUMBER_WORDS)
    pattern = re.compile(
        rf"(?<!\w)(?:(?P<quantity>\d+|{number_pattern})\s+"
        r"(?:(?:orders?|plates?|pieces?)\s+of\s+)?)?"
        rf"(?P<item>{item_pattern})(?!\w)",
        re.IGNORECASE,
    )

    items = []
    leftovers = []
    cursor = 0
    for match in pattern.finditer(text):
        raw_quantity = (match["quantity"] or "one").casefold()
        quantity = int(raw_quantity) if raw_quantity.isdecimal() else NUMBER_WORDS[raw_quantity]
        if quantity == 0:
            continue

        item = menu_by_alias[match["item"].casefold()]
        unit_price = item["unit_price_pkr"]
        items.append({
            "menu_item_id": item["id"],
            "name": item["name"],
            "quantity": quantity,
            "unit_price_pkr": unit_price,
            "line_total_pkr": quantity * unit_price,
        })
        leftovers.append(text[cursor:match.start()])
        cursor = match.end()

    leftovers.append(text[cursor:])
    unmatched = []
    for part in leftovers:
        part = part.strip(" ,.!?:")
        if part and part.casefold() not in {"and", "aur", "اور"}:
            unmatched.append(part)

    return {
        "transcript": transcript,
        "items": items,
        "total_pkr": sum(item["line_total_pkr"] for item in items),
        "unmatched_text": unmatched,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build a draft OrderWise ticket.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--text", help="An already transcribed order")
    source.add_argument("--audio", type=Path, help="Path to a customer voice note")
    args = parser.parse_args()

    transcript = args.text
    if args.audio is not None:
        from speech import transcribe_audio

        try:
            transcript = transcribe_audio(args.audio)["text"]
        except (ValueError, OSError) as error:
            parser.exit(status=1, message=f"Error: {error}\n")

    print(json.dumps(build_ticket(transcript, DEMO_MENU), ensure_ascii=False, indent=2))