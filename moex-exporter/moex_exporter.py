#!/usr/bin/env python3
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.request import urlopen
import json
import time
import threading


class MoexExporter:
    def __init__(self):
        self.url = "https://iss.moex.com/iss/engines/stock/markets/index/boards/SNDX/securities.json"
        self.params = {
            "iss.meta": "off",
            "iss.only": "securities,marketdata",
            "securities": "IMOEX,IMOEX2,MOEXBMI",
            "iss.json": "extended",
        }
        self.cache = {}
        self.cache_time = 0
        self.cache_ttl = 30  # seconds

    def fetch_data(self):
        try:
            params_str = "&".join(f"{k}={v}" for k, v in self.params.items())
            full_url = f"{self.url}?{params_str}"
            with urlopen(full_url) as response:
                data = json.load(response)

            # Обработка данных
            if len(data) < 2:
                print("Unexpected response structure from MOEX ISS")
                return False

            securities = {s['SECID']: s for s in data[1]['securities']}
            marketdata = {m['SECID']: m for m in data[1]['marketdata']}

            self.cache = {
                'securities': securities,
                'marketdata': marketdata,
                'timestamp': time.time(),
            }
            return True
        except Exception as e:
            print(f"Error fetching data: {e}")
            return False

    def get_metrics(self):
        # Обновляем кэш если нужно
        if time.time() - self.cache_time > self.cache_ttl:
            if self.fetch_data():
                self.cache_time = time.time()

        metrics = []
        current_time = int(time.time() * 1000)

        for secid, data in self.cache.get('marketdata', {}).items():
            base_labels = f'{{secid="{secid}", boardid="{data.get("BOARDID", "")}", currency="{data.get("CURRENCYID", "")}"}}'

            metrics.append(f"moex_lastvalue{base_labels} {data.get('LASTVALUE', 0)} {current_time}")
            metrics.append(f"moex_openvalue{base_labels} {data.get('OPENVALUE', 0)} {current_time}")
            metrics.append(f"moex_currentvalue{base_labels} {data.get('CURRENTVALUE', 0)} {current_time}")
            metrics.append(f"moex_change{base_labels} {data.get('LASTCHANGE', 0)} {current_time}")
            metrics.append(f"moex_change_percent{base_labels} {data.get('LASTCHANGEPRC', 0)} {current_time}")

            metrics.append(f"moex_high{base_labels} {data.get('HIGH', 0)} {current_time}")
            metrics.append(f"moex_low{base_labels} {data.get('LOW', 0)} {current_time}")
            metrics.append(f"moex_volumetoday{base_labels} {data.get('VALTODAY', 0)} {current_time}")

        return "\n".join(metrics)


class ExporterHTTPHandler(BaseHTTPRequestHandler):
    def __init__(self, exporter, *args, **kwargs):
        self.exporter = exporter
        super().__init__(*args, **kwargs)

    def do_GET(self):
        if self.path == '/metrics':
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; version=0.0.4')
            self.end_headers()
            self.wfile.write(self.exporter.get_metrics().encode())
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'Not Found')


def run_server():
    exporter = MoexExporter()

    # Первоначальное заполнение кэша
    exporter.fetch_data()

    handler = lambda *args: ExporterHTTPHandler(exporter, *args)
    server = HTTPServer(('0.0.0.0', 8000), handler)

    print("Exporter running on http://0.0.0.0:8000/metrics")
    server.serve_forever()


if __name__ == '__main__':
    run_server()
