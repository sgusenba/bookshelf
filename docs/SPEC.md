# Bookshelf – Specification

A self-hosted web app to catalog a private book collection (≤ 5,000 books).
It runs in an LXC container on the local network and works in desktop and mobile browsers.

---

## 1. Architecture

### 1.1 Overview

```
 Phone / Desktop browser
          │  HTTPS (needed for camera access)
          ▼
 ┌──────────────── LXC container (Debian) ────────────────┐
 │  Caddy (reverse proxy, local TLS)                       │
 │     │                                                   │
 │     ▼                                                   │
 │  Web app (FastAPI + server-rendered UI, HTMX)           │
 │     │                 ▲                                 │
 │     ▼                 │ jobs (Postgres queue)            │
 │  PostgreSQL  ◄──── Worker (image recognition, lookups)  │
 │                                                         │
 │  /var/lib/bookshelf/images  (uploaded photos, covers)   │
 └─────────────────────────────────────────────────────────┘
          │ outbound HTTPS only
          ▼
 Open Library · Google Books · DNB (Deutsche Nationalbibliothek) · optional search API
```

### 1.2 Technology decisions

| Area | Choice | Reason |
|---|---|---|
| Language | **Python 3.12+** | Best libraries for the image/OCR part (OpenCV, Tesseract, zxing-cpp, rapidfuzz). Also fine for a web app of this size. |
| Web framework | **FastAPI** + Jinja2 templates + **HTMX** | Server-rendered pages are fast on phones and need no separate frontend build. HTMX adds interactivity without a SPA. |
| CSS | Pico CSS (+ a small app stylesheet) | Responsive and mobile-first out of the box. |
| Database | **PostgreSQL** (Debian's packaged version) | See §1.3. |
| ORM / migrations | SQLAlchemy 2 + Alembic | Versioned schema; the install/update script runs migrations. |
| Background jobs | Postgres-backed queue (`SELECT … FOR UPDATE SKIP LOCKED`, table `jobs`) | No Redis/RabbitMQ needed; one less service. |
| Barcode (browser) | `BarcodeDetector` API: native where available (Chrome on Android), otherwise the `barcode-detector` ponyfill on zxing-wasm | Decodes the ISBN on the phone (live camera or photo) and sends only the number; photos are uploaded only if the phone cannot read them. |
| Barcode (server) | `zxing-cpp` (Python bindings) | Decodes barcodes from uploaded photos. Works when live scanning fails. |
| OCR | Tesseract (`deu` + `eng` language packs); PaddleOCR as optional upgrade | Reads titles/authors from spines and covers. |
| Reverse proxy / TLS | Caddy with `tls internal` | Browsers only allow camera access over HTTPS (or localhost). |
| Process management | systemd units (`bookshelf-web`, `bookshelf-worker`) | Native to the container; no Docker needed. |

### 1.3 Is PostgreSQL a good fit?

**Yes.** 5,000 books is a tiny dataset for any database, so the choice comes down to features and convenience:

- **Fuzzy search (`pg_trgm`)**: trigram similarity finds "Der Herr der Ringe" when the OCR reads "Der Herr der Rlnge". This matters for image recognition and for search in general.
- **Search text** per book (title, authors, publisher, ISBN), normalised for umlauts/accents, searched with trigram word similarity.
- **JSONB**: stores the raw API responses from Open Library, Google Books and DNB without needing a fixed schema for them.
- **Job queue**: `SKIP LOCKED` lets Postgres act as the work queue for offline image processing, so no extra broker is needed.
- **Reliable backups** with `pg_dump` on a systemd timer.

The honest alternative is **SQLite**, which would also handle 5,000 books easily and needs no server process. Postgres is still the better choice here: you asked for it, the trigram features are directly useful, and the worker and web processes write at the same time, which Postgres handles more gracefully. Postgres only needs about 100–200 MB of RAM at this size.

### 1.4 Hosting: LXC container recommendation

The host is Proxmox VE. A helper script (`deploy/lxc/create-container.sh`, run on the Proxmox host) creates the container with these settings.

| Setting | Recommendation |
|---|---|
| Template | **Debian 13 (trixie)**, or Debian 12 |
| Type | Unprivileged container with `nesting=1` (Proxmox's default; Debian 13's systemd needs it). No Docker. |
| CPU | 2 cores (OCR jobs benefit from 4) |
| RAM | 2 GB (4 GB if PaddleOCR is enabled) |
| Swap | 512 MB |
| Disk | 16 GB root. Photos are ~1–3 MB each before downscaling and are stored resized, so 5,000 books plus scan photos fit in a few GB |
| Network | Static IP or DHCP reservation, plus a local DNS name (e.g. `bookshelf.lan`) |
| Backups | Proxmox vzdump of the container, plus the app's nightly `pg_dump` |

### 1.5 Installation script

`install.sh`, run as root inside a fresh container:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/sgusenba/bookshelf/main/install.sh)"
```

It will:

1. Install system packages: `git`, `python3-venv`, `postgresql`, `postgresql-contrib`, `tesseract-ocr`, `tesseract-ocr-deu`, `tesseract-ocr-eng`, `libzbar0` / zxing deps, `caddy`.
2. Create the system user `bookshelf`, plus `/opt/bookshelf` (code) and `/var/lib/bookshelf` (images, backups).
3. Clone the GitHub repo (or `git pull` if it already exists).
4. Create a Python venv and install the app and its dependencies (`pip install -e`).
5. Create the Postgres role and database (peer authentication over the local socket, so no database password), and enable the `pg_trgm` extension.
6. Write `/etc/bookshelf/bookshelf.env` (DB URL, secret key, optional API keys), but only on first run.
7. Run Alembic migrations and seed the reference data (genres, age groups).
8. Install and enable the systemd units for the web app, the worker and the backup timer.
9. Configure Caddy with local TLS and print the URL plus how to trust the CA certificate on phones.
10. Create the login `admin` with the default password `admin` (or `BOOKSHELF_ADMIN_PASSWORD`); the user changes it under Settings.

The script is **idempotent**: running it again updates the app (pull, install dependencies, migrate, restart).

### 1.6 Mobile-friendliness

- Mobile-first layouts. The scan page is a single big "Scan" button with the camera view filling the screen.
- Live barcode scanning needs HTTPS, which is why Caddy uses local TLS. As a fallback, `<input type="file" accept="image/*" capture="environment">` opens the camera app and uploads the photo. This works even without a trusted certificate.
- Batch photo upload: pick or take many spine/cover photos in one go and let the worker process them.
- The app can be installed as a PWA (manifest + icons) so it opens like an app on the phone.

### 1.7 Security

- Local network only; no public exposure is expected.
- One login (session cookie, argon2-hashed password). Multiple users are out of scope.
- API keys (Google Books, optional vision/search providers) live in the env file, never in the repo.

---

## 2. Requirements

### 2.1 Cataloging

**R1 – Book record.** Each book has: title, subtitle, author(s), ISBN-10/13, publisher, publication year, language, edition, page count, format (hardcover / paperback / e-book / audiobook), cover image, description, genre(s), age group, notes, and the date it was added. Multiple copies of the same edition are allowed (copy count).

**R2 – Genres.** Genres follow the [Wikipedia list of writing genres](https://en.wikipedia.org/wiki/List_of_writing_genres):
- They are stored as a **hierarchical taxonomy** (e.g. *Fiction → Speculative fiction → Science fiction → Cyberpunk*) and seeded from a version-controlled seed file built from that list.
- A book can have **several genres**.
- Users can add, rename or merge genres in the UI.
- Genre suggestions from the metadata APIs (subjects/categories) are mapped to the taxonomy where possible, and the user confirms them.

**R3 – Age.** Each book gets a **target age group** (reading age):
- Default groups: *0–3 (baby/toddler)*, *4–7 (picture books / early readers)*, *8–12 (middle grade)*, *13–17 (young adult)*, *Adult*, plus an optional exact min age (e.g. "ab 10").
- The groups are editable.
- Publication year is stored separately, so browsing by "how old the book is" is also possible.

**R4 – Browse & search.** Search across title, author, publisher and ISBN, with typo tolerance. Filters for genre (including sub-genres), age group, language, format and year. Sort by title, author, year or date added. Grid view with covers on mobile, table view on desktop.

### 2.2 Adding books

**R5 – Manual entry.** A form with all fields, author autocomplete, a genre picker and a cover upload. Duplicate detection warns when the same ISBN or a similar title+author already exists.

**R6 – Add by ISBN.**
- Type an ISBN, or scan an **EAN-13 barcode or QR code** with the phone camera (live) or from a photo.
- Validate the ISBN checksum and convert ISBN-10 ↔ ISBN-13.
- Look up the metadata in parallel from **Open Library**, **Google Books** and **DNB** (good for German-language books), then merge the results.
- Show a prefilled form for confirmation. The user can adjust it, then save.
- "Rapid mode": scan → confirm → next scan, for quickly cataloging a whole shelf.

**R7 – Add by image (spine, cover or back).** Processing is **offline/asynchronous**; no live detection is needed.
1. The user uploads one or many photos. A photo may show **one cover/back** or **a row of spines**.
2. The worker processes each photo:
   1. **Barcode first:** if an ISBN barcode is found (typically on the back), use the R6 lookup. This gives high confidence.
   2. **Spine segmentation:** for shelf photos, split the image into individual spines (vertical edge/line detection; an optional ML model later).
   3. **OCR** each spine/cover crop, trying rotations of 0/90/270°.
   4. **Search:** query the metadata APIs with the OCR text (title/author). Optionally also query a web search (self-hosted SearXNG or a search API) to find ISBNs, then resolve them via R6.
   5. **Rank candidates** by fuzzy similarity between the OCR text and each candidate's title/author, plus cover-image similarity (perceptual hash) where a cover is available.
3. Each detection gets a **confidence score** and a status:
   - `matched`: high confidence. Can be auto-accepted (configurable) or confirmed with one tap.
   - `needs_review`: **flagged as unsure**. Shows the cropped image next to the **top 5 possible matches**. The user picks one, edits it, searches manually, or enters the book manually.
   - `no_match`: nothing found. Offers manual entry with the OCR text prefilled.
   - `merged`: the photo shows a book that was already photographed (see step 6).
4. A **review queue** page lists all pending detections and works well on mobile (swipe/tap to accept).
5. Original photos and crops are kept until the review is done, then cleaned up (configurable).
6. **Duplicate photos are merged.** A new detection is folded into an earlier one (from another upload) when
   - the crops look alike (perceptual hash, at most 10 of 64 bits differ; 6 when there is no text to confirm) and the texts read from both do not contradict each other (so look-alike volumes of a series stay apart), or
   - both barcodes carry the same ISBN, or
   - both open detections point to the same book (e.g. front cover and back with barcode).

   The merged detection is scored again with the evidence of both photos: the OCR text is combined and the catalog searched again, and a candidate found independently in two *different* photos gets a combined score `1 − (1 − a)(1 − b)` (max. 0.98). The same photo uploaded twice adds no evidence. A photo of a book that was already added or skipped is just marked as a repeat. The review page shows all photos of a detection, and each can be separated again.

**R7a – Pluggable recognizers.** Recognition runs behind one interface, so the engine is a setting:

| Recognizer | Where | Cost | Notes |
|---|---|---|---|
| Tesseract OCR | local | free | **Default.** Good on covers, weak on stylised or vertical spine text. |
| Local vision model (Qwen3-VL via Ollama, built) | local | free | Reads covers and spines like Gemini, without anything leaving the network; slow on CPU (background job). Needs about 6 GB RAM for the container. |
| Google Gemini API (free tier) | cloud | free within limits | Reads spines very well and can return title/author directly. Free-tier limits are small and not guaranteed; free-tier inputs may be used by Google to improve its products. |
| OCR.space | cloud | free up to 25,000 requests/month | Plain OCR; 1 MB image limit. |
| Google Cloud Vision | cloud | first 1,000 units/month free | Needs a billing account. |
| Azure AI Vision (F0) | cloud | free tier, 20 calls/minute | Needs an Azure account. |

Cloud recognizers are **off by default** and need an API key in the env file. Photos leave the network only when one is enabled. A recognizer can be used only as a fallback for detections that ended up `needs_review` or `no_match`.

### 2.3 Later (not in the first pass)

**R8 – Location.** Tag where a book is (room → shelf → row/position). The schema leaves room for a nullable `location_id`, but no UI is built for it yet.

### 2.4 Non-functional requirements

| ID | Requirement |
|---|---|
| N1 | Runs on Linux in an LXC container with the resources listed in §1.4. |
| N2 | Pages load in < 1 s on the LAN for a 5,000-book catalog; search responds in < 200 ms. |
| N3 | Image jobs run in the background; the UI stays usable. Target is < 30 s per spine photo on 2 cores. |
| N4 | The app keeps working when external APIs are unreachable (manual entry still works; lookups are retried later). |
| N5 | Nightly `pg_dump` backup with 14-day retention; CSV/JSON export and import of the whole catalog. |
| N6 | The UI works on current mobile Safari and Chrome, with a 360 px minimum width. |
| N7 | UI in German and English from the start, switchable per browser (default from the browser's language). All UI text is translated via a German dictionary keyed by the English text (`app/translations_de.py`). Book data itself is not translated. |

---

## 3. Data model (first pass)

```
books            id, title, subtitle, isbn13, isbn10, publisher_id, year, language,
                 edition, pages, format, description, age_group_id, min_age,
                 cover_image_path, copies, notes, location_id (NULL, future),
                 created_at, updated_at, metadata_pending, search_text
authors          id, name, sort_name
book_authors     book_id, author_id, role (author/translator/illustrator), position
publishers       id, name
genres           id, name, parent_id, wikipedia_slug, sort_order
book_genres      book_id, genre_id
age_groups       id, name, min_age, max_age, sort_order
metadata_cache   isbn, source, fetched_at, payload (JSONB)
scan_uploads     id, image_path, uploaded_at, status
scan_detections  id, upload_id, crop_path, kind (barcode/spine/cover),
                 ocr_text, confidence, status (matched/needs_review/no_match/accepted/rejected),
                 book_id (when accepted)
scan_candidates  id, detection_id, source, isbn, title, authors, cover_url, score, payload (JSONB)
users            id, username, password_hash
```

Indexes: trigram GIN on `books.search_text` and `authors.name`; plain index on `isbn13` (not unique: the same edition may be entered twice on purpose; the app warns about duplicates).

---

## 4. Decisions

| Topic | Decision |
|---|---|
| Age | Reading age (target audience). |
| UI language | German and English. |
| Users | One login. |
| Host | Proxmox VE. |
| Recognizers | Tesseract (local, default), then a **local vision model** (Ollama), then the **Gemini API free tier** for detections that are still unsure. Other R7a recognizers are not built for now. |

### 4.0 Local vision model details

- **Engine:** [Ollama](https://ollama.com) inside the same container (`ollama.service`, listening on 127.0.0.1 only), CPU only. Default model `qwen3-vl:2b-instruct` (about 2 GB, the smallest that answers directly; the plain `qwen3-vl` tags "think" first and are much slower); any Ollama vision model can be chosen or downloaded on the Settings page.
- **When it runs:** for detections that Tesseract left as `needs_review` or `no_match` (switch on the Settings page, on by default once a model is installed), plus a manual "Ask local model" button. It runs **before** Gemini; Gemini is only asked if the detection is still unsure afterwards.
- **What it gets / returns:** the crop, downscaled to 768 px, EXIF stripped; the same structured answer as Gemini (`title`, `authors`, `publisher`, `isbn`, `language`, `confidence`), which goes through the normal catalog search and scoring.
- **Performance:** on a 4-core desktop CPU without GPU one photo takes tens of seconds. The jobs run in their own low-priority worker (`bookshelf-vision.service`, `bookshelf-worker --queue vision`), so uploads, lookups and Gemini are never held up. Ollama frees the model's memory 10 minutes after the last photo.
- **Install:** `install.sh` installs a pinned Ollama release and the default model when the container has at least 5.5 GB RAM (`BOOKSHELF_LOCAL_AI=auto`), or when `BOOKSHELF_LOCAL_AI=yes`. `create-container.sh` creates a 4-core, 6 GB, 24 GB-disk container for this by default (`LOCAL_AI=no` for the small one).

### 4.1 Gemini recognizer details

- **When it runs:** only for detections that Tesseract left as `needs_review` or `no_match`, plus a manual "Ask Gemini" button in the review queue. This keeps usage well inside the free daily limit.
- **What it gets:** the cropped spine/cover image (downscaled, ~1024 px longest side, EXIF stripped), never the full photo library.
- **What it returns:** structured JSON: `title`, `authors`, `publisher`, `isbn` (if visible), `language`, `confidence`. This then goes through the normal candidate search and scoring (R7 step 2.4–2.5); Gemini's answer is never saved as a book without the lookup.
- **Limits:** a configurable daily budget (default 20 requests/day, the lowest reported free limit) and requests-per-minute throttle in the worker. When the budget is used up, or on HTTP 429, jobs wait until the next day instead of failing.
- **Model:** configurable on the Settings page (default from `BOOKSHELF_GEMINI_MODEL`: the current free-tier Flash model).
- **Setup:** API key from Google AI Studio, entered on the Settings page (checked against Google when saved, stored in the database, only its last 4 characters are ever shown) or set as `BOOKSHELF_GEMINI_API_KEY` in `/etc/bookshelf/bookshelf.env`; a key from the Settings page wins. The daily limit is set there too. With no key, the recognizer is disabled and the app works as before.
- **Privacy:** on the free tier, Google may use submitted images to improve its products. The settings page says this next to the on/off switch.

## 5. Open questions

None at the moment.
