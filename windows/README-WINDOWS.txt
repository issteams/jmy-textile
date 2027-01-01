JMY TEXTILE OS — WINDOWS QUICK START

1. Install Python 3.10 or newer (64-bit) from https://www.python.org/downloads/windows/.
   During installation, enable the Python launcher (py.exe) or add Python to PATH.
2. Double-click Start-JMY-Textile.bat.
3. Your browser opens http://127.0.0.1:8787. Internet is not required for normal shop work.
4. To stop the local service, double-click Stop-JMY-Textile.bat.

Local database and CCTV recordings are stored in:
%LOCALAPPDATA%\JMYTextile

Do not delete this folder when uninstalling if you need the shop's records or CCTV footage.
The application uses Python's standard library and SQLite; Node.js is only needed by developers
when rebuilding the frontend, not by shop staff using this packaged application.
