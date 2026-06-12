Deploy Guide

Folder structure:
  python-3.10.11-amd64.exe  <-- Download from python.org, put here
  wheels/                    <-- Python packages (offline, already included)
  app/                       <-- Application code
  downloads/                 <-- Download output directory
  requirements.txt           <-- Package list
  ????.bat               <-- Double-click to install
  ????.bat               <-- Double-click to start

Deploy Steps:
  1. Download python-3.10.11-amd64.exe from python.org, put in this folder
  2. Double-click python-3.10.11-amd64.exe to install Python
     (CHECK "Add Python to PATH" during install!)
  3. Double-click ????.bat to install packages (offline, no internet needed)
  4. Double-click ????.bat to start the service
  5. Open http://localhost:8000 in browser

Firewall (for LAN access):
  netsh advfirewall firewall add rule name="LogAssistant" dir=in action=allow protocol=TCP localport=8000

Windows Service (auto-start on boot):
  Download NSSM from https://nssm.cc/download
  nssm install LogAssistant "python.exe" "-m uvicorn app.main:app --host 0.0.0.0 --port 8000"
  nssm set LogAssistant AppDirectory "THIS_FOLDER_PATH"
  nssm start LogAssistant
