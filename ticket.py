import argparse
import json
import re
from contextlib import closing
from pathlib import Path


NUMBER_WORDS = {
    "zero": 0, "a": 1, "an": 1,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "ek": 1, "aik": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5,
    "ایک": 1, "دو": 2, "تین": 3, "چار": 4, "پانچ": 5,
}

PLURAL_MENU_WORDS = {
    "chapati": "chapatis",
    "kabab": "kababs",
    "kebab": "kebabs",
    "naan": "naans",
    "paratha": "parathas",
    "piece": "pieces",
    "plate": "plates",
    "roll": "rolls",
    "salad": "salads",
}
QUANTITY_CORRECTION = re.compile(
    r"[\s,.!:;–—-]*(?:(?:sorry|actually)[\s,.!:;–—-]+)?"
    r"(?:make (?:that|it)|change (?:that|it) to|actually)[\s,.!:;–—-]*",
    re.IGNORECASE,
)


ADDRESS_LABELS = {
    "house": "House", "ghar": "House", "\u06af\u06be\u0631": "House",
    "\u0645\u06a9\u0627\u0646": "House",
    "street": "Street", "gali": "Street", "\u06af\u0644\u06cc": "Street",
    "block": "Block", "\u0628\u0644\u0627\u06a9": "Block",
    "gate": "Gate", "\u06af\u06cc\u0679": "Gate",
    "building": "Building", "\u0628\u0644\u0688\u0646\u06af": "Building",
    "flat": "Flat", "apartment": "Flat", "\u0641\u0644\u06cc\u0679": "Flat",
    "sector": "Sector", "\u0633\u06cc\u06a9\u0679\u0631": "Sector",
    "phase": "Phase", "\u0641\u06cc\u0632": "Phase",
}
ADDRESS_NUMBERS = {
    **{word: number for word, number in NUMBER_WORDS.items() if word not in {"a", "an"}},
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "\u0686\u06be": 6, "\u0633\u0627\u062a": 7, "\u0622\u0679\u06be": 8,
    "\u0646\u0648": 9, "\u062f\u0633": 10, "\u0628\u0627\u0631\u06c1": 12,
}
ADDRESS_LABEL_PATTERN = "|".join(re.escape(label) for label in ADDRESS_LABELS)
ADDRESS_NUMBER_PATTERN = "|".join(re.escape(word) for word in ADDRESS_NUMBERS)
ADDRESS_PART = re.compile(
    rf"(?<!\w)(?P<label>{ADDRESS_LABEL_PATTERN})"
    r"(?:\s+(?:number|no\.?|\u0646\u0645\u0628\u0631))?(?:\s+#?\s*|#\s*)"
    rf"(?P<value>[a-z]?-?\d+[a-z]?(?:[-/]\d+[a-z]?)*|{ADDRESS_NUMBER_PATTERN}|[a-z])"
    r"(?![\w/-])",
    re.IGNORECASE,
)
ADDRESS_CUE = re.compile(
    r"\b(?:deliver\s+to|send\s+(?:it\s+)?to|(?:delivery\s+)?address\s+is)\s+"
    r"|(?:\u067e\u062a\u06c1|\u067e\u062a\u0627)\s*[:\s]+",
    re.IGNORECASE,
)
ADDRESS_END = re.compile(
    r"[.!?;\u06d4\u061f]"
    r"|\b(?:please|thank you|and add|also add|call me|cash on delivery|bank transfer)\b"
    r"|[,\s]+(?:\u0645\u06cc\u06ba|\u067e\u0631)\s+(?:\u06c1\u06d2|\u06c1\u06cc\u06ba|\u062f\u06cc\u0646\u0627|\u0628\u06be\u06cc\u062c)",
    re.IGNORECASE,
)
SECTOR_CODE = re.compile(
    r"(?<!\w)[A-Z]\s*-\s*\d{1,2}(?:/\d+)?(?![\w/-])",
    re.IGNORECASE,
)


def extract_delivery_address(transcript: str) -> str:
    text = " ".join(transcript.split())
    parts = {}

    for match in ADDRESS_PART.finditer(text):
        label = ADDRESS_LABELS[match["label"].casefold()]
        value = match["value"]
        value = str(ADDRESS_NUMBERS.get(value.casefold(), value.upper()))
        if label in parts and parts[label] != value:
            return ""
        parts[label] = value

    sectors = {
        match.group().replace(" ", "").upper()
        for match in SECTOR_CODE.finditer(text)
    }
    if "Sector" in parts:
        sectors.add(parts["Sector"])
    if len(sectors) > 1:
        return ""
    if sectors:
        parts["Sector"] = sectors.pop()
    if parts:
        return ", ".join(f"{label} {value}" for label, value in parts.items())

    cue = ADDRESS_CUE.search(text)
    if cue is None:
        return ""

    tail = text[cue.end():].strip(" ,:")
    return ADDRESS_END.split(tail, maxsplit=1)[0].strip(" ,:")


def build_menu_aliases(menu: list[dict]) -> dict[str, dict]:
    menu_by_alias = {}
    for item in menu:
        for name in [item["name"], *item.get("aliases", [])]:
            alias = " ".join(name.casefold().split())
            if alias:
                menu_by_alias[alias] = item

    for alias, item in list(menu_by_alias.items()):
        prefix, separator, word = alias.rpartition(" ")
        plural = PLURAL_MENU_WORDS.get(word)
        if plural:
            menu_by_alias.setdefault(prefix + separator + plural, item)
    return menu_by_alias


def build_ticket(transcript: str, menu: list[dict]) -> dict:
    text = " ".join(transcript.split())
    menu_by_alias = build_menu_aliases(menu)

    if not menu_by_alias:
        return {
            "transcript": transcript,
            "delivery_address": extract_delivery_address(transcript),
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
        item = menu_by_alias[match["item"].casefold()]
        gap = text[cursor:match.start()]
        if (
            match["quantity"] is not None
            and items
            and items[-1]["menu_item_id"] == item["id"]
            and QUANTITY_CORRECTION.fullmatch(gap)
        ):
            items.pop()
            cursor = match.end()
        elif quantity:
            leftovers.append(gap)
            cursor = match.end()

        if quantity == 0:
            continue

        unit_price = item["unit_price_pkr"]
        items.append({
            "menu_item_id": item["id"],
            "name": item["name"],
            "quantity": quantity,
            "unit_price_pkr": unit_price,
            "line_total_pkr": quantity * unit_price,
        })
    leftovers.append(text[cursor:])
    unmatched = []
    for part in leftovers:
        part = part.strip(" ,.!?:")
        if part and part.casefold() not in {"and", "aur", "اور"}:
            unmatched.append(part)

    return {
        "transcript": transcript,
        "delivery_address": extract_delivery_address(transcript),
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

    from menu import initialize_menu, read_menu
    from orders import connect

    with closing(connect()) as db:
        initialize_menu(db)
        menu = read_menu(db, orderable_only=True)

    print(json.dumps(build_ticket(transcript, menu), ensure_ascii=False, indent=2))
