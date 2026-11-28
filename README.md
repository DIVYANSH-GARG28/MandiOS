# MandiFlow OS — Speak Naturally. Execute Reliably.
### Voice-First Sales Order & Accounting Execution for Indian Wholesalers

MandiFlow OS is a mobile-first, voice-native wholesale order execution system engineered for the high-velocity electrical and decorative lighting markets of **Delhi NCR** (Bhagirath Palace, Bawana Industrial Area, and Noida). 

It converts everyday fast Hinglish spoken counter instructions into verified sales orders, stock reservations, credit limit checks, and Tally Prime XML accounting synchronization.

Designed so a first-time operator with limited smartphone experience and no accounting training can execute orders without friction.

---

## 📸 Visual Walkthrough & Screenshots

### 1. Mobile-First Operator Home
*A clean, zero-jargon mobile interface with 3 primary touch actions (min 48px touch targets) and instant language switching between Hinglish, Hindi (हिंदी), and English:*

![Operator Home Screen](screenshots/01_operator_home.png)

---

### 2. Voice Order Workspace (Microphone & Wispr Flow Dictation)
*Integrated voice terminal featuring big microphone controls, audio wave animations, editable transcripts, and dedicated Wispr Flow dictation focus mode:*

![Voice Workspace Terminal](screenshots/02_voice_workspace.png)

---

### 3. Entity Extraction & Real-Time Wholesale Validations
*Deterministic entity extraction, available physical stock calculation (`Available = On-Hand − Reserved − Damaged − Blocked`), and customer credit exposure verification:*

![Voice Extraction & Validation Passed](screenshots/03_voice_validation_passed.png)

---

### 4. Physical Confirmation & Atomic Order Execution
*Speech alone never executes financial transactions. An explicit click on "Confirm Order" atomically reserves stock, generates the Sales Order, and enqueues Tally XML sync:*

![Order Created Successfully](screenshots/04_order_created_success.png)

---

### 5. Sales Orders Register ("Mere Orders")
*Complete sales orders register with pack-sized carton calculations, credit badges, and Tally synchronization statuses:*

![Sales Orders Register](screenshots/05_sales_orders_register.png)

---

### 6. Stock Dekho (Fast Physical Stock Inspection)
*Super simple mobile screen for counter operators and warehouse workers to check live stock across Bawana, Bhagirath Palace, and Noida with one-tap order creation:*

![Stock Dekho Screen](screenshots/06_stock_dekho.png)

---

## 📱 Mobile-First Operator Experience

A counter operator or warehouse worker is welcomed by **three primary touch actions**:

1. **Naya Order / New Order**: Tap microphone or dictate via Wispr Flow / keyboard to create an order.
2. **Stock Dekho / Check Stock**: Check real-time physical availability across godowns with simple non-jargon breakdowns (On-Hand, Reserved, Damaged, Blocked).
3. **Mere Orders / My Orders**: View today's sales orders, live fulfillment statuses, and tally synchronization states.

### Multilingual Support (Language Switcher)
- **Hinglish**: Everyday Roman-script spoken Hindi/English (e.g., *"Sharma Traders ke liye 50 Philips 18 watt cool white panel ka order banao"*).
- **हिंदी (Hindi)**: Clean Devanagari script labels and speech output.
- **English**: Standard B2B terminology.

### Non-Jargon Vocabulary
To prevent confusion among operators, financial and technical jargon is replaced with familiar terms:
- `Product` instead of SKU
- `Customer / Dealer` instead of Debtor Ledger
- `Quantity (Pieces/Cartons)` instead of Billed Units
- `Godown` instead of Fulfillment Node
- `Total Amount (₹)` instead of Persisted Monetary Debit
- `Malik Ki Permission` instead of Credit Limit Override
- `Sales Order` instead of Tax Invoice

---

## 🎙️ Voice Architecture & 3 Input Methods

All input methods feed the same deterministic backend processing pipeline:

1. **Wispr Flow Dictation**: Dedicated focusable command field. Users dictating with Wispr Flow simply select **Hinglish** mode in their Wispr Flow desktop/mobile app and dictate directly into the active field.
2. **Browser Microphone (Web Speech API)**: HTML5 `SpeechRecognition` (`hi-IN` / `en-IN`) with visual waveform bars and live editable interim transcripts.
3. **Manual Typing**: Always accessible with predictive keyword and number parsing.

### Regional Numbering & Dialect Normalization
- Hindi / Delhi NCR numbers: *"ek"* (1), *"do"* (2), *"pandrah"* (15), *"bees"* (20), *"pachaas"* (50), *"sau"* (100), *"dedh sau"* (150), *"paune do sau"* (175), *"dhai sau"* (250), *"hazaar"* (1000).
- Automatic SKU carton math: *"do carton"* automatically converts to $2 \times \text{pack size}$ using the product's catalog pack size.
- Corrections: *"50 nahi, 15 pieces"* automatically updates the draft quantity without restarting.

---

## 🛡️ Financial Reliability & Business Safety

- **Speech Alone Never Executes Financial Transactions**: A spoken *"Haan, confirm karo"* moves to review mode, but commits require an explicit, authenticated click on the physical **Confirm Order** button.
- **Strict Wholesale Inventory Formula**:
  $$\text{Available Stock} = \text{On-Hand} - \text{Reserved} - \text{Damaged} - \text{Blocked}$$
- **Automated Credit Limit Breach Controls**:
  If $\text{Current Outstanding} + \text{Order Amount} > \text{Credit Limit}$, the order is placed on hold (`PENDING_APPROVAL`), prompting:
  *"Credit limit breach: ₹70,000 outstanding plus ₹14,160 against ₹75,000 limit requires owner approval."*
- **Version-Bound Approvals**: Approvals are cryptographically bound to the exact order version. Any modification to the cart invalidates previous authorization.
- **SQLite WAL Mode & Concurrency**: SQLite runs with `PRAGMA journal_mode=WAL`, `synchronous=NORMAL`, and transactional row locking to handle concurrent counter requests safely.

---

## 📁 No Fake Business Data: CSV Onboarding

MandiFlow OS starts with zero fabricated sales figures or fake customer records. Wholesalers onboard their own genuine data or explore the optional pre-packaged Delhi NCR benchmark dataset:

### Downloadable CSV Templates Provided
1. **Products Template (`products_template.csv`)**: `sku, brand, category, model_name, wattage, color_cct, pack_size, base_price, gst_rate, reorder_level, aliases`.
2. **Customers Template (`customers_template.csv`)**: `code, name, phone, gstin, city, state, credit_limit, outstanding_balance, tier, payment_terms, alias_names`.
3. **Inventory Template (`inventory_template.csv`)**: `product_sku, warehouse_code, on_hand, damaged, blocked`.

The **CSV Setup & Onboarding Wizard** includes drag-and-drop file upload, row-by-row error reporting, duplicate detection, and instant database reset options.

---

## 👥 Demo User Accounts

| Role | Username | Auth PIN | Default Responsibilities |
|---|---|---|---|
| **Counter Operator** | `operator` | `1234` | Rapid counter sales, voice order drafting, stock lookups |
| **Business Owner** | `owner` | `9999` | Credit limit exception approvals, CSV imports, godown overrides |
| **Senior Accountant** | `accountant` | `5678` | Tally XML queue auditing, retry inspection, reconciliation |

---

## 🏛️ Working Functional Screens (8 Screens)

1. **Dashboard**: Responsive operator & executive overview with quick touch actions, live KPI cards, Recharts godown chart, low-stock alerts, recent orders, and live audit trail.
2. **Voice Workspace**: Dictation hub, Wispr Flow focus mode, editable transcript, entity cards, interactive clarification buttons, stock/credit validation badges, partial/alt-godown actions, and physical confirm controls.
3. **Orders**: Sales orders register with status filters, carton details, captured voice transcripts, order cancellation, and full immutable audit history.
4. **Inventory**: 100 lighting SKUs across Bawana, Bhagirath Palace, and Noida with responsive mobile cards + desktop table, `Available = On-Hand − Reserved − Damaged − Blocked` breakdown, stock adjustment, and one-tap *"Order Banao"*.
5. **Customers**: 20 verified Delhi NCR dealers with credit limits, current outstanding balances, and credit utilization bars.
6. **Approvals**: Owner-only authorization terminal with breach amount highlights and PIN authentication (`9999`).
7. **Tally Sync (Simulated)**: Durable XML export queue, full XML envelope inspection, retry mechanisms, simulated failure toggle, and reconciliation analytics.
8. **Settings**: Active godowns, role PIN login & session verification, Web Speech API diagnostics, and CSV setup/import/reset.

---

## 🚀 Startup & Local Execution

### Windows One-Click Startup
Double-click `start_all.bat` or run in PowerShell:
```powershell
.\start_all.ps1
```

### Manual Commands

#### 1. Backend API (FastAPI)
```bash
cd backend
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Swagger API Documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

#### 2. Frontend (React + Vite + Tailwind)
```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```
Application URL: [http://127.0.0.1:5173](http://127.0.0.1:5173)

---

## 🧪 Automated Test Suite

Run the full pytest suite:
```bash
cd backend
.venv/bin/pytest -v   # Windows: .venv\Scripts\pytest -v
```
**Results**: 21 passed tests covering:
- SQLite WAL mode & foreign keys pragma verification
- CSV templates download & parsing validation
- Indian numbering (*"pachaas"*, *"dedh sau"*, *"dhai sau"*)
- Carton math using catalog pack sizes
- Speech correction (*"50 nahi, 15 pieces"*) & voice/text clarification (*"Cool White"*)
- Ambiguous customer matching, missing quantity prompt, unknown SKU & background noise handling
- Insufficient inventory handling, stock bypass prevention & alternative godowns
- Credit limit breach detection, owner PIN approval/rejection & stock release
- Idempotency, order cancellation, session token verification & expiry
- Tally XML schema generation & queue simulation
- End-to-end sales order execution
