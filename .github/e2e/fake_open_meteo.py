"""A fake Open-Meteo for the UI test in CI: the real one must not be called (P3).

    python3 fake_open_meteo.py [PORT]      # default port 8099; runs until it is stopped

Every GET answers a valid 7-day forecast that starts today in Israel (UTC+2), shaped like
Open-Meteo's daily answer, so weather-service accepts it. Standard library only, like the audit gate.
"""

import json
import sys
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ISRAEL_OFFSET_SECONDS = 2 * 3600
ET0_MM = [3.1, 2.8, 2.6, 2.5, 2.1, 2.3, 2.6]
RAIN_MM = [0.0, 4.2, 0.0, 0.0, 0.0, 1.5, 0.0]


def forecast_body() -> dict:
    """Seven days from the local today, computed on every request so it is right after midnight too."""
    today = (datetime.now(UTC) + timedelta(seconds=ISRAEL_OFFSET_SECONDS)).date()
    return {
        "utc_offset_seconds": ISRAEL_OFFSET_SECONDS,
        "daily_units": {"time": "iso8601", "et0_fao_evapotranspiration": "mm", "precipitation_sum": "mm"},
        "daily": {
            "time": [(today + timedelta(days=i)).isoformat() for i in range(7)],
            "et0_fao_evapotranspiration": ET0_MM,
            "precipitation_sum": RAIN_MM,
        },
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(forecast_body()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8099
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Fake Open-Meteo on http://127.0.0.1:{port}/v1/forecast", flush=True)
    server.serve_forever()
