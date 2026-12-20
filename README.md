# ECOFORGE – WasteTrack
**Smart Industrial Waste Management & Monitoring System**

ECOFORGE – WasteTrack is a Streamlit and SQLite industrial waste tracking platform built for QR-code-based waste monitoring across jute mill production lines in Kolkata and Howrah, West Bengal.

## Main Workflow
`QR Scanning` -> `Waste Weighing` -> `Mobile Recording` -> `Data Storage (SQLite)` -> `Supervisor Review`

## 5 Application Sections
With a compact Home overview banner at the top of the interface and an optional **Guided Demonstration Mode** toggle in the sidebar for live walkthroughs (`QR Scan -> Waste Weighing -> Waste Recording -> Database Storage -> Supervisor Dashboard`):
1. **QR Code Scanner**: Decodes QR codes from camera capture or uploaded images using OpenCV (`cv2.QRCodeDetector`), provides downloadable sample QR PNGs and a bulk ZIP download (`ecoforge_sample_qr_codes.zip`) for Kolkata & Howrah jute mill points, and provides manual QR ID fallback.
2. **Waste Weighing**: 4-Colour Waste Segregation guide (`Green`, `Blue`, `Yellow`, `Red`) covering all 6 jute categories (`Jute Caddies`, `Short Jute Fibres`, `Broken Yarn`, `Gunny Cuttings`, `Dust and Fine Waste`, `Reusable Jute Waste`), actual weighing-scale entry in kilograms (`kg`), and recovery stream guidance. QR codes identify collection points only and never measure weight.
3. **Waste Recording**: Mobile-responsive submission form with collection date/time, department, production stage, storage destination, `Recovery Stream` (`Reusable`, `Recyclable`, `Non-Reusable`), `Collection Status` (`Collected`, `Pending Pickup`, `Needs Verification`), and **Photo Evidence** (upload PNG/JPG or camera capture). Includes the **Simulated Offline Mode** queue with duplicate-prevention sync.
4. **Waste Records**: Searchable, multi-filter SQLite record browser (`City`, `Department`, `Waste Category`, `Recovery Stream`, `Collection Status`, `Record Source`, `Date Range`), date/weight sorting, individual record detail inspector with attached photo viewer, and **Authorised Edit / Safe Archive (Delete) / Restore** with full **Record History** audit log (PIN configured via `ECOFORGE_SUPERVISOR_PIN`).
5. **Supervisor Dashboard**: **Total Waste Generated**, **Recycled Waste**, **Reusable Waste**, **Pending Waste Collection**, **Recycling Percentage**, **Department-wise Analytics** (`Fibre Preparation`, `Spinning`, `Weaving`, `Cutting`), **4-Colour Segregation Breakdown**, **Supervisor Alert System**, **Daily/Weekly/Monthly** Plotly trend charts, and downloadable **PDF & CSV** reports with reporting-period filtering.

## Data Accuracy & Demonstration Data Policy
- Every seeded mill name and preloaded measurement is clearly labelled `[Demo]` / `SAMPLE_DEMO`.
- Sample demonstration data is **never** presented as real factory measurements and can be toggled off in the Supervisor Dashboard or filtered out in Waste Records.
- QR codes only identify a collection point (`qr_id`, mill, city, department, production stage). All weights must come from an actual weighing scale reading.

## Operational Scope & Offline Resilience
### Simulated Offline Connectivity
- **Behaviour:** Toggling **Simulate Offline Mode** in the sidebar pauses direct writes to `waste_records` and stores submissions in `pending_sync_queue` in SQLite.
- **Sync & duplicate prevention:** Returning to **Online** mode enables **Sync Pending Records**, which inserts queued items into `waste_records` marked `OFFLINE_SYNCED` and skips duplicates via unique `client_tx_id` enforcement.
- **Clear distinction:** This is an in-app **simulated offline queue** inside Streamlit; genuine offline field operation would require a browser Service Worker / IndexedDB local store or native mobile SQLite cache because standard Streamlit sessions depend on an active WebSocket server connection.

### Operational Assumptions
- Each jute mill collection bin/station has a weather-resistant printed QR code registered in `collection_points`.
- A calibrated floor or platform weighing scale is located near each collection station, and the operator enters the observed weight manually.
- Supervisor record corrections validate against `ECOFORGE_SUPERVISOR_PIN` configured via Streamlit Secrets (`.streamlit/secrets.toml` locally or **App Settings → Secrets** on Streamlit Community Cloud) or OS environment variables. No PIN is hardcoded in source files.

### Included vs. Excluded Features
- **Included:** OpenCV QR image/camera decoding, sample QR code generation (PNG & ZIP download), manual fallback, 5 jute waste categories with colour coding, SQLite storage, search & filter, authorised audit corrections, simulated offline queue + deduplicated sync, Guided Demonstration Mode, Plotly charts, PDF & CSV daily/weekly/monthly export, Streamlit Community Cloud & Render config.
- **Excluded:** Bluetooth/RS-232 automated weighing scale hardware integration, production SSO/RBAC authentication server, native offline PWA IndexedDB caching, external ERP integration.

## Local Setup & Testing
```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
# Edit .streamlit/secrets.toml and set ECOFORGE_SUPERVISOR_PIN
pytest -v
streamlit run app.py
```

## Streamlit Community Cloud Deployment (From GitHub)
- **Entry Point:** `app.py`
- **Dependencies:** `requirements.txt` (uses `opencv-python-headless` so no system X11/OpenGL packages are required on Linux cloud containers).
- **Camera Permissions (HTTPS):** Streamlit Community Cloud serves apps over HTTPS automatically, enabling browser camera prompts for `st.camera_input` QR scanning on desktop and mobile devices.
- **Secrets Configuration:** In Streamlit Community Cloud **App Settings → Secrets**, add:
  ```toml
  ECOFORGE_SUPERVISOR_PIN = "your-chosen-pin"
  ```
- **SQLite Persistence Limitation on Streamlit Community Cloud:**
  - Streamlit Community Cloud runs apps in **ephemeral Linux containers** without persistent disk volumes.
  - Records saved to `data/wastetrack.db` remain stored while the container stays active, **but will reset** to the seeded `SAMPLE_DEMO` baseline whenever the app sleeps due to inactivity, reboots, or redeploys from GitHub.
  - Use **Download Detailed Waste Records CSV** in **5. Supervisor Dashboard** to back up live entries before restarts, or connect an external managed database (e.g., PostgreSQL) for permanent cloud persistence.

## Alternative Render Deployment & Persistent SQLite Storage
- **Start Command:** `streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`
- **Database Configuration:** Configured via `ECOFORGE_DB_PATH` in [`render.yaml`](render.yaml) pointing to `/var/data/wastetrack.db` on a mounted Render persistent disk (`1 GB`), with `ECOFORGE_SUPERVISOR_PIN` configured as a secret environment variable (`sync: false`).
- **Important Render Storage Note:** Render free-tier web services without a persistent disk use an ephemeral filesystem where SQLite files reset on restarts/redeploys. Always attach a persistent disk (as configured in `render.yaml`) or point `ECOFORGE_DB_PATH` to persistent storage if deploying for ongoing record retention.
