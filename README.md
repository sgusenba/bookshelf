# Bookshelf

A self-hosted web app for cataloging a private book collection. It runs in a Debian LXC container on your
local network and works on desktop and phone browsers, in German and English.

- **Catalog** books by genre (taxonomy from Wikipedia's *List of writing genres*) and by reading age.
- **Add books** by hand, by ISBN (typed, scanned live with the phone camera, or from a photo of the barcode),
  or from photos of covers and shelf rows. Photos are processed in the background and land in a review queue.
- **Book data** comes from Open Library, Google Books and the Deutsche Nationalbibliothek.
- **Local image recognition model** (runs on your server via Ollama, nothing leaves the network) and an
  **optional Gemini fallback** (free tier) for photos that text recognition cannot match.

See [docs/SPEC.md](docs/SPEC.md) for the specification and [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)
for the plan.

## Install

### On Proxmox VE (recommended)

Run on the Proxmox host as root. It creates an unprivileged Debian container (4 cores, 6 GB RAM, 24 GB disk, room
for the local image recognition model; `LOCAL_AI=no` gives a small one with 2 cores, 2 GB RAM, 16 GB disk)
and installs Bookshelf in it:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/sgusenba/bookshelf/main/deploy/lxc/create-container.sh)"
```

Adjust with environment variables, for example a fixed container ID and IP address:

```bash
CTID=106 IP=192.168.1.60/24 GW=192.168.1.1 bash -c "$(curl -fsSL https://raw.githubusercontent.com/sgusenba/bookshelf/main/deploy/lxc/create-container.sh)"
```

All options: `CTID`, `CT_HOSTNAME`, `STORAGE`, `TEMPLATE_STORAGE`, `BRIDGE`, `CORES`, `MEMORY`, `SWAP`, `DISK`,
`IP`, `GW`, `LOCAL_AI=yes|no`, `BOOKSHELF_ADMIN_PASSWORD`, `SKIP_INSTALL=1`.

### In an existing Debian 12/13 container or VM

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/sgusenba/bookshelf/main/install.sh)"
```

The installer sets up PostgreSQL, Tesseract, a Python virtualenv in `/opt/bookshelf`, systemd services,
nightly backups and Caddy with a local HTTPS certificate.

The login is **`admin` / `admin`**. Change the password under **Settings** after the first login
(or set `BOOKSHELF_ADMIN_PASSWORD` when installing).

At the end it prints the addresses, e.g. `https://bookshelf.lan` and `https://192.168.1.60`.

## Phones

Live barcode scanning needs HTTPS that the phone trusts:

1. Open the site on the phone and accept the certificate warning once.
2. Go to **Settings → Phone setup → Download certificate** and install it
   (iPhone: then enable it under *General → About → Certificate Trust Settings*).
3. Use the browser's **Add to Home Screen** to open Bookshelf like an app.

Without the certificate you can still add books with **Take a photo of the barcode**; that works over any
connection.

## Using it

| Page | What it does |
|---|---|
| Books | Search (typo-tolerant), filter by genre (incl. sub-genres), reading age, language, format, year |
| Add | Manual entry with duplicate warning, author suggestions, genre tree, cover upload |
| Scan | Live barcode scan, barcode photo, typed ISBN; *rapid mode* returns to the scanner after each save |
| Photos | Upload cover/back photos or shelf photos (one row of spines). Several photos of the same book are combined into one detection, which improves the match |
| Review | Detections with up to 5 candidates: add with one tap, edit & add, search again, ask Gemini, skip |
| Genres / Settings | Edit the genre tree and age groups, Gemini, export/import (CSV/JSON), password |

## Configuration

`/etc/bookshelf/bookshelf.env` (restart with `systemctl restart bookshelf-web bookshelf-worker`):

| Variable | Default | |
|---|---|---|
| `BOOKSHELF_GEMINI_API_KEY` | – | Default key; easier: enter it under **Settings → Gemini fallback** (that one wins) |
| `BOOKSHELF_GEMINI_MODEL` | `gemini-flash-latest` | Default; can be changed under Settings |
| `BOOKSHELF_GEMINI_DAILY_BUDGET` | `20` | Default requests per day (changeable under Settings); jobs wait for the next day when it is used up |
| `BOOKSHELF_GOOGLE_BOOKS_API_KEY` | – | Optional, for higher Google Books limits |
| `BOOKSHELF_SCAN_RETENTION_DAYS` | `30` | Processed scan photos are deleted after this many days |
| `BOOKSHELF_MATCH_THRESHOLD` / `BOOKSHELF_REVIEW_THRESHOLD` | `0.85` / `0.5` | Confidence for *matched* / *unsure* |
| `BOOKSHELF_TESSERACT_LANGS` | `deu+eng` | |

Local model: installed automatically when the container has at least 5.5 GB RAM (the Proxmox script creates
one with 4 cores and 6 GB). Status, model choice and downloads: **Settings → Local image recognition**.
To add it to an existing container, give it more memory in Proxmox and run `BOOKSHELF_LOCAL_AI=yes bookshelf-update`.
It runs on the CPU, so it is slow but works in the background; it is asked before Gemini.

Gemini: get a free key at [Google AI Studio](https://aistudio.google.com/apikey), paste it under
**Settings → Gemini fallback** (it is checked with Google when saved and never shown again), then switch Gemini on.

Privacy: with Gemini switched on, the cropped photo of an unsure book is sent to Google. On the free tier
Google may use it to improve its products. Everything else stays local, apart from the ISBN and search
lookups at Open Library, Google Books and the DNB.

## Maintenance

| Task | Command (inside the container, as root) |
|---|---|
| Update to the latest version | `bookshelf-update` (backs up the database first) |
| Backups | nightly at 02:30 to `/var/lib/bookshelf/backups` (14 days kept); also use Proxmox vzdump for covers/photos |
| Restore a backup | `/opt/bookshelf/deploy/restore.sh /var/lib/bookshelf/backups/bookshelf-….dump` |
| Reset the password | `runuser -u bookshelf -- /opt/bookshelf/.venv/bin/bookshelf-admin set-password` |
| Logs | `journalctl -u bookshelf-web -u bookshelf-worker -f` |
| Performance check | `runuser -u bookshelf -- /opt/bookshelf/.venv/bin/bookshelf-admin generate-demo 5000`, then `… benchmark`, then `… delete-demo` |

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && pytest                       # unit tests run without a database
BOOKSHELF_TEST_DATABASE_URL=postgresql+psycopg://user:pw@localhost/bookshelf_test pytest   # all tests (database is wiped!)
```

Run locally against a database: set `BOOKSHELF_DATABASE_URL`, `BOOKSHELF_DATA_DIR=./data`, run
`alembic upgrade head`, `bookshelf-admin seed`, `bookshelf-admin set-password`, `bash scripts/fetch_vendor.sh`,
then `uvicorn app.main:app --reload` and `bookshelf-worker`.

The genre seed (`app/seed/genres.yaml`) is generated by `scripts/build_genres.py` from Wikipedia
(CC BY-SA 4.0) and committed after review.

## License

See [LICENSE](LICENSE).
