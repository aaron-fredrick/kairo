"""One message is one trace, from the gateway through core and the worker, and in every log."""

import io
import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from conftest import REDIS_URL
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from PIL import Image
from websockets.sync.client import connect

from stack import Stack

SERVICES = {"kairo-gateway", "kairo-core", "kairo-worker"}


class Collector:
    """Receives what the services send, the way Jaeger and Prometheus do."""

    def __init__(self) -> None:
        self.spans: list[tuple[str, str, str]] = []  # service, name, trace ID
        self.metrics: set[tuple[str, str]] = set()  # service, name
        self.received = b""
        collector = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                collector.take(self.path, body)
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_args: object) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def take(self, path: str, body: bytes) -> None:
        self.received += body
        if path == "/v1/traces":
            for part in ExportTraceServiceRequest.FromString(body).resource_spans:
                for scope in part.scope_spans:
                    self.spans += [
                        (_service(part), span.name, span.trace_id.hex()) for span in scope.spans
                    ]
        elif path == "/v1/metrics":
            for part in ExportMetricsServiceRequest.FromString(body).resource_metrics:
                for scope in part.scope_metrics:
                    self.metrics |= {(_service(part), metric.name) for metric in scope.metrics}

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def _service(part) -> str:
    values = {pair.key: pair.value.string_value for pair in part.resource.attributes}
    assert values["service.version"]
    assert values["service.instance.id"]
    return values["service.name"]


@pytest.fixture
def collector() -> Iterator[Collector]:
    collector = Collector()
    yield collector
    collector.close()


def _wait_for(condition, what: str) -> None:
    deadline = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < deadline, what
        time.sleep(0.1)


def test_a_message_is_one_trace_through_all_services(tmp_path, collector):
    settings = {
        "OTEL_EXPORTER_OTLP_ENDPOINT": collector.url,
        "OTEL_BSP_SCHEDULE_DELAY": "200",
        "OTEL_METRIC_EXPORT_INTERVAL": "500",
        # Traces must not depend on how much is logged.
        "LOG_LEVEL": "info",
    }
    with Stack(tmp_path, workers=1, redis_url=REDIS_URL, settings=settings) as stack:
        token = httpx.post(f"{stack.core_url}/auth/join", json={}).json()["access_token"]
        picture = io.BytesIO()
        Image.new("RGB", (300, 200), "red").save(picture, format="PNG")
        upload = httpx.post(
            f"{stack.core_url}/api/data/upload/file",
            files={"file": ("a.png", picture.getvalue())},
            headers={"Authorization": f"Bearer {token}"},
        ).json()
        url = stack.gateway_url.replace("http", "ws", 1)
        with connect(f"{url}/ws?token={token}", proxy=None) as socket:
            message = {
                "event": "send_message",
                "room_id": 1,
                "content": "a private thought",
                "attachments": [{"upload_id": upload["upload_id"]}],
            }
            socket.send(json.dumps(message))
            while json.loads(socket.recv(timeout=20))["event"] != "thumbnails_ready":
                pass
            _wait_for(lambda: {name for name, _ in collector.metrics} == SERVICES, "no metrics")

        def trace_ids(service: str, name: str) -> set[str]:
            return {found[2] for found in collector.spans if found[:2] == (service, name)}

        def is_complete() -> bool:
            return bool(
                trace_ids("kairo-gateway", "send_message")
                & trace_ids("kairo-core", "POST /internal/messages")
                & trace_ids("kairo-worker", "make previews")
                & trace_ids("kairo-core", "POST /internal/previews/{attachment_id}/ready")
            )

        _wait_for(is_complete, f"no common trace in {collector.spans}")
        for service in stack.services[1 if stack.redis else 0 :]:
            service.stop()
        logs = {
            service.name: service.read_log()
            for service in (*stack.cores, *stack.gateways, *stack.workers)
        }

    assert {
        ("kairo-core", "http.server.request.duration"),
        ("kairo-core", "kairo.messages.sent"),
        ("kairo-gateway", "http.client.request.duration"),
        ("kairo-gateway", "kairo.connections.active"),
        ("kairo-worker", "kairo.previews.duration"),
    } <= collector.metrics
    for name, log in logs.items():
        for line in log.splitlines():
            record = json.loads(line)
            assert {"timestamp", "severity_text", "severity_number", "body"} <= record.keys(), name
            assert record["resource"]["service.name"] in SERVICES
    (trace_id,) = trace_ids("kairo-worker", "make previews")
    assert trace_id in logs["worker-1"], "the worker's log line belongs to the trace"
    everything = collector.received + "".join(logs.values()).encode()
    for secret in (token, "a private thought"):
        assert secret.encode() not in everything


def test_a_worker_with_another_folder_refuses_to_work(tmp_path):
    with Stack(tmp_path, workers=1, redis_url=REDIS_URL) as stack:
        worker = stack.workers[0]
        worker.stop()
        worker.environment["DATA_DIR"] = str(tmp_path / "not-the-nas")
        worker.start()
        _wait_for(lambda: not worker.is_running(), "it kept working")
        assert "The file storage is empty or not mounted" in worker.read_log()
