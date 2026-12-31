# JMY Textile OS

A local-first shop management system for JMY Textile. The application is designed to keep core shop operations available on the shop computer without an internet connection. Online hosting and multi-device synchronization are planned separately; they are not required for local operation.

## Current modules

- Dashboard and shop overview
- Product catalogue and inventory adjustments
- Point of sale, receipts and payment tracking
- Purchases and supplier management
- Customer directory, credit sales and customer payments
- Expenses, finance and business reports
- Activity audit trail and business backup/restore
- Stock and sales intelligence
- Offline rules-based shop assistant
- Persistent CCTV camera panel, dedicated CCTV page and local recordings

## Requirements

- Node.js 20.19+ or 22.12+
- Python 3.10+

## Run locally

Install frontend dependencies:

```bash
npm install
```

Start the local API in one terminal:

```bash
python3 server.py
```

Start the frontend in another terminal:

```bash
npm run dev -- --host 127.0.0.1
```

Open the Vite URL printed in the terminal (normally `http://localhost:5173`). The API uses `http://127.0.0.1:8787/api` by default.

## Local data and privacy

The SQLite database and CCTV recordings are stored outside this source directory by default, under `~/.local/share/jmy-textile`. Set `JMY_DATA_DIR` to use a different local data directory, and `JMY_PORT` to change the API port. Keep this directory private and back it up securely. Do not commit business databases, CCTV footage, JSON backups, environment files, or credentials to Git.

The CCTV camera requires browser permission. `localhost` is supported for local camera access. CCTV video files are stored separately from the JSON business backup.

## Build

```bash
npm run build
python3 -m py_compile server.py
```

## Project status

This is an actively developed local-first application. The assistant currently uses local business rules and is not a connected generative AI model. Cloud hosting, secure account access, and offline-to-online synchronization require additional implementation before a remote shop deployment.
