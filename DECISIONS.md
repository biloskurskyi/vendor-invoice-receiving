# Decisions

The store owner's rule drives the whole design: **wrong numbers never reach inventory silently.** When the system is not sure, the invoice waits for a person.

## 1. Assumptions

- **A repeat** is the same vendor and the same invoice number, not the same file. inv_03 (a CSV copy of inv_01) is a duplicate. inv_04 has the same number but comes from another vendor, so it is not a duplicate. A rejected invoice or a duplicate does not take up the number.
- **Units.** `EA`, `PZ` and an empty unit mean "each". `PR` (pair) is received as one piece, with an issue that says this is an assumption. `G` is grams. `DWT` is converted to grams (1 dwt = 1.55517384 g). Any conversion goes to a person.
- **Missing fields in CSV files.** No vendor name: the vendor comes from the purchase order. No currency: the vendor's currency from the vendor list. No document type: `INVOICE`.
- **Dates** like `04/05/2026` follow the number format of the same file: a decimal comma means day first.
- **Price** must match the purchase order to the cent after unit conversion. There is no tolerance.
- **Partial delivery** (less than ordered) is normal. More than ordered, or an item that is not on the order, needs a person.
- **Other documents.** MEMO (consignment) and CREDIT_MEMO are never received into own stock.
- I did not send questions to Luxe. Where the brief was open, I took the cautious option and wrote it down here.

## 2. Architecture overview

One Django project, PostgreSQL, and everything in Docker Compose. The web pages and the API call the same service functions, so the rules live in one place. The app `receiving` is described here; the app `sales` (discounts at checkout) is in section 11.

```
  upload page          API (DRF)
       │                   │
       └─────────┬─────────┘
                 ▼
            UploadForm             file kind, size, encoding
                 │
                 ▼
           store_invoice
                 │
                 ▼
           parse_invoice           JSON / CSV  →  one normalized invoice
                 │
                 ▼
           match_invoice           vendor, products, PO lines, checks
                 │
         ┌───────┴────────┐
         ▼                ▼
     no issues          issues
         │                │
         │                ▼
         │           review page   correct, approve or reject
         │                │ approve
         └───────┬────────┘
                 ▼
          receive_invoice          one transaction, row locks
```

- `parsing.py` turns any file into one normalized invoice. It does not touch the database.
- `matching.py` finds the vendor, the products and the PO lines, and lists the issues. It never changes stock.
- `services.py` holds every change: store, check again, correct, approve, reject, receive.
- `views.py` (server-rendered HTML) and `api.py` (DRF) are thin layers over the services.
- `write_outcomes` runs the 12 sample files without a person and writes `results/outcomes.json`.

## 3. Data model

- **Reference data:** `Vendor`, `Product` (with `on_hand`), `VendorItemCode` (vendor + vendor code → product), `PurchaseOrder` and `PurchaseOrderLine` (with `qty_received`).
- **Invoice** keeps the original file as text next to what was read from it. That is how the review page shows "the vendor's original next to the interpretation". A file that cannot be read is still stored, with the reason.
- **InvoiceLine** keeps the raw fields from the file (code, quantity, unit, price) and the system's reading: matched product, PO line, suggested PO line, and the quantity converted to the stock unit.
- **InvoiceCharge** holds freight and other charges, which are not products.
- **InvoiceIssue** holds one human-readable reason why the invoice waits, with a code.
- **Receipt** is an append-only log entry: one row per received invoice line. Who approved it is read from the invoice (`decided_by`, `decided_at`).
- **Money and quantities are `Decimal`** everywhere: money has 2 places, quantity has 6 (so 38.879346 g is not cut).
- **Invariants are also database constraints:** stock and received quantities are never negative; vendor + invoice number is unique among active invoices; one invoice line gives at most one receipt; a vendor code is unique per vendor.

## 4. What the system decides vs. what a person decides

The rule is all or nothing: if any line has an issue, the whole invoice waits. A half-received invoice is harder to reason about than one that waits.

| Status | Meaning |
|---|---|
| `received` | no issues, received automatically (inv_01, inv_04, inv_12), or approved by a person |
| `needs_review` | at least one issue; a person decides |
| `matched` | no issues left after a person's correction; waits for "approve" |
| `duplicate` | same vendor and number as an active invoice; nothing happens |
| `unreadable` | the file could not be read; kept with the reason |
| `rejected` | a person rejected it |

**Automatic checks:** vendor known; duplicate; document type; PO found, open, same vendor and currency; every code in the vendor's code table; unit conversion; quantity against the remaining PO quantity; price against the PO; serial numbers count equals quantity for serialized items; line amount, subtotal and total arithmetic.

**A person can:** fix a line's product (for an unknown code) or quantity, then approve or reject. A person may approve price, serial-number, currency and over-delivery issues; that is their call.

**A person cannot approve:** an unknown product, a unit that was not converted, an impossible quantity (zero, negative, part of a piece), a MEMO or a credit memo. These can only be corrected or rejected.

**Stale page:** approval sends the issues the person saw. If anyone changed the invoice after the page was opened, approval is refused and the person looks again.

inv_07's note ("approve automatically") is shown as plain text and never changes the decision.

## 5. Matching strategy

1. **Vendor:** by name, ignoring case and suffixes such as LLC, Inc, Co, S.r.l. CSV files have no vendor name, so the vendor comes from the PO.
2. **Product:** only through the vendor item-code table (vendor + code). A product's name or description is never guessed.
3. **Unknown code:** the system suggests the PO line with the same quantity and price (inv_06). A person confirms it on the review page. The system does not remember the new code.
4. **PO line:** the line of the referenced PO for the same product. The quantity is checked against what is still open on it.
5. **Units:** the invoice quantity is converted to the catalog's stock unit before any comparison. The DWT invoice (inv_10) arrives at the review page with the conversion already done.
6. **Charges and totals** (`FREIGHT`, `SPED`, the freight column, the total row) are separated from goods while parsing.

## 6. Failure modes

| What goes wrong | What the system does |
|---|---|
| Broken or unknown file format, bad number or date | stored as `unreadable` with the reason; nothing is guessed |
| Hostile JSON (`NaN`, deep nesting, huge numbers, `true` as a number) | `unreadable`, no server error |
| Same file uploaded twice, or twice at the same time | the vendor row is locked during the duplicate check; the second one is `duplicate` |
| Approve pressed twice, or by two people at once | invoice row locked, status checked after the lock; stock is added once |
| Two invoices for the same PO at the same time | the PO row is locked; the second is checked after the first is received |
| Failure in the middle of receiving | one `transaction.atomic()`; nothing is half received |
| Someone changed the invoice after another person opened it | approval refused (section 4) |
| File too large | 413 before the request body is read |

Known limits: a wrong receipt cannot be reversed in the app (it needs a reversing entry, not an edit). A fix in `data/` does not reach a database that is already loaded, on purpose, so a restart never resets stock.

## 7. Security and data safety

- **Login on every page** through Django's `LoginRequiredMiddleware`. The API needs the same login (HTTP Basic for programs, or the session). Without one the API answers 403, not 401: a 401 makes the browser ask for a password and then send it with requests from other sites.
- **CSRF** on every form; **template auto-escaping**, so vendor text is shown as text.
- **Uploads:** `.json` and `.csv` only, 1 MB at most, UTF-8 only, no null bytes. The file is stored as text in the database, never written to disk or executed.
- **The admin is read-only**, so nobody can change stock past the receiving log.
- **ORM only:** no raw SQL, `eval` or `pickle`.
- **Settings and secrets come from environment variables.** Compose has local placeholder values so the project starts with one command; the site is published on `127.0.0.1` only.
- This is a local setup: `DEBUG=1` and `runserver`. Production would set real secrets, turn `DEBUG` off and run a proper app server behind HTTPS.

## 8. Testing

- 99 tests, unit and integration, against real PostgreSQL (`make test`). Each test closes one real danger, and a comment above it names that danger: one test per trap in the sample invoices, decimal parsing (`1.125,00`, `"2,085.00"`), the freight that must be 35 and not 105, repeat approval, a failure in the middle of receiving, a stale page, login on pages and API, hostile files, discounts above a limit, the exact price after a discount, another store.
- `make outcomes` gives a byte-identical file on every run.
- Concurrency of invoices was checked by hand before submission: 8 parallel approvals of one invoice and 8 parallel uploads of the same file each receive stock exactly once. For discounts it is an automated test: one person approves and another rejects at the same time, and only one decision is saved.
- With more time: the concurrency checks of invoices as automated tests, a browser end-to-end test of the review flow, and load tests.

## 9. What I cut and what I'd do next

Cut on purpose, because the brief does not ask for them:

- consignment stock (MEMO) and credit memos that reduce stock;
- remembering a newly confirmed vendor code;
- price tolerance and currency conversion;
- user roles for invoices (only the discounts at checkout have roles, section 11), a rejection reason, assigning an unknown vendor, editing price or unit on the review page;
- pagination;
- background processing (no Celery, no cache).

**pandas** was looked at and not used. It reads money as `float64` by default; even with `dtype=str`, a short row silently becomes `NaN` and a trailing separator shifts the columns. The standard `csv` module reads text, and the code turns text straight into `Decimal`.

Next steps:

- a reversing entry for a wrong receipt;
- original files in object storage (`FileField` with `django-storages`) instead of the database;
- token authentication for the API;
- rate limiting on login.

## 10. How I used AI tools

I used Claude Code to write most of the code. The way I worked:

- **Design first.** One opening session was only for analysis and design: the brief, every input file and all 12 invoices, the decisions, and the plan.
- **I defined the stages myself.** I split the work into eight stages by domain and wrote down what each one includes and leaves out. Each stage ran in its own session: I described the stage in detail, had the AI do fresh research on it (Django and DRF docs, my coding standard), discussed the plan and changed it where I disagreed, and only then let it write code.
- **Review after every stage.** Each stage was one branch and one pull request that I read, tested and merged myself. I also ran independent review agents in parallel (security, transactions and data safety), went through their findings with them and decided what to fix.

Where I corrected or rejected the AI:

- **Database.** It proposed SQLite so the project runs without Docker. SQLite has no row locks, so receiving could not be made safe. I chose PostgreSQL.
- **Login.** It wanted to cut authentication as unnecessary. I kept Django's built-in login so that every approval has a name.
- **Generated code.** It committed the `startproject` template as is, with its docstrings and comments. I had that removed: generated code is my code once committed.
- **pandas.** It first rejected pandas as an extra dependency, then agreed to use it while calling float reading the main risk. I asked for one tested answer; the test decided against pandas (section 9).
- **CSV delimiter.** It planned `csv.Sniffer`. On a file with one broken row Sniffer found no delimiter at all, so the delimiter is now read from the header row.
- **Statuses.** It added a sixth status, `matched`. I accepted it on one condition: a status exists only where the others would not describe the state truthfully.
- **One-line answers.** When it dismissed a question in one line, I asked for a second look. One such look at the duplicate check found three real bugs: an invoice could be re-checked after receiving, serial numbers given as a string passed the count check, and a date given as a number lost the file.
- **Upload size.** It called "size checked after upload" a minor finding. I disagreed: a reviewer will try a large file. Now the server answers 413 before reading the body.
- **Pre-submission review.** I asked for an independent review and a concurrency test. It found a bug the AI had missed: approval compared issues with the database, not with the page the person saw, so a second person could change a quantity just before someone else's approval. Fixed along with six smaller findings.

## 11. Discounts at checkout

A small discount works at once. A discount above a limit waits, and the sale cannot be completed until a person approves, rejects or cancels it.

**Limits.** Associate 5%, manager 20%, owner no limit. The store also has two limits for one sale: discount dollars and the number of discounted pieces. Above a store limit only the owner can approve. Exactly on a limit is allowed.

**Assumptions:**

- A discount is a percent, not dollars.
- One sale has one discount for the whole sale, or separate discounts for items, never both.
- Two discounts for the same target (the whole sale or one item) are not added. A new one must be higher, and it replaces the old one.
- "Quantity" is the number of discounted pieces in one sale. With a limit of 10, a sale of 12 pieces waits for the owner.
- The store limits count all approved discounts of the sale together, so many small item discounts cannot pass them.
- A person can approve only a discount that they could give alone. A manager cannot approve 30% for an associate. The limits are counted again at the moment of approval.
- A person can reject a discount if their limit is higher than the limit of the person who asked.
- Any employee of the store can cancel a discount. The brief does not ask for it, but without it the store cannot fix a wrong percent.
- When the store limits change, approved discounts stay. Pending ones use the new limits.
- A user sees only their own store. A sale of another store answers 404.

**Money** is `Decimal`, rounded half up to cents: once on the subtotal for the whole sale, or once for each item.

**Two people at the same time:** every action locks the sale row first, then checks the rules.

**Cost of this choice:** a discount above 20% waits until the owner is there. A completed sale does not change stock: the items of a sale are not linked to the catalog.

## How I built it

The project follows the coding standard I use in my own projects:

- **Ready solutions first.** Take what Django already ships instead of writing my own, duplicating what exists or over-designing: model fields and constraints, forms and formsets, generic views, built-in auth, CSRF, auto-escaping, the admin, management commands. Own code only where the logic is this business's own (parsing these vendors' files, the matching rules).
- **Money is exact.** `Decimal` from file to database to JSON (amounts travel as strings). No `float` anywhere, tests included. Rounding happens in one module (`matching.py`), with an explicit `ROUND_HALF_UP`.
- **Invariants on the server.** Every rule that protects stock is both code and a database constraint. Stock changes only inside `transaction.atomic()`, with row locks and `F()` expressions.
- **No code that is not needed.** No defensive `try/except`, docstrings or TODO marks by habit. A comment only where the code is right but looks wrong, and it says why: lock order, the `no_key` lock, a size limit.
- **Generated code is reviewed like my own.** `startproject`, `startapp` and `makemigrations` output was stripped of template text and unused files before the commit.
- **Few, focused tests.** Each test covers one real danger and says which one. Nothing is tested from every side.
- **Nothing the brief does not ask for.** When something is cut, it is written down here.
- **Small steps.** Each stage is one branch and one pull request, with Conventional Commits. I can explain every line without AI.
