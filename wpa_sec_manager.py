import os
import csv
import io
import shutil
import logging
import subprocess
import urllib.parse
from datetime import datetime
from flask import render_template_string, redirect, Response, send_from_directory
import pwnagotchi.plugins as plugins


def format_bssid(raw_mac):
    """Converts raw 12-char MAC (aabbccddeeff) into colon-separated AA:BB:CC:DD:EE:FF."""
    clean = raw_mac.strip().replace(":", "").replace("-", "").upper()
    if len(clean) == 12:
        return ":".join(clean[i:i + 2] for i in range(0, 12, 2))
    return raw_mac.strip()


def build_wigle_url(formatted_bssid):
    """Builds a direct WiGLE search URL using the netid (BSSID) parameter."""
    if len(formatted_bssid) == 17:
        encoded_mac = urllib.parse.quote(formatted_bssid)
        base = "https://wigle.net"
        return f"{base}/search?netid={encoded_mac}"
    return ""


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WPA-Sec Potfile Manager</title>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: #121212;
            color: #e0e0e0;
            margin: 0;
            padding: 20px;
        }
        .container {
            max-width: 1100px;
            margin: 0 auto;
        }
        h1 {
            color: #00e676;
            margin-bottom: 5px;
        }
        .subtitle {
            color: #9e9e9e;
            font-size: 0.9em;
            margin-bottom: 20px;
            line-height: 1.5;
        }
        .toolbar {
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            margin-bottom: 20px;
            align-items: center;
        }
        input[type="text"] {
            flex: 1;
            min-width: 220px;
            padding: 10px;
            border-radius: 5px;
            border: 1px solid #333;
            background-color: #1e1e1e;
            color: #fff;
            font-size: 1em;
        }
        .btn {
            padding: 10px 15px;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-weight: bold;
            text-decoration: none;
            font-size: 0.9em;
            display: inline-block;
        }
        .btn-dedup {
            background-color: #ff9100;
            color: #000;
        }
        .btn-dedup:hover {
            background-color: #ffab40;
        }
        .btn-sync {
            background-color: #00bcd4;
            color: #000;
        }
        .btn-sync:hover {
            background-color: #26c6da;
        }
        .btn-csv {
            background-color: #2979ff;
            color: #fff;
        }
        .btn-csv:hover {
            background-color: #448aff;
        }
        .btn-qr {
            background-color: #00e676;
            color: #000;
            padding: 6px 10px;
            font-size: 0.85em;
        }
        .btn-qr:hover {
            background-color: #69f0ae;
        }
        .btn-wigle {
            background-color: #7c4dff;
            color: #fff;
            padding: 6px 10px;
            font-size: 0.85em;
        }
        .btn-wigle:hover {
            background-color: #b388ff;
            color: #000;
        }
        .alert {
            background-color: #1b5e20;
            color: #a5d6a7;
            padding: 10px 15px;
            border-radius: 5px;
            margin-bottom: 15px;
        }
        table {
            width: 100%;
            border-collapse: collapse;
            background-color: #1e1e1e;
            border-radius: 8px;
            overflow: hidden;
        }
        th, td {
            padding: 12px 15px;
            text-align: left;
            border-bottom: 1px solid #2c2c2c;
        }
        th {
            background-color: #252525;
            color: #00e676;
            font-weight: 600;
        }
        tr:hover {
            background-color: #2a2a2a;
        }
        code {
            background-color: #2c2c2c;
            padding: 2px 6px;
            border-radius: 4px;
            font-family: monospace;
            color: #80cbc4;
        }
        .qr-modal {
            display: none;
            position: fixed;
            z-index: 1000;
            left: 0;
            top: 0;
            width: 100%;
            height: 100%;
            background-color: rgba(0, 0, 0, 0.8);
            justify-content: center;
            align-items: center;
        }
        .qr-modal-content {
            background-color: #1e1e1e;
            padding: 25px;
            border-radius: 10px;
            text-align: center;
            max-width: 320px;
        }
        .qr-modal-content img {
            max-width: 250px;
            margin: 15px 0;
            border: 8px solid #fff;
            border-radius: 4px;
        }
    </style>
</head>
<body>
<div class="container">
    <h1>WPA-Sec Potfile Manager</h1>
    <div class="subtitle">
        Total Networks: <span id="entryCount">{{ entries|length }}</span><br>
        Source (Read-Only): <code>{{ source_path }}</code> | Working Copy: <code>{{ managed_path }}</code>
    </div>

    {% if message %}
    <div class="alert">{{ message }}</div>
    {% endif %}

    <div class="toolbar">
        <input type="text" id="searchInput" onkeyup="filterTable()" placeholder="Search by SSID or BSSID...">
        <form method="POST" action="/plugins/wpa_sec_manager/sync" style="margin:0;">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}"/>
            <button type="submit" class="btn btn-sync">Sync New Entries</button>
        </form>
        <form method="POST" action="/plugins/wpa_sec_manager/deduplicate" style="margin:0;">
            <input type="hidden" name="csrf_token" value="{{ csrf_token() }}"/>
            <button type="submit" class="btn btn-dedup" onclick="return confirm('Backup working copy and remove duplicate SSIDs?');">Remove Duplicate SSIDs</button>
        </form>
        <a href="/plugins/wpa_sec_manager/export_csv" class="btn btn-csv">Export CSV</a>
    </div>

    <table id="potfileTable">
        <thead>
            <tr>
                <th>SSID</th>
                <th>BSSID</th>
                <th>Password</th>
                <th>WiGLE</th>
                <th>QR Code</th>
            </tr>
        </thead>
        <tbody>
            {% for entry in entries %}
            <tr>
                <td><strong>{{ entry.ssid }}</strong></td>
                <td><code>{{ entry.bssid }}</code></td>
                <td><code>{{ entry.password }}</code></td>
                <td>
                    {% if entry.wigle_url %}
                    <a href="{{ entry.wigle_url }}" target="_blank" rel="noopener noreferrer" class="btn btn-wigle">Map</a>
                    {% else %}
                    <span style="color:#666;">N/A</span>
                    {% endif %}
                </td>
                <td>
                    <button class="btn btn-qr" data-ssid="{{ entry.ssid }}" data-password="{{ entry.password }}" onclick="showQR(this)">QR</button>
                </td>
            </tr>
            {% endfor %}
        </tbody>
    </table>
</div>

<div id="qrModal" class="qr-modal" onclick="closeQR()">
    <div class="qr-modal-content" onclick="event.stopPropagation()">
        <h3 id="qrTitle" style="margin-top:0; color:#00e676;"></h3>
        <img id="qrImage" src="" alt="Wi-Fi QR Code">
        <br>
        <button class="btn btn-csv" onclick="closeQR()">Close</button>
    </div>
</div>

<script>
function filterTable() {
    const input = document.getElementById("searchInput").value.toLowerCase();
    const rows = document.querySelectorAll("#potfileTable tbody tr");
    let visible = 0;

    rows.forEach(row => {
        const ssid = row.cells[0].textContent.toLowerCase();
        const bssid = row.cells[1].textContent.toLowerCase();
        if (ssid.includes(input) || bssid.includes(input)) {
            row.style.display = "";
            visible++;
        } else {
            row.style.display = "none";
        }
    });
    document.getElementById("entryCount").textContent = visible;
}

function showQR(btn) {
    const ssid = btn.getAttribute("data-ssid");
    const password = btn.getAttribute("data-password");
    const url = `/plugins/wpa_sec_manager/qr?ssid=${encodeURIComponent(ssid)}&password=${encodeURIComponent(password)}`;
    document.getElementById("qrTitle").textContent = ssid;
    document.getElementById("qrImage").src = url;
    document.getElementById("qrModal").style.display = "flex";
}

function closeQR() {
    document.getElementById("qrModal").style.display = "none";
}
</script>
</body>
</html>
"""
class WpaSecManager(plugins.Plugin):
    __author__ = '666'
    __version__ = '1.3.0'
    __license__ = 'GPL3'
    __description__ = 'Manage a safe working copy of wpa-sec.cracked.potfile with search, exact-SSID deduplication, CSV export, QR codes, and WiGLE links.'

    def __init__(self):
        self.source_path = '/etc/pwnagotchi/handshakes/wpa-sec.cracked.potfile'
        self.managed_path = '/etc/pwnagotchi/handshakes/wpa-sec.managed.potfile'
        self.qr_dir = '/etc/pwnagotchi/handshakes/qrcodes'

    def on_loaded(self):
        if 'potfile_path' in self.options:
            self.source_path = self.options['potfile_path']
        if 'managed_path' in self.options:
            self.managed_path = self.options['managed_path']
        if 'qr_dir' in self.options:
            self.qr_dir = self.options['qr_dir']

        os.makedirs(self.qr_dir, exist_ok=True)
        self._ensure_managed_potfile()
        logging.info("[wpa_sec_manager] Loaded. Source: %s | Working copy: %s", self.source_path, self.managed_path)

    def _ensure_managed_potfile(self):
        """Creates the working copy from source_path if it does not exist yet."""
        if not os.path.exists(self.managed_path) and os.path.exists(self.source_path):
            os.makedirs(os.path.dirname(self.managed_path), exist_ok=True)
            shutil.copy2(self.source_path, self.managed_path)
            logging.info("[wpa_sec_manager] Created working copy at %s", self.managed_path)

    def _sync_from_source(self):
        """Appends any new lines from source_path into managed_path without touching source_path."""
        self._ensure_managed_potfile()
        if not os.path.exists(self.source_path):
            return 0

        existing_lines = set()
        if os.path.exists(self.managed_path):
            with open(self.managed_path, 'r', encoding='utf-8', errors='replace') as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if line:
                        existing_lines.add(line)

        new_lines = []
        with open(self.source_path, 'r', encoding='utf-8', errors='replace') as f:
            for raw_line in f:
                line = raw_line.strip()
                if line and line not in existing_lines:
                    new_lines.append(line)
                    existing_lines.add(line)

        if new_lines:
            with open(self.managed_path, 'a', encoding='utf-8') as f:
                for line in new_lines:
                    f.write(line + '\n')

        return len(new_lines)

    def _parse_potfile(self):
        self._ensure_managed_potfile()
        entries = []
        if not os.path.exists(self.managed_path):
            return entries

        with open(self.managed_path, 'r', encoding='utf-8', errors='replace') as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line:
                    continue
                parts = line.split(':', 3)
                if len(parts) == 4:
                    raw_bssid, station_mac, ssid, password = parts
                    formatted_bssid = format_bssid(raw_bssid)
                    entries.append({
                        'raw_line': line,
                        'raw_bssid': raw_bssid,
                        'bssid': formatted_bssid,
                        'station_mac': station_mac,
                        'ssid': ssid,
                        'password': password,
                        'wigle_url': build_wigle_url(formatted_bssid)
                    })
        entries.sort(key=lambda x: x['ssid'].lower())
        return entries

    def on_webhook(self, path, request):
        route = (path or "").strip("/")

        # 1. Sync New Entries Route (/plugins/wpa_sec_manager/sync)
        if route == "sync" and request.method == "POST":
            added_count = self._sync_from_source()
            msg = f"Synced {added_count} new entr{'y' if added_count == 1 else 'ies'} from original potfile."
            return redirect("/plugins/wpa_sec_manager?msg=" + urllib.parse.quote(msg))

        # 2. Deduplicate Route (/plugins/wpa_sec_manager/deduplicate)
        elif route == "deduplicate" and request.method == "POST":
            self._ensure_managed_potfile()
            if not os.path.exists(self.managed_path):
                return redirect("/plugins/wpa_sec_manager?msg=" + urllib.parse.quote("Working potfile not found."))

            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            backup_path = f"{self.managed_path}.{timestamp}.bak"
            shutil.copy2(self.managed_path, backup_path)

            seen_ssids = set()
            unique_lines = []
            removed_count = 0

            with open(self.managed_path, 'r', encoding='utf-8', errors='replace') as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line:
                        continue
                    parts = line.split(':', 3)
                    if len(parts) == 4:
                        ssid = parts[2]
                        if ssid not in seen_ssids:
                            seen_ssids.add(ssid)
                            unique_lines.append(line)
                        else:
                            removed_count += 1
                    else:
                        unique_lines.append(line)

            with open(self.managed_path, 'w', encoding='utf-8') as f:
                for line in unique_lines:
                    f.write(line + '\n')

            msg = f"Removed {removed_count} duplicate SSID(s) from working copy. Backup saved to {os.path.basename(backup_path)}."
            return redirect("/plugins/wpa_sec_manager?msg=" + urllib.parse.quote(msg))

        # 3. Export CSV Route (/plugins/wpa_sec_manager/export_csv)
        elif route == "export_csv" and request.method == "GET":
            entries = self._parse_potfile()
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(['SSID', 'BSSID', 'Password', 'WiGLE_URL'])

            for entry in entries:
                writer.writerow([
                    entry['ssid'],
                    entry['bssid'],
                    entry['password'],
                    entry['wigle_url']
                ])

            return Response(
                output.getvalue(),
                mimetype='text/csv',
                headers={'Content-Disposition': 'attachment; filename=wpa_sec_cracked.csv'}
            )

        # 4. QR Code Route (/plugins/wpa_sec_manager/qr)
        elif route == "qr" and request.method == "GET":
            ssid = request.args.get('ssid', '')
            password = request.args.get('password', '')

            safe_name = "".join(c if c.isalnum() or c in ('-', '_') else '_' for c in ssid)
            filename = f"{safe_name}.png"
            filepath = os.path.join(self.qr_dir, filename)

            esc_ssid = ssid.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace(':', '\\:')
            esc_pass = password.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace(':', '\\:')
            wifi_payload = f"WIFI:T:WPA;S:{esc_ssid};P:{esc_pass};;"

            try:
                subprocess.run(
                    ['qrencode', '-o', filepath, '-s', '6', wifi_payload],
                    check=True
                )
                return send_from_directory(self.qr_dir, filename, mimetype='image/png')
            except Exception as e:
                logging.error("[wpa_sec_manager] QR generation failed: %s", e)
                return f"QR generation failed: {e}", 500

        # 5. Default Index Route (/plugins/wpa_sec_manager)
        msg = request.args.get('msg', '')
        entries = self._parse_potfile()
        return render_template_string(
            HTML_TEMPLATE,
            entries=entries,
            source_path=self.source_path,
            managed_path=self.managed_path,
            message=msg
        )
