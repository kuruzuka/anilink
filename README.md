# AniLink – Cooperative Harvest-to-Market Tracker

CS 26 prototype · Django web application · SDG 9 (Target 9.3)

AniLink follows a farmer's harvest from the farm to the market. The cooperative registers
its member farmers, records and values each harvest delivery with a buying price list,
hauls batches to market without overloading its vehicles, records what the loads sold for,
and sees its net income per trip, crop, and month. Each farmer sees their own earnings.
Access is controlled by role (RBAC).

## Run it

Requires Python 3.12 or newer.

```bash
cd anilink
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo         # demo accounts, members, prices, and harvests
python manage.py runserver
```

Open http://127.0.0.1:8000 and sign in. All demo accounts use the password
`harvest-demo-2026` (local demo only).

| Username | Role | What to show |
|---|---|---|
| `manager` | Cooperative Manager | Everything, including edits, price list, vehicles, deliveries, market sales, income reports, users, audit log |
| `encoder` | Field Encoder | Record harvests, import CSV, plan and load hauling trips; edit/delete, income, and users pages are denied |
| `farmer` | Farmer Member | Only their own deliveries; every other page is denied |

To start over with fresh demo data: `python manage.py seed_demo --reset`

To try the CSV import, use **Import CSV → Download sample file**. The sample has 5 valid
rows and 9 invalid rows, so the result shows both saved rows and rejected rows with
line numbers.

## Run the automated tests

```bash
python manage.py test
```

85 tests cover the RBAC rules for every page and role, validation boundaries, value
computation, the price list file, CSV import and export, the audit log, summaries,
hauling rules (capacity, one trip per batch, delivery, cancellation), sale rules,
income computation, and the report classes.
The tests use a temporary folder, so they never change your real data files.

## Project structure

```text
anilink/
├── manage.py
├── config/                 Django settings and main URL list
├── accounts/               Login, roles (RBAC), user accounts
│   ├── roles.py            ROLES tuple, get_role()
│   └── decorators.py       @role_required – blocks pages a role may not open
├── core/                   Dashboard, audit log, shared helpers
│   ├── errors.py           AniLinkError and the exception classes that inherit from it
│   ├── audit.py            Writes and reads logs/audit.log (append mode)
│   └── management/commands/seed_demo.py
├── members/                Subsystem 1: Member Registry
│   └── services.py         Member validation and counting functions
├── harvests/               Subsystem 2: Harvest Intake
│   ├── constants.py        Crops, grades, limits, CSV columns (tuples)
│   ├── pricing.py          PriceList class: reads, checks, and saves prices.json
│   └── services.py         Validation, value, CSV import/export, summaries
├── hauling/                Subsystem 3: Hauling and Delivery
│   └── models.py           Vehicle, HaulingTrip (enforces its own rules), TripLoad
├── market/                 Subsystem 4: Market and Income Reports
│   ├── finance.py          TripFinancials: one trip's income
│   ├── reports.py          Report base class + by-trip, by-crop, by-month reports
│   └── services.py         record_sale() and its rules
├── templates/              Shared layout, sidebar, 403 page, partials
├── static/                 Compiled CSS, HTMX, Alpine.js, Chart.js, Inter font, sample CSV
├── tailwind/input.css      Design system source for Tailwind CSS
├── data/prices.json        Buying price list (created by seed_demo)
├── logs/audit.log          One line per action (created automatically)
└── exports/                CSV exports are written here
```

Each subsystem keeps its logic out of the views, in plain Python functions and classes
(`services.py`, `pricing.py`, `finance.py`, `reports.py`, and the `HaulingTrip` methods),
so it can be tested and explained on their own.

## Files the program reads and writes

| File | Format | Mode | Purpose |
|---|---|---|---|
| `data/prices.json` | JSON | `r` to load, `w` to save (via a temp file, then renamed) | Buying price per kg for each crop and grade |
| `data/prices.backup.json` | JSON | copied before each save | Last good price list; **Restore last backup** uses it |
| `logs/audit.log` | Text, one line per action | `a` (append) | Who did what and when |
| `exports/harvests_YYYYMMDD_HHMMSS.csv` | CSV | `w` | Exported harvest records |
| `exports/income_<report>_YYYYMMDD_HHMMSS.csv` | CSV | `w` | Exported income report with a TOTAL row |
| Uploaded `.csv` | CSV (UTF-8) | read in memory | Bulk import of harvest records |

A missing or damaged `prices.json` does not crash the program: pages show a warning and
the manager can re-enter the prices or restore the backup.

## Changing the design

The compiled stylesheet `static/css/app.css` is already included, so you don't need
Node.js to run the app. Only if you add or change Tailwind classes in a template,
rebuild the CSS (needs Node.js):

```bash
npm install
npm run build:css        # or: npm run watch:css while editing
```

## Notes and limitations

- The buying prices are illustrative and not real market data.
- Demo settings (`DEBUG = True`, a fixed secret key) are for a local classroom demo only.
- The cooperative buys each batch outright at its buying price; it pays for hauling and
  keeps the market sales. A batch is hauled whole and cannot be split across trips.

## Libraries used

Django (BSD), HTMX (BSD-0), Alpine.js (MIT), Chart.js (MIT), Tailwind CSS (MIT),
Inter font (SIL Open Font License, see `static/fonts/Inter-LICENSE.txt`).
