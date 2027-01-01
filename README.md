# JMY Textile OS

A local-first shop management system for JMY Textile. The application is designed to keep core shop operations available on the shop computer without an internet connection. A protected read-only web view can display the same authenticated cloud workspace. The desktop application remains offline-first and is the place where shop changes are entered.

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

This is a local-first application with an authenticated shared cloud workspace. The hosted web view is read-only; shop changes are entered on a desktop computer and published with Sync Now. The assistant currently uses local business rules and is not a connected generative AI model. Local changes are queued in SQLite and synchronized with record-level version checks. The cloud is the shared exchange point; each computer keeps its local database so the shop remains usable offline.


## Windows installation

The packaged Windows application runs its Python/SQLite service locally and serves the built frontend from the same local address. Shop staff do not need Node.js or an internet connection for normal use. Python 3.10+ is currently a prerequisite; CCTV uses the browser camera permission on localhost. The installer includes both `server.py` and `sync_engine.py`.

For a prepared Windows package, run `windows\Start-JMY-Textile.bat`. The database and CCTV files are stored in `%LOCALAPPDATA%\JMYTextile`, separately from the installation directory. Use `windows\Stop-JMY-Textile.bat` to stop the local service.

To build the Windows installer on a Windows developer machine, install Node.js 20.19+ or 22.12+ and Inno Setup 6, then run `powershell -ExecutionPolicy Bypass -File windows\build-installer.ps1`. The installer output is written to `release\JMY-Textile-OS-Setup-Windows-x64.exe`. Uninstalling the application does not intentionally remove the local business-data folder.


## Local and cloud synchronization

The desktop database remains local and writable while offline. Once a user signs in to the JMY Textile cloud workspace, the Sync Now control pushes pending local records and pulls changes from other connected computers. Background synchronization runs while the app is open and online. Records use stable cross-device IDs and server revisions; simultaneous edits are surfaced for an explicit local-versus-cloud choice rather than silently overwritten.

The first connected computer should perform the initial sync after the workspace owner claims it. That first sync uploads the current local business records to the shared workspace. Other computers should then sign in and sync to download the same workspace. Do not initialize multiple populated computers as independent first devices. CCTV video files remain on the computer that recorded them and are not uploaded by business-data sync. The hosted web view can be refreshed to see the latest synchronized records. Workspace owners can invite viewer accounts; viewers cannot publish changes.
