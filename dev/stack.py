"""Starts Kairo's services as real processes on this computer."""

import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "dev"
CORE = ROOT / "apps" / "core"
GATEWAY = ROOT / "apps" / "gateway"
_IS_WINDOWS = sys.platform == "win32"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def build_gateway() -> Path:
    """Compile the gateway if needed; return the program."""
    subprocess.run(["cargo", "build", "--quiet"], cwd=GATEWAY, check=True)
    return GATEWAY / "target" / "debug" / ("kairo-gateway.exe" if _IS_WINDOWS else "kairo-gateway")


@dataclass
class Service:
    """One running copy of a program, which can be stopped and started again."""

    name: str
    command: list[str]
    # None for a program without an address, which then says in its log that it has started.
    port: int | None
    log_path: Path
    environment: dict[str, str] = field(default_factory=dict)
    health_path: str | None = None
    _process: subprocess.Popen | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def pid(self) -> int:
        return self._process.pid

    def start(self) -> None:
        with self.log_path.open("ab") as log:
            self._process = subprocess.Popen(
                self.command,
                cwd=self.log_path.parent,
                env={**os.environ, **self.environment},
                stdout=log,
                stderr=log,
                # Lets Windows ask this process, and only this one, to stop.
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if _IS_WINDOWS else 0,
            )

    def wait_until_ready(self, timeout: float = 30) -> None:
        deadline = time.monotonic() + timeout
        while not self._is_ready():
            if self._process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"{self.name} did not start:\n{self.read_log()[-2000:]}")
            time.sleep(0.05)

    def _is_ready(self) -> bool:
        try:
            if self.port is None:
                return "worker_started" in self.read_log()
            if self.health_path:
                return httpx.get(self.url + self.health_path, timeout=5).status_code == 200
            socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
            return True
        except (httpx.HTTPError, OSError):
            return False

    def stop(self) -> None:
        """Ask the service to stop, the way a container platform would."""
        if self._process.poll() is None:
            self._process.send_signal(signal.CTRL_BREAK_EVENT if _IS_WINDOWS else signal.SIGTERM)
            self._process.wait(timeout=20)

    def kill(self) -> None:
        """End the service without a warning, like a crash or a power cut."""
        self._process.kill()
        self._process.wait(timeout=20)

    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def read_log(self) -> str:
        return self.log_path.read_text(encoding="utf-8", errors="replace")


class Stack:
    """Redis, copies of core, the gateway and the worker, and balancers before the first two."""

    def __init__(
        self,
        folder: Path,
        *,
        cores: int = 1,
        gateways: int = 1,
        workers: int = 0,
        database_url: str | None = None,
        redis_url: str | None = None,
        core_port: int | None = None,
        gateway_port: int | None = None,
        settings: dict[str, str] | None = None,
    ) -> None:
        if cores > 1 and database_url is None:
            raise ValueError("Several copies of core need PostgreSQL")
        folder.mkdir(parents=True, exist_ok=True)
        self._folder = folder
        self.admin_password = secrets.token_hex(12)
        self.redis: Service | None = None
        if redis_url is None:
            port = free_port()
            self.redis = self._script("redis", port, "redis_stand_in.py")
            redis_url = f"redis://127.0.0.1:{port}/0"

        shared = {
            "HOST": "127.0.0.1",
            "REDIS_URL": redis_url,
            "INTERNAL_SECRET": secrets.token_hex(32),
            "ACCESS_RECHECK_SECONDS": "30",
        }
        gateway_entry = gateway_port or free_port()
        self._core_environment = {
            **shared,
            "JWT_SECRET": secrets.token_hex(32),
            "ADMIN_PASSWORD": self.admin_password,
            "DATABASE_URL": database_url or f"sqlite:///{(folder / 'kairo.db').as_posix()}",
            "DATA_DIR": str(folder / "files"),
            "REALTIME_URL": f"ws://127.0.0.1:{gateway_entry}",
            # Everyone in a test comes from the same address.
            "JOINS_PER_HOUR": "0",
            "AUTO_MIGRATE": "false",
            "EXTERNAL_WORKER": str(workers > 0),
            "PYTHONPATH": str(CORE),
            **(settings or {}),
        }

        core_ports = [core_port or free_port()] if cores == 1 else _free_ports(cores)
        self.cores = [self._core(number, port) for number, port in enumerate(core_ports, 1)]
        self.core_url, self._core_balancer = self._entry("core", self.cores, core_port)

        program = str(build_gateway())
        environment = {**shared, **(settings or {}), "CORE_URL": self.core_url}
        gateway_ports = [gateway_entry] if gateways == 1 else _free_ports(gateways)
        self.gateways = [
            Service(
                f"gateway-{number}",
                [program],
                port,
                folder / f"gateway-{number}.log",
                {**environment, "PORT": str(port)},
                "/health/ready",
            )
            for number, port in enumerate(gateway_ports, 1)
        ]
        self.gateway_url, self._gateway_balancer = self._entry(
            "gateway", self.gateways, gateway_entry
        )

        worker_environment = {
            **environment,
            "DATA_DIR": self._core_environment["DATA_DIR"],
            "PYTHONPATH": str(CORE),
        }
        self.workers = [
            Service(
                f"worker-{number}",
                [sys.executable, "-m", "kairo_core", "worker"],
                None,
                folder / f"worker-{number}.log",
                worker_environment,
            )
            for number in range(1, workers + 1)
        ]

    @property
    def services(self) -> list[Service]:
        """Every service, in the order to start them."""
        optional = [self.redis, *self.cores, self._core_balancer, *self.gateways]
        return [
            service for service in [*optional, self._gateway_balancer, *self.workers] if service
        ]

    def __enter__(self) -> "Stack":
        try:
            subprocess.run(
                [sys.executable, "-m", "kairo_core", "migrate"],
                cwd=self._folder,
                env={**os.environ, **self._core_environment},
                check=True,
                capture_output=True,
            )
            # Nothing starts without Redis; the others find each other.
            first = [self.redis] if self.redis else []
            for group in (first, self.services[len(first) :]):
                for service in group:
                    service.start()
                for service in group:
                    service.wait_until_ready()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_error: object) -> None:
        for service in reversed(self.services):
            if service.is_running():
                service.kill()

    def _core(self, number: int, port: int) -> Service:
        return Service(
            f"core-{number}",
            [sys.executable, "-m", "kairo_core"],
            port,
            self._folder / f"core-{number}.log",
            {**self._core_environment, "PORT": str(port)},
            "/health/ready",
        )

    def _entry(
        self, name: str, copies: list[Service], port: int | None
    ) -> tuple[str, Service | None]:
        """The one address for all copies, and the balancer behind it if there are several."""
        if len(copies) == 1:
            return copies[0].url, None
        targets = [str(copy.port) for copy in copies]
        balancer = self._script(f"{name}-balancer", port or free_port(), "balancer.py", *targets)
        return balancer.url, balancer

    def _script(self, name: str, port: int, script: str, *arguments: str) -> Service:
        command = [sys.executable, str(DEV / script), str(port), *arguments]
        return Service(name, command, port, self._folder / f"{name}.log")


def _free_ports(count: int) -> list[int]:
    return [free_port() for _ in range(count)]
