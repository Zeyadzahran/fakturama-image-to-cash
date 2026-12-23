# Challenges

The problems that cost the most time, what caused them, how the bot handles them, and what else I considered.
Most were found with small probe scripts against Fakturama 2.2.1 before the flow was written; the rest showed up in live runs.

## Reading Fakturama's tables

### 1. The tables are invisible to UI Automation

What showed: every list in Fakturama (Documents, Products, VATs, the selectors, the Items table) is a NatTable grid. UIA sees it as one pane with scroll bars, with no rows, cells or text.

Fix: the bot reads a grid from a screenshot and the clipboard.
1. OCR of the header row gives each column's name and x range.
2. The pixels give the row positions, and tell an empty row from a filled one.
3. Each row is selected and copied with Ctrl+C. Fakturama copies it as tab-separated text, with `null` for an empty cell. A row with the wrong number of cells stops the run.
4. The whole list is read twice, and the two reads must agree.

Other options:
- Fixed column offsets from the grid's left edge. I used them in the first probes. They break when the window or a column changes width.
- Tab from cell to cell. Slow, and Tab past the Name cell in Items opens a separate dialog.
- Read Fakturama's database directly. The brief asks for the UI, and it would skip Fakturama's own rules.
- Template matching. It finds where something is, but cannot read values.

Code: `fakturama/grids.py`, `App.read_rows`, `App.copy_rows`.

### 2. A copy that silently returns the wrong thing

What showed:
- Ctrl+C with no row selected opens a modal "Internal Error" (`copiedCells is null`).
- A click on an empty area keeps the old selection, so Ctrl+C returns the previous row again.
- Ctrl+A in a list copies only one row.

Fix:
- Before every copy, a unique marker goes on the clipboard. If the marker is still there, the copy did nothing.
- An empty grid is judged from pictures, never by copying.
- Each copy must be a new row.
- An Internal Error means "unreadable", so the run stops. It never counts as "not found".

Code: `App.copy_row`.

### 3. Knowing where a list ends

What showed: Down on the last row of the Items table jumps back to the first row, so "press Down until nothing changes" never ends.

Fix: copying stops when a copy repeats the previous row or the first row. A cap stops a grid whose copies never repeat.

Code: `App.copy_rows`.

### 4. A false "not found" creates a duplicate

This is the most dangerous mistake the bot can make, because "not found" makes it create something: a Debtor, a VAT, a product, or a whole Order.

What showed:
- A list that is still loading looks empty in a screenshot.
- A new workspace has no Orders or Invoices node in the Documents tree at all, so a missing node can mean "no documents" or "not drawn yet".

Fix:
- A list counts as empty only if every picture for 10 seconds shows no first row. A row ends the wait at once, so only a list that is really empty pays for it.
- A missing Documents node counts only when the tree shows other nodes, or when the unfiltered Documents list is empty too.
- `IMAGE_TO_CASH_SLOW` multiplies every wait for a slow machine.

Cost: about a minute on a new workspace, where many things are really missing. Almost nothing on a rerun.

Other options: a shorter wait is faster but can create a duplicate. A loading indicator would be better, but NatTable shows none to UIA.

Code: `ABSENCE_WAIT` in `fakturama/controls.py`, `App.grid_with_rows`, `Screens.document_lists`.

## Values that look right but are not saved

### 5. Fields that do not take normal typing

What showed:
- Dates are segmented fields. Typing `Jul 14, 2026` gave `Dec 21, 1420`. Typing each segment gave `Dec 20, 0026`. UIA SetValue did nothing.
- Company is a multi-line field, so Tab is typed into it as a tab character instead of moving on.

Fix: dates are pasted from the clipboard (Ctrl+A, Ctrl+V, Tab). Multi-line fields are committed with Ctrl+Tab. Every typed value is read back.

### 6. Combo items that do not match their text

What showed: some combo items end with a space (`Credit transfer `), and a combo can list the same item twice.

Fix: items are compared without surrounding spaces. If the combo offers the item zero times or more than once, the run stops. The item is picked with arrow keys, the way a user picks it, and the combo is read back after Save.

Other options: UIA's own select. It works too: four combos chosen that way kept their values after Save and reopen.

Code: `App.select`.

### 7. An e-mail address dropped without a message

What showed: the sample's e-mail `marta.klein@example.test` gets a small red marker while typing and is empty after Save. The same address with `.com` is kept. The marker is not readable through UIA.

Fix: the Debtor is read back after Save. A dropped e-mail goes into the report as a warning. The bot cannot fix it. The brief's own sample uses this address.

### 8. A second address that silently changed the first one

What showed: when I added a second Debtor address, UIA showed four role checkboxes: two from the popup just opened, and two left from the previous one. Toggling all four turned the main address into a delivery address, with no message.

Fix: only the checkboxes within 40 px under the pressed button count. Both addresses' roles are read back after Save.

Code: `Screens.set_roles`.

## Saving

### 9. A Save that fails, and a Save that does nothing

What showed:
- One Order would not save after five tries. Each try added "Failed to persist contents of part" to the Error view, from a NullPointerException in Fakturama's `DocumentEditor.doSave`. The probes did not find the cause. During the build it came back, always while the Delivery address tab was selected.
- Once, Save did nothing until the editor's tab had been clicked.

Fix:
- The Invoice address tab is selected again after the addresses are read.
- The editor's tab is clicked before Save.
- A save counts only when two signs show: the tab takes the document number, and Save turns disabled.
- Save is never pressed twice. On failure, the run stops with the new Error view text. Pressing again could save the document twice.

Code: `App.save`.

### 10. A run that stops halfway must not make a second Order

What showed: a run can stop after the Order is saved and before the Invoice, from a crash, a dialog or Ctrl+C. A second Invoice from the same Order opens a warning, which a careless click turns into a duplicate.

Fix: before anything else, the bot searches Documents for the order's reference.
- Nothing found: a fresh start.
- An Order only: the Order is checked against the image, and only the Invoice is made.
- An Order and an Invoice: both are checked, and nothing is saved.
- The "follow-up already exists" warning is answered No, and the run stops for review.

The evidence has this case: a run stopped right after Save Order, then its resume made only INV000002.

Other options: a local journal of finished steps. It cannot see changes made by hand in Fakturama, and is lost on another machine. Fakturama itself is the record.

Code: `Flow.check_documents`, `Flow.run`.

## Focus and dialogs

### 11. Keys going to the wrong window

What showed:
- During the probes, another window took the foreground four times in the middle of a script.
- With an Arabic keyboard layout active, typed text came out in Arabic letters.

Fix: before every key and click, not once per step, the bot checks that Fakturama is in front. Each time Fakturama comes to the front, the bot sets an English layout. A grid screenshot counts only if Fakturama was still in front when it was taken.

Code: `App.front`, `App.grid`.

### 12. A dialog the first guard did not see

What showed: Fakturama's "follow-up already exists" warning is a child window of the main window, not a top-level window. My first popup check looked only at top-level windows, and missed it.

Fix: before every key, click and bring-to-front, the bot lists the process's titled windows with Win32, and UIA confirms. A dialog the bot did not open stops the run with its title and text. The bot's own selector dialogs are allowed.

Code: `App.check_dialogs`.

### 13. A note that shows only on the second run

What showed: on a new workspace, opening a saved Order of a customer who already has an Invoice shows an "Information" window: the customer "has already ordered 1 times in the past". The first run never opens a saved document, so it only appeared on the rerun. The bot waited for the editor and stopped.

Fix: when the bot opens a document from Documents, it presses OK on this note and then waits for the editor. Any other dialog still stops the run.

Code: `Screens.open_document`, `Screens.close_order_history`.

## Fakturama's selectors

### 14. The product selector closes by itself

What showed: the Order's product selector adds a line and closes as soon as its search leaves one product. With one SKU it was still open after 1.8 s, so it does not always close. A missing SKU `X-1` would also match an existing `X-10` and add the wrong product.

Fix: the bot looks the SKU up in Data > Products first, and creates the product if it is missing. Then it pastes the whole SKU into the selector in one go. If the selector stays open, the bot picks the exact row and copies it again before OK. The new line's SKU is checked. This is a deliberate change to brief steps 3.2-3.3.

Code: `Screens.find_products`, `Screens.add_product`.

### 15. A payment method that the open Debtor does not see

What showed: I created Bank Transfer while a New Debtor editor was open. That editor's Payment combo still listed only "Pay Cash". A new Debtor editor listed both.

Fix: the bot looks the method up in Data > terms of payment before the Debtor editor opens, checks its code and terms, and creates it if it is missing. The Debtor editor then opens once and sees it.

The first live check of this lookup failed: I had guessed five columns for the terms of payment list, and the real list has six. The run stopped with the real header names, as designed, and the fix was one line.

Code: `Flow.payment_method`, `Screens.find_payment_methods`.

## Reading the image

### 16. Gemini can misread, and can be down

What showed:
- A model can change one character of a SKU or one digit of an amount, and the result still looks valid.
- During the build, two Gemini models were overloaded: they returned 503, or took 57 s to answer a tiny prompt.
- Gemini 3.5 and newer ignore the temperature setting.

Fix:
- Every value Gemini returns must appear in RapidOCR's text of the image, with word and number boundaries: `8` does not match inside `88`, and `PAID` does not match inside `UNPAID`.
- The lines, VAT and totals must add up.
- Either check stops the run before Fakturama is touched. The evidence has both cases.
- A server or network error moves on to a second model. A wrong API key fails at once.
- The prompt goes in a system instruction, as Google advises for these models.

Code: `extraction/ocr.py` (`check_ocr`), `order/checks.py`, `MODELS` in `extraction/gemini.py`.

## The workspace

### 17. One currency per workspace

What showed: a Fakturama workspace has one currency, set in File > Preferences > General > Currency locale. A new workspace shows `$`. A locale such as Germany shows `570,00 €`, which the bot could not read.

Fix: the bot reads the workspace's currency from the New Order's Total, before typing anything. A currency other than the image's stops the run for review. Another number format stops it too, and the message names the setting to change.

Code: `Screens.read_currency`, `fakturama/formats.py`.

### 18. A new workspace looks different

What showed: on a new workspace, the Documents tree has no Orders or Invoices node, and a document's "common data" section starts closed, so Cust.Ref. is not on screen. Both broke the first evidence run.

Fix: the missing nodes are handled as in challenge 4. The closed section is found by its shape, a bar under 40 px tall and over 500 px wide, and opened before its fields are used.

Code: `Screens.document_lists`, `Screens.open_common_data`.

## Speed

### 19. A clean run takes about 9 minutes

What showed: a clean run on an empty workspace takes 8 to 9 minutes (8 min 52 s in the recorded run). Building the OCR engine took 0.3 s and its first read 4.7 s, against 2.4 s for a read on an engine already used. The grid header is read with OCR dozens of times per run.

Fix so far: the OCR engine is built once per run. OCR of the order image runs while Gemini reads it, which saves about 9 s of a 24 s read.

What is left: most of the time is OCR of grid headers. Keeping each grid's header between reads should cut a clean run by one or two minutes. It needs a full live retest, so it is in "If I had 3 more hours".
