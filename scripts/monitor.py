from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from statistics import mean, stdev
from threading import Thread
from time import perf_counter, sleep
from urllib.request import urlopen

SERVICES = {
    "access": "Доступ и роли",
    "access-login": "Вход в систему",
    "tasks-print": "Задачи и печать",
    "submissions": "Приём бланков",
}
SAMPLES = {service: deque(maxlen=120) for service in SERVICES}
BASE = 20


def evaluate(samples):
    if samples and samples[-1] is None:
        return "Недоступен", None
    good = [value for value in samples if value is not None]
    if len(good) <= BASE:
        return f"Сбор данных · {len(good)} из {BASE + 1}", None
    baseline = good[:BASE]
    center = mean(baseline)
    delta = 3 * stdev(baseline)
    limits = max(0, center - delta), center, center + delta
    if good[-1] > limits[2]:
        return "Шухарт · превышение 3σ", limits
    if len(good) >= BASE + 8 and all(
        x is not None and x > center for x in samples[-8:]
    ):
        return "Сдвиг · 8 замеров выше среднего", limits
    return "В норме", limits


def probe(service):
    start = perf_counter()
    endpoint = "access:8000/ready/login" if service == "access-login" else f"{service}:8000/ready"
    try:
        with urlopen(f"http://{endpoint}", timeout=3) as response:
            response.read()
        return (perf_counter() - start) * 1000
    except OSError:
        return None


def collect():
    with ThreadPoolExecutor(max_workers=len(SERVICES)) as pool:
        while True:
            for service, value in zip(SERVICES, pool.map(probe, SERVICES), strict=True):
                SAMPLES[service].append(value)
            sleep(5)


def chart(name, samples):
    status, limits = evaluate(samples)
    peak = max([1, *(limits or []), *(x for x in samples if x is not None)])
    marks = []
    for i, limit in enumerate(limits or []):
        y = 110 - limit / peak * 100
        color = "#3e388c" if i == 1 else "#a43c45"
        marks.append(f'<path d="M0 {y}h600" stroke="{color}" stroke-dasharray="4 3"/>')
        marks.append(f'<text x="605" y="{y + 4}" font-size="12">{limit:.2f}</text>')
    for i, value in enumerate(samples):
        if value is None:
            marks.append(f'<rect x="{5 * i}" width="3" height="110" fill="#c52d4a"/>')
        else:
            y = 110 - value / peak * 100
            marks.append(
                f'<circle cx="{5 * i + 2}" cy="{y}" r="2" fill="#4433ac"><title>{value:.2f} мс</title></circle>'
            )
    last = f"{samples[-1]:.2f} мс" if samples and samples[-1] is not None else "—"
    return (
        f"<section><h2>{name} · {last}</h2><p>{status}</p>"
        f'<svg viewBox="0 0 680 120">{"".join(marks)}</svg></section>'
    )


class Dashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            self.send_error(404)
            return
        cards = "".join(
            chart(label, list(SAMPLES[key])) for key, label in SERVICES.items()
        )
        data = (
            """<!doctype html><html lang="ru"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <meta http-equiv="refresh" content="5"><title>Контроль времени ответа</title>
        <style>body{font:16px system-ui;color:#22213e;background:#f5f5fa;max-width:860px;margin:auto;padding:20px}
        section{background:white;border-radius:16px;padding:18px;margin:12px 0}
        h2{font-size:18px;margin:0}svg{width:100%}</style>
        <h1>Время ответа сервисов</h1><p>Карты Шухарта для /ready и /ready/login в мс. Среднее и границы ±3σ
        по первым 20 успешным замерам в окне. Красные столбцы обозначают ошибки.</p>"""
            + cards
            + "</html>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    Thread(target=collect, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8010), Dashboard).serve_forever()
