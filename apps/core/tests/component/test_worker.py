"""The separate worker, connected to a running core and sharing its files."""

import asyncio
import shutil

import httpx
import pytest
from fakeredis import FakeServer
from fakeredis.aioredis import FakeRedis

from kairo_core.infra.storage import LocalFileStorage
from kairo_core.infra.storage_identity import WrongStorageError
from kairo_core.modules.media.preview_queue import RedisPreviewQueue
from kairo_core.worker import Worker
from tests.component.conftest import join
from tests.pictures import make_image

SECRET = "an-internal-secret-that-is-long-enough"
RETRY_SECONDS = 0.05


@pytest.fixture
def redis_server(monkeypatch) -> FakeServer:
    server = FakeServer()
    monkeypatch.setattr(
        "kairo_core.container.Redis.from_url",
        lambda *_args, **options: FakeRedis(server=server, **options),
    )
    return server


@pytest.fixture
def core(start, redis_server):
    return start(external_worker=True, internal_secret=SECRET, redis_url="redis://fake")


class Bench:
    """One worker, doing a job each time it is told to."""

    def __init__(self, core, redis_server: FakeServer, tmp_path, secret: str = SECRET) -> None:
        self.redis = FakeRedis(server=redis_server, decode_responses=True)
        self.queue = RedisPreviewQueue(self.redis, RETRY_SECONDS)
        self.storage = LocalFileStorage(tmp_path / "data")

        def forward(request: httpx.Request) -> httpx.Response:
            answer = core.request(
                request.method, request.url.path, headers={"X-Internal-Secret": secret}
            )
            return httpx.Response(answer.status_code, content=answer.content, request=request)

        self._http = httpx.AsyncClient(
            transport=httpx.MockTransport(forward), base_url="http://core"
        )
        self.worker = Worker(self.queue, self.storage, self._http)

    async def work(self) -> int:
        """Finish everything that waits; return how many jobs that was."""
        done = misses = 0
        while misses < 2:  # the first look creates the workers' group, and finds nothing
            if await self.worker.work_once(0.01):
                done += 1
            else:
                misses += 1
        return done


def _attachment(person, room_id: int = 1) -> dict:
    return person.get(f"/api/rooms/{room_id}/messages").json()[-1]["attachments"][0]


def _send_image(person) -> None:
    person.send(1, upload_ids=(person.upload("a.png", make_image()),))


async def test_a_worker_makes_previews_and_everyone_hears_of_it(core, redis_server, tmp_path):
    guest = join(core)
    with guest.connect() as socket:
        _send_image(guest)
        assert _attachment(guest)["thumbnails_ready"] is False, "core left it to the worker"
        bench = Bench(core, redis_server, tmp_path)
        assert await bench.work() == 1
        while (event := socket.receive_json())["event"] != "thumbnails_ready":
            pass
    attachment = _attachment(guest)
    assert event["attachment_id"] == attachment["attachment_id"]
    assert attachment["thumbnails_ready"] is True
    assert guest.get(attachment["thumbnails"]["128"]).headers["content-type"] == "image/webp"
    assert await bench.redis.xlen("jobs:previews") == 0


async def test_another_worker_finishes_an_abandoned_job(core, redis_server, tmp_path):
    guest = join(core)
    _send_image(guest)
    crashed, healthy = (Bench(core, redis_server, tmp_path) for _ in range(2))
    await crashed.queue.take(0.01)
    assert await crashed.queue.take(0.01) is not None

    assert await healthy.queue.take(0.01) is None, "it may still be working"
    await asyncio.sleep(RETRY_SECONDS * 2)
    assert await healthy.work() == 1
    assert _attachment(guest)["thumbnails_ready"] is True


async def test_a_job_waits_while_core_refuses_it(core, redis_server, tmp_path):
    guest = join(core)
    _send_image(guest)
    stranger = Bench(core, redis_server, tmp_path, secret="wrong")
    with pytest.raises(httpx.HTTPStatusError):
        await stranger.work()
    assert _attachment(guest)["thumbnails_ready"] is False
    await asyncio.sleep(RETRY_SECONDS * 2)
    await Bench(core, redis_server, tmp_path).work()
    assert _attachment(guest)["thumbnails_ready"] is True


async def test_a_file_that_keeps_ending_the_worker_gets_a_plain_tile(
    core, redis_server, tmp_path, monkeypatch
):
    guest = join(core)
    _send_image(guest)
    bench = Bench(core, redis_server, tmp_path)
    content_hash = next((tmp_path / "data" / "blobs").rglob("*/*/*/*")).name
    for _ in range(3):
        await bench.queue.start_attempt(content_hash)

    async def must_not_open(*_):
        raise AssertionError("the file was opened again")

    monkeypatch.setattr("kairo_core.worker.store_previews", must_not_open)
    await bench.work()
    assert _attachment(guest)["thumbnails_ready"] is True


async def test_a_worker_keeps_the_job_when_its_folder_disappears(core, redis_server, tmp_path):
    guest = join(core)
    _send_image(guest)
    bench = Bench(core, redis_server, tmp_path)
    mounted = tmp_path / "data"
    mounted.rename(tmp_path / "unmounted")
    with pytest.raises(WrongStorageError, match="not mounted"):
        await bench.work()
    assert not list(mounted.rglob("*.webp")), "nothing may land on the wrong disk"
    assert _attachment(guest)["thumbnails_ready"] is False

    shutil.rmtree(mounted, ignore_errors=True)
    (tmp_path / "unmounted").rename(mounted)
    await asyncio.sleep(RETRY_SECONDS * 2)
    await bench.work()
    assert _attachment(guest)["thumbnails_ready"] is True


async def test_jobs_for_deleted_messages_are_dropped(core, redis_server, tmp_path):
    guest = join(core)
    image = guest.upload("a.png", make_image())
    message = guest.send(1, upload_ids=(image,))
    assert guest.delete(f"/api/rooms/1/messages/{message['id']}").status_code == 204
    bench = Bench(core, redis_server, tmp_path)
    assert await bench.work() == 1
    assert await bench.redis.xlen("jobs:previews") == 0


async def test_a_worker_stops_when_told(core, redis_server, tmp_path):
    stop = asyncio.Event()
    running = asyncio.create_task(Bench(core, redis_server, tmp_path).worker.run(stop))
    await asyncio.sleep(0.1)
    stop.set()
    await asyncio.wait_for(running, 5)


def test_lost_jobs_are_queued_again_when_core_starts(start, redis_server):
    settings = {"external_worker": True, "internal_secret": SECRET, "redis_url": "redis://fake"}
    _send_image(join(start(**settings)))
    redis_server.dbs.clear()  # Redis restarted without its data
    guest = join(start(**settings))

    async def count_jobs() -> int:
        return await FakeRedis(server=redis_server).xlen("jobs:previews")

    for _ in range(50):
        if asyncio.run(count_jobs()):
            break
        guest.get("/health/live")
    assert asyncio.run(count_jobs()) == 1


def test_only_kairos_own_services_may_report_previews(core):
    for method, path in (("GET", "/internal/previews/1"), ("POST", "/internal/previews/1/ready")):
        assert core.request(method, path).status_code == 403


def test_an_external_worker_needs_redis(make_settings):
    with pytest.raises(ValueError, match="EXTERNAL_WORKER needs"):
        make_settings(external_worker=True)
