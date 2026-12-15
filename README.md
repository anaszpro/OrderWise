# OrderWise

OrderWise turns a customer's voice note into a draft restaurant order. It uses Faster Whisper for speech recognition and matches the transcript against a SQLite menu. Staff review the dishes, quantities, and delivery address before saving the order.

## Run locally

Use Git and Python 3.13. Open PowerShell and run the following commands.

```powershell
git clone https://github.com/anaszpro/OrderWise.git
Set-Location OrderWise
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open [OrderWise](http://127.0.0.1:8000/). FastAPI creates `orderwise.db` and seeds the restaurant menu on first launch. The first recording upload downloads the Whisper Turbo model from Hugging Face. Allow extra time and an internet connection for that download. Later uploads use the locally cached model and run on CPU.

If port 8000 is in use, stop the old server with `Ctrl+C` or launch on `--port 8001` and open [port 8001](http://127.0.0.1:8001/).

## Use the app

1. On **Orders**, upload an OGG, M4A, MP3, WAV, or an MP4 containing audio. Generate a draft and check the transcript, dishes, quantities, and suggested address. Fill in or correct the address before saving. The draft also links to the saved transcription and original recording.
2. On **Menu**, add or edit dishes, prices, availability, and spoken aliases. Available dishes with a price appear in drafts.
3. On **Operations**, update fulfilment and payment and see order counts, collections, outstanding payments, and popular dishes. Cancelling fulfilment cancels the payment status automatically. Payments and refunds are handled outside OrderWise.

OrderWise is a local tool with no user sign-in. Run it on localhost. The SQLite file holds customer recordings, transcripts, delivery addresses, and order history. Keep that file and any evaluation recordings or reports private.

## Try the parser without audio

```powershell
.\.venv\Scripts\python.exe -X utf8 .\ticket.py --text "Two naan and one half chicken karahi. Deliver to Block C."
```

This produces a JSON draft with two naan, one Chicken Karahi Half, and the address Block C.

## Evaluate your own recordings

Put the recordings and a JSON manifest in a private local folder. Add one entry per clip using this format.

```json
[
  {
    "audio": "example.ogg",
    "reference": "Two naan and one half chicken karahi. Deliver to Block C.",
    "expected_items": {
      "Naan": 2,
      "Chicken Karahi Half": 1
    },
    "expected_address": "Block C"
  }
]
```

Use the exact menu names for expected items and `null` if no address was spoken. Use a human-checked transcript for the reference. Run the evaluator with your own manifest path.

```powershell
.\.venv\Scripts\python.exe -X utf8 .\evaluate_orders.py .\orderwise_dataset\manifest.json
```

The evaluator writes `manifest.orderwise.results.json` next to the input and reports word error rate, exact dishes and quantities, exact addresses, and complete draft matches. Complete matches require the expected dishes, quantities, and address before staff edits.

On one batch of 12 noisy recordings, parser changes improved complete matches from 4 to 8. This was a rerun of the same batch. Recognition can still miss dishes or addresses, particularly in noisy or mixed-language recordings, so staff review remains part of the workflow.
