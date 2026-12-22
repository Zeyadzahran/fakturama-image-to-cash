# Fakturama Image-to-Cash

Turns one sales order image into a saved Order and a linked, paid Invoice in Fakturama, through Fakturama's own window.

Gemini reads the image, a local OCR pass checks what it read, and the numbers are checked before Fakturama is touched. The bot then drives the Fakturama UI with pywinauto, reads back every value it types, and leaves a run folder with a log, a report and a screenshot of every step.

A rerun of the same image never makes a second Order: Fakturama is searched by the order reference first, and the run resumes from what it finds.

## Quick start

You need Windows 10 or 11, [uv](https://docs.astral.sh/uv/), and Fakturama 2.2 open on a workspace, in English, with EUR as currency. A run saves a real Debtor, products, an Order and an Invoice, so use a test workspace.

```powershell
uv sync
uv run image-to-cash samples/sample_order.png --replay tests/fixtures/sample_raw.json
```

`--replay` uses Gemini's saved answer for the sample, so this needs no API key. OCR still runs on the image.

To read a new image, put a Gemini key in `.env` and drop `--replay`:

```powershell
"GEMINI_API_KEY=your-key" | Out-File -Encoding utf8 .env
uv run image-to-cash path\to\order.png
```

The bot types with real keys and clicks. Leave the mouse and keyboard alone while it runs. Before every key and click it checks that Fakturama is in front, so it never types into another window.

## What a run leaves

Each run gets a folder `runs/<date>-<time>-<image name>/`:

| File | What it holds |
| --- | --- |
| `image.png` | The order image (`image.jpg` for a JPEG) |
| `extraction.json` | What Gemini read, as printed on the image |
| `ocr.txt` | The OCR text the extraction was checked against |
| `run.log` | Every step with its time, every decision (reuse, create, stop) with its reason |
| `01-documents-check.png` ... | One screenshot per step, with a numbered box around each field the bot read back |
| `report.md`, `report.json` | Outcome, Order and Invoice numbers, warnings, the order's values, the screenshots |

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Done: the Order and the paid Invoice are saved, or a rerun found them already done |
| 2 | Stopped for review: the image or Fakturama's data needs a person's decision |
| 1 | Failed: Fakturama did not do what the bot asked, or the bot could not start |

## If it stops

The console, `run.log` and `report.md` name the step and the reason. The step's screenshot shows the screen at that moment.

| Step | Why it stops | What to do |
| --- | --- | --- |
| Preflight (1) | Fakturama is not open, is not in English, has a dialog open, or has an unsaved editor | Fix it and rerun. An unsaved `*New Order` from a failed run can be closed without saving |
| Read the image (1) | No `GEMINI_API_KEY`, Gemini failed, the file is not a PNG, JPEG or WebP, or the `--replay` file does not fit | Fix the key, the file or the network, and rerun |
| Read the image (2) | A value is unreadable, or is not an amount, date or percentage | Correct `extraction.json` in the run folder and rerun with `--replay <run folder>/extraction.json` |
| Check against OCR (2) | Gemini gave a value that is not in the image text | Compare `extraction.json` with the image, correct it, and replay it |
| Check the numbers (2) | Lines, VAT or totals do not add up; the currency is not EUR; the payment method has no Fakturama code; a PAID order has no payment date | The image itself is inconsistent: fix the source |
| Documents check (2) | Fakturama has several Orders or Invoices with the reference, or an Invoice without an Order | Clean them up in Fakturama by hand |
| Debtor (2) | Several Debtors match exactly, or a Debtor has the name with other details | Merge or correct the Debtors in Fakturama |
| Product, VAT (2) | Several products have the SKU, the product has another VAT, or the VAT has another rate or code | Correct the product or VAT in Fakturama |
| Invoice (2) | The Order already has a follow-up, or the reused Debtor pays by another method than the image | Check the Order's documents, or the Debtor's payment method |
| Order check, Done check (2) | An existing Order or Invoice with the reference differs from the image | Someone changed it: compare it with the image by hand |
| Any step (1) | A field did not take a value, a Save did not complete, a list did not show what was saved | Look at the step's screenshot and `run.log`, then rerun: the run resumes from what Fakturama has |

## How it works

1. **Read.** Gemini copies the order's text into a fixed JSON schema, exactly as printed. Every value must be found in the OCR text of the image. The values are parsed (amounts as `Decimal`) and checked: each line, the VAT per rate, the totals.
2. **Documents check.** Fakturama's Documents view is searched for the reference. None: a fresh run. An Order without an Invoice: the run checks the Order and resumes at the Invoice. Both: the run checks them and saves nothing.
3. **Order.** A new Order gets the date and reference, the Debtor, a product per line (created with its VAT if missing), each line's quantity, price and discount, the order discount and shipping. The totals are read back against the image, then the Order is saved once.
4. **Invoice.** The Invoice is made from the Order as a follow-up document, checked, marked paid with the payment date and amount, and saved once. Both documents are then checked in the Documents list.

| Record | Found once, same details | Not found | Several, or different details |
| --- | --- | --- | --- |
| Debtor | Reuse | Create | Stop for review |
| Product | Reuse; another price is a warning, since the line gets the image's price | Create, after its VAT | Stop for review |
| VAT | Reuse | Create | Stop for review |
| Payment method | Reuse | Create | |

## What Fakturama does, found live

| Behaviour | How the bot handles it |
| --- | --- |
| Save fails with "Failed to persist contents of part" while an Order's Delivery address tab is selected | The Invoice address tab is selected again after the addresses are read |
| Pressing Down on the last Items row moves to the first row | Rows are walked with a limit and a check for the first row |
| The Order's product selector adds a line and closes as soon as its search leaves one product | The SKU is pasted in one go; if the selector stays open, the exact row is picked |
| A combo item chosen through UIA shows, but is lost on Save | Combo items are picked with real keys |
| A second follow-up from the same Order opens a warning | The run stops for review |
| The Debtor's e-mail is dropped on Save | Reported as a warning |
| A typed order discount of 10 shows as `-10%`; the follow-up Invoice copies it but not the shipping | Read back as `-10%`; shipping is typed again on the Invoice |
| An Arabic keyboard layout turns typed text into Arabic letters | Fakturama is switched to an English layout before typing |

## Tests

```powershell
uv run pytest
uv run pytest -m live
```

- The offline tests run the whole flow against fake screens, plus the extraction, checks, report and CLI. CI runs them, with ruff, on every pull request.
- The live tests drive the real Fakturama on a test workspace: a fresh run, a rerun, a resume after a stop, and stops for review.

## Known limits

- One image per run, in EUR, with Fakturama in English.
- Fakturama must be on the main screen: on a second screen with another display scale, the click points miss.
- An order discount printed as an amount, not a percentage, stops for review at "Read the image".
- Shipping is checked as taxed at the lines' VAT rate, as the tests saw it; an order with shipping and several VAT rates stops for review.
- `samples/shipping_order.png` is drawn by `scripts/draw_shipping_sample.py` to test the order discount and shipping; the brief's sample has neither.

The design document is [design_document.pdf](design_document.pdf).
