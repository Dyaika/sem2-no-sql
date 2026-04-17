#!/usr/bin/env python3
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import time
import urllib.request
import re

class CbrExporter:
    def __init__(self):
        self.url = "https://www.cbr-xml-daily.ru/daily_json.js"
        self.cache = {}
        self.cache_time = 0
        self.cache_ttl = 300  # 5 минут

    def fetch_data(self):
        try:
            with urllib.request.urlopen(self.url) as response:
                data = json.load(response)
            self.cache = data
            self.cache_time = time.time()
            print(f"CBR: Data fetched successfully. {len(self.cache.get('Valute', {}))} currencies")
            return True
        except Exception as e:
            print(f"CBR: Error fetching data: {e}")
            return False

    def safe_float(self, value):
        """Безопасное преобразование в float"""
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            # Удаляем пробелы и заменяем запятую на точку
            cleaned = re.sub(r'[^\d.,]', '', str(value)).replace(',', '.')
            try:
                return float(cleaned)
            except ValueError:
                return 0.0
        return 0.0

    def get_metrics(self):
        if time.time() - self.cache_time > self.cache_ttl:
            self.fetch_data()

        metrics = []
        current_time = int(time.time() * 1000)
        valute = self.cache.get('Valute', {})

        # Собираем метрики для ВСЕХ валют
        for charcode, currency in valute.items():
            # Пропускаем RUB если есть
            if charcode == 'RUB':
                continue

            # Основной курс
            value = self.safe_float(currency.get('Value', 0))
            nominal = float(currency.get('Nominal', 1))
            rate_per_ruble = value / nominal  # Нормализуем к 1 RUB

            name = str(currency.get('Name', charcode)).encode('utf-8').decode('utf-8')
            labels = (
                f'{{currency="{charcode}", name="{name}", '
                f'nominal="{nominal}", id="{currency.get("ID", "")}"}}'
            )
            metrics.append(f'cbr_rate{labels} {rate_per_ruble} {current_time}')

            # Дополнительные метрики: изменение и предыдущее значение
            previous = self.safe_float(currency.get('Previous', 0))
            prev_nominal = float(currency.get('Nominal', 1))  # Nominal одинаковый
            prev_rate = previous / prev_nominal if prev_nominal > 0 else 0

            change_abs = rate_per_ruble - prev_rate
            change_pct = (change_abs / prev_rate * 100) if prev_rate > 0 else 0

            metrics.append(f'cbr_change_abs{labels} {change_abs} {current_time}')
            metrics.append(f'cbr_change_pct{labels} {change_pct} {current_time}')
            metrics.append(f'cbr_previous_rate{labels} {prev_rate} {current_time}')

        print(f"CBR: Generated {len(metrics)} metrics ({len(valute)} currencies)")
        return '\n'.join(metrics)  # Правильные переводы строк для Prometheus

class ExporterHTTPHandler(BaseHTTPRequestHandler):
    def __init__(self, exporter, *args, **kwargs):
        self.exporter = exporter
        super().__init__(*args, **kwargs)

    def do_GET(self):
        if self.path == '/metrics':
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'text/plain; version=0.0.4; charset=utf-8')
                self.send_header('Cache-Control', 'no-cache')
                self.end_headers()

                metrics = self.exporter.get_metrics()
                # Кодируем в UTF-8 правильно
                self.wfile.write(metrics.encode('utf-8'))
            except BrokenPipeError:
                print("CBR: Client disconnected (normal for Prometheus)")
            except Exception as e:
                print(f"CBR: Error generating metrics: {e}")
                self.send_error(500, 'Error generating metrics')
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'Not Found')

def run_server():
    exporter = CbrExporter()
    if exporter.fetch_data():
        print("CBR: Initial data loaded successfully")
    else:
        print("CBR: Warning: Failed to load initial data")

    handler = lambda *args: ExporterHTTPHandler(exporter, *args)
    server = HTTPServer(('0.0.0.0', 8000), handler)
    print("CBR Exporter running on http://0.0.0.0:8000/metrics")
    server.serve_forever()

if __name__ == '__main__':
    run_server()
