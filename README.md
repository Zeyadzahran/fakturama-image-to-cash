# Fakturama Image-to-Cash

A bot that reads one sales order image and saves it in Fakturama as an Order and a linked Invoice, with the payment status from the image.
It works through Fakturama's own window with Microsoft UI Automation, and checks each step before the next one.

Status: on Fakturama 2.2.1 with a new workspace, the brief's sample image became Order PO000001 and paid Invoice INV000001 (€678.30) in one run, exit code 0, in 8 min 52 s.

Demo video, 3 minutes, with the run sped up: [watch on Google Drive](https://drive.google.com/file/d/1g1hwn2A_Mp5D9UZgGx8kitgrwgdGLdxq/view?usp=sharing).

## The order and the Invoice it became

![The sample order image beside the saved, paid Invoice](docs/images/order-and-invoice.png)

1. The reference WEB-2026-0714-A17 is the Cust.Ref. of both the Order and the Invoice.
2. Northstar Office GmbH, Marta Klein, was created as a Debtor with two addresses: billing and delivery.
3. Each line has the image's SKU, quantity, net price and discount: 2 × 250.00 less 10% is 450.00, 3 × 40.00 is 120.00.
4. The totals match the image to the cent: 570.00 net, 108.30 VAT, 678.30 gross.
5. The image says PAID by Bank Transfer on 2026-07-18, so the Invoice is paid on that date with the full €678.30.

The bot took these two screenshots itself during the clean run. Below each editor, the Documents list shows the saved document's state: the Order is open, the Invoice is paid.

![The saved Order PO000001, open in Documents](docs/runs/clean/13-save-order.png)

![The saved Invoice INV000001, paid in Documents](docs/runs/clean/15-invoice.png)

## Evidence

Six runs on the same new workspace, recorded on 2026-12-23. The stop and resume runs use `samples/shipping_order.png`, an order with shipping and an order discount. Each folder has `report.md`, `run.log` and the extraction. Runs that reach Fakturama also have a screenshot of every step, with boxes where the bot read fields back.

| Run | What happened | Exit code | Time |
| --- | --- | --- | --- |
| [Clean run](docs/runs/clean/report.md) | Everything created on the empty workspace; PO000001 and paid INV000001 saved | 0 | 8 min 52 s |
| [Rerun](docs/runs/rerun/report.md) | Both documents found and checked; nothing saved | 0 | 1 min 36 s |
| [OCR misread](docs/runs/ocr-misread/report.md) | A replay file edited by hand says gross 687.30. The OCR text has no such value, so the run stops before anything is typed. | 2 | 13 s |
| [Wrong total](docs/runs/wrong-total/report.md) | A replay file edited by hand has a total that does not add up. The numbers check stops the run before anything is typed. | 2 | 21 s |
| [Stop after Save Order](docs/runs/stop-after-order/report.md) | A small script stops the bot right after the Order is saved, before the Invoice | 1 | 3 min 6 s |
| [Resume](docs/runs/resume/report.md) | The rerun finds the Order, checks it, and makes only INV000002 | 0 | 2 min 10 s |

## How it works

![Flow of one run](docs/images/flow.png)

1. Read. Gemini copies the image's text into a fixed JSON schema, exactly as printed. RapidOCR reads the same image, and every value Gemini gave must appear in the OCR text. Then the lines, VAT and totals are recomputed with `Decimal`. Nothing is typed into Fakturama until all of this passes.
2. Look up the reference. Fakturama's Documents list is searched for the Cust.Ref. If there is nothing, the run starts fresh. If there is an Order without an Invoice, the Order is checked against the image and the run goes on to the Invoice. If both exist, both are checked and nothing is saved.
3. Build the Order. A New Order gets the date, the reference and Net mode. The Debtor is picked in the Order's address selector, or created with its payment method when no exact row exists. Each line's product is reused or created, its VAT first. Every typed value is read back. The totals are compared with the image, and the Order is saved once.
4. Make the Invoice. The Invoice is created from the saved Order's follow-up area, so the two are linked. Its copied header, addresses, lines and totals are checked. Its payment method is set to the image's. A PAID image ticks paid with the payment date and the full total. The Invoice is saved once, read back, and both documents are checked in the Documents list.

## Why it is built this way

1. When the bot is unsure, it stops and says why. A misread SKU or a second Order looks fine in Fakturama, and someone has to find it later. A stopped run only has to be run again.
2. Two readers must agree on every value. Gemini follows the layout but can change a character. RapidOCR cannot follow the layout, but it does not invent text.
3. A row that shows up is believed at once. An empty list makes the bot create a record, so the bot believes it only after it stays empty for 10 seconds, over at least two reads.
4. Fakturama is the only record. The bot keeps no state file. A rerun asks Fakturama what exists for the reference and goes on from there, so it never makes a second Order and also sees changes made by hand.
5. Every typed value, saved document and list row is read again from the screen. Save is pressed once. It counts only when the tab takes the document number and Save turns disabled.

## Setup

You need Windows 10 or 11.

1. Install Fakturama 2.2.1 from [fakturama.info/download](https://www.fakturama.info/download/).
2. Start it on a new, empty workspace. A run saves a real Debtor, products, an Order and an Invoice.
3. Use Fakturama in English. The bot finds controls by their English names.
4. In File > Preferences > General, set Currency locale to Ireland, so amounts show as `€1,234.50`. A new workspace shows `$`, and any other format stops the run for review.
5. Install [uv](https://docs.astral.sh/uv/). It installs Python 3.12 for this project.
6. Install the [Visual C++ runtime](https://aka.ms/vs/17/release/vc_redist.x64.exe) if it is missing. The OCR library needs it.
7. Get the code:

```powershell
git clone https://github.com/Zeyadzahran/fakturama-image-to-cash.git
cd fakturama-image-to-cash
uv sync
```

Before a run, maximize Fakturama and close every editor and dialog. The bot types with real keys and clicks, so leave the mouse and keyboard alone while it runs. A clean run takes about 9 minutes. It was tested with Fakturama maximized on a 1920x1080 screen at 125% scale, with Windows set to English (United States).

Run the sample with Gemini's saved answer, which needs no API key. OCR still runs on the image.

```powershell
uv run image-to-cash samples/sample_order.png --replay tests/fixtures/sample_raw.json
```

To read a new image, put a [Gemini API key](https://aistudio.google.com/apikey) in `.env` and leave out `--replay`:

```powershell
Copy-Item .env.example .env
uv run image-to-cash path\to\order.png
```

On a slow machine, make every wait twice as long:

```powershell
$env:IMAGE_TO_CASH_SLOW = "2"
```

## Where this differs from the brief

| Brief step | What the bot does | Why |
| --- | --- | --- |
| 3.2-3.3 | Checks whether the product exists in Data > Products. The Order's product selector only adds the line (3.12). | The selector adds a product by itself as soon as its search leaves one result. For a missing `X-1`, that result can be an existing `X-10`. With the Products list checked first, the selector only ever adds the exact product. |
| 3.7 | A new product is opened from the toolbar's "Create a new product". | The left panel's "New product" sometimes threw an Eclipse command error. |
| 2.10 | The payment method is looked up in the terms of payment list, and created if missing, before the Debtor editor opens. | An open Debtor editor never offers a payment method saved after it opened. |
| 2.9, 2.10.5, 3.10 | Debtor discount, payment terms, product cost price and Stock are read and checked, not typed. | Fakturama's defaults are already the brief's values. A different value stops the run. |
| 2.12 | A Debtor the bot just saved and then cannot find fails the run (exit 1), not a review stop (exit 2). | The bot saved the Debtor itself, so its absence means the save failed. |
| 4.2 | Shipping is typed into the amount field while the Shipping combo stays on "Free of shipping costs". | The typed amount counts in the totals and stays after Save. |
| 5.1 | Shipping is typed again on the Invoice. | The follow-up Invoice copies the order discount but not the shipping. |

## What Fakturama does, found live

Each problem's cause and the other options I considered are in [docs/challenges.md](docs/challenges.md).

![How the bot reads a Fakturama table](docs/images/grid-reading.png)

| Behaviour | How the bot handles it |
| --- | --- |
| Its grids (NatTable) show UIA nothing but scroll bars: no rows, no cells | The grid is read from a screenshot. OCR finds the column headers. Each row is selected, copied with Ctrl+C as tab-separated text, and the whole list is read twice. |
| Ctrl+C with no row selected opens a modal "Internal Error" | An empty grid is judged from pictures of its first row over a short wait, never by copying |
| Down on the last Items row jumps to the first row | Rows are copied until a copy repeats the previous or the first row |
| The product selector adds a line and closes once its search leaves one product | The SKU is pasted in one go. If the selector stays open, the exact row is picked and copied again before OK. |
| Typed dates come out scrambled | Dates are pasted |
| Save fails with "Failed to persist contents of part" while the Delivery address tab is selected | The Invoice address tab is selected again after the addresses are read |
| A `.test` e-mail address is dropped on Save | Reported as a warning |
| A typed order discount of 10 shows as `-10%` | Read back as `-10%` |
| A second follow-up from the same Order opens a warning | The bot answers No and stops for review |
| Opening a saved document of a customer with an earlier Invoice shows a "has already ordered" note | The bot presses OK, then waits for the editor |
| A new workspace has no Orders or Invoices list in Documents, and the "common data" section starts closed | A missing list counts as empty only once the Documents tree has loaded; the section is opened before use |
| An Arabic keyboard layout turns typed text into Arabic letters | Fakturama is switched to an English layout before typing |

## If I had 3 more hours

1. Run more orders live to find edge cases: prices that do not divide evenly, German names, an unpaid order, billing equal to delivery. In the same runs, pick every combo with UIA's own select instead of keys, and keep it if the runs pass. About 1 hour.
2. Cache each grid's header between reads instead of reading it with OCR every time, to cut the run time. About 1 hour.
3. Scroll the Items table, so an order can have more lines than the table shows. About 1 hour.

## Reference

### If it stops

The console, `run.log` and `report.md` name the step and the reason. The step's screenshot shows the screen at that moment. In run order:

| Step | Exit | Why it stops | What to do |
| --- | --- | --- | --- |
| Preflight | 1 | Fakturama is not open or not in English, a dialog is open, an editor has unsaved changes, or a `New ...` tab is left from a stopped run | Fix it and rerun. A tab left by a stopped run can be closed without saving. |
| Read the image | 1 | No `GEMINI_API_KEY`, Gemini failed, the file is not PNG, JPEG or WebP, or the `--replay` file does not fit the schema | Fix the key, the file or the network, and rerun |
| Check against OCR | 2 | A value Gemini gave is not in the OCR text | Compare `extraction.json` with the image, correct it, and rerun with `--replay <run folder>/extraction.json` |
| Read the image | 2 | A value is unreadable, or is not an amount, a date or a percentage | Same as above |
| Check the numbers | 2 | Lines, VAT or totals do not add up; the payment method is not one of the brief's three; a PAID order has no payment date; shipping on an order with several VAT rates | The image itself is inconsistent, or outside what the bot handles |
| Order header | 2 | The workspace shows amounts in another currency or format | Set Currency locale to Ireland and rerun |
| Documents check | 2 | Several Orders or Invoices have the reference, or an Invoice has no Order | Clean them up in Fakturama by hand |
| Debtor | 2 | Several Debtors match, a Debtor has the name with other details, or Fakturama warns of a contact with the same name and street | Merge or correct the Debtors in Fakturama |
| Product, VAT | 2 | Several products have the SKU, the product has another VAT, several VATs have the name, the VAT has another rate or code, or a product or VAT the bot just saved is not found again | Correct the product or VAT in Fakturama |
| Invoice | 2 | The Order already has a follow-up document | Check the Order's documents |
| Order check, Done check | 2 | An existing Order or Invoice with the reference differs from the image, or another order uses the reference | Compare it with the image by hand |
| Any step | 1 | A dialog is open before the step, a field did not take a value, a Save showed no sign of success, or a list did not show what was saved | Look at the step's screenshot and `run.log`, then rerun. The run resumes from what Fakturama has. |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The Order and its Invoice are saved, paid if the image says PAID; or a rerun found them already done |
| 2 | Stopped for review: the image or Fakturama's data needs a person's decision |
| 1 | Failed: Fakturama did not do what the bot asked, or the bot could not start |

### Run folder

Each run gets `runs/<date>-<time>-<image name>/`:

| File | What it holds |
| --- | --- |
| `image.<ext>` | The order image |
| `extraction.json` | What Gemini read, as printed on the image |
| `ocr.txt` | The OCR text the extraction was checked against |
| `run.log` | Every step with its time, and every decision (reuse, create, stop) with its reason |
| `01-documents-check.png`, ... | One screenshot per step. Where the bot read fields back, each has a numbered box. |
| `report.md`, `report.json` | Outcome, exit code, Order and Invoice numbers, warnings, the image's values, the screenshots |

### Tests

```powershell
uv run pytest
```

The offline tests take under 30 seconds. They run the whole flow against fake screens, plus the extraction, the checks, the report and the CLI. CI runs them with ruff on Windows for every pull request.

The live tests drive the real Fakturama: creating and reusing a Debtor, a resume after the Order, an order discount with shipping, and stops for review. They expect the data of the development workspace (the sample's Order, Debtor and products), so they fail on a new workspace. They take the mouse and keyboard and save records in the open workspace:

```powershell
uv run pytest -m live
```

### Known limits

- Dates must be printed as YYYY-MM-DD.
- Amounts must look like 1,234.50, optionally with a three-letter currency code. `€250.00` and `250,00` stop the run.
- Every customer field must be on the image: company, contact, alias, e-mail, phone, both addresses.
- The contact name is split at the first space: "Anna Maria Schmidt" gives first name "Anna".
- An order with more lines than the Items table shows on screen fails at the first hidden line.
- A grid is read only when Fakturama's window is wide enough to show its whole header row. Maximize Fakturama.
- Two identical rows in a list are read as one, so two identical products or VATs are not seen as "several".
- Only the brief's three payment methods: Bank Transfer, Credit Card, SEPA Direct Debit.
- An order discount printed as an amount, not a percentage, stops the run.
- RapidOCR reads ä, ö, ü as a, o, u and ß as B. A value that matches only without accents passes with a warning, so the OCR check cannot catch an accent Gemini added or dropped.
- A Debtor has one company name, so a different delivery or billing name on the image is not kept. The report warns about it.
- The OCR check proves a value is printed somewhere on the image, not where. A short number like `2` is weak proof.
- Click points come from live control positions. It was tested with two screens at the same scale. Screens with different scales may shift them.
- The bot needs an unlocked desktop that nobody else uses during the run.

### Code map

Start at `flow.py`. It holds every step and decision, and never imports pywinauto, so the tests run it with fake screens.

| Path | What it does |
| --- | --- |
| `cli.py` | The command: run folder, preflight, extraction, flow, exit code |
| `flow.py` | The steps in the brief's order, with reuse, create and stop decisions |
| `compare.py` | What Fakturama shows compared with the image; no screens, each check returns the difference or nothing |
| `extraction/` | Gemini call, OCR check, parsing the text into an `Order` |
| `order/` | The `Order` model, the arithmetic checks, exact matching of rows |
| `fakturama/app.py` | One Fakturama process: keys and clicks only while it is in front, read-back, Save with proof |
| `fakturama/screens.py` | Each Fakturama screen the flow uses, as one method per action |
| `fakturama/grids.py` | Reading NatTable grids from a screenshot and the clipboard |
| `fakturama/controls.py`, `formats.py` | Finding a field by its name or its label; Fakturama's formats for dates, money and VAT |
| `report.py` | `report.md` and `report.json` |

The design document is [design_document.pdf](design_document.pdf).
