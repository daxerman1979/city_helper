"""Lokalni server za cene-goriva.html.

Servira fajlove iz ovog foldera i dodaje /api/lokacija, koji cita lokaciju
iz Windowsa (Wi-Fi pozicioniranje). Tako dugme za lokaciju radi i u
pregledacima koji ne daju navigator.geolocation.
"""
import json
import subprocess
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

PS_SCRIPT = r"""
Add-Type -AssemblyName System.Device
$w = New-Object System.Device.Location.GeoCoordinateWatcher('High')
$w.Start()
$t = 0
while ($t -lt 150) {
  $c = $w.Position.Location
  if ($w.Permission -eq 'Denied') { break }
  if ($c -and -not $c.IsUnknown) { break }
  Start-Sleep -Milliseconds 100; $t++
}
$c = $w.Position.Location
$o = if ($c -and -not $c.IsUnknown) {
  @{ ok = $true; lat = $c.Latitude; lon = $c.Longitude; acc = $c.HorizontalAccuracy }
} else {
  @{ ok = $false; reason = "$($w.Permission)/$($w.Status)" }
}
$w.Stop()
$o | ConvertTo-Json -Compress
"""


def windows_location():
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_SCRIPT],
            capture_output=True, text=True, timeout=25,
        ).stdout.strip()
        return json.loads(out.splitlines()[-1])
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "reason": str(e)}


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] == "/api/lokacija":
            body = json.dumps(windows_location()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
