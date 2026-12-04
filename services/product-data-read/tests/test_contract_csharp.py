"""Contract test: the C# app and this app read the same Marten views and must answer with the same JSON.

What it does:
1. Starts Postgres in a container (testcontainers; Docker or Podman).
2. Builds a copy of the C# app (kit parameter csharpApp) and starts it on that database, in Development with its dev
   endpoints.
3. Seeds every scenario the C# app offers (GET /dev/scenarios, then POST /dev/scenarios/{name}): the given events of
   each test in the event model. Its processors run too, so automations add their own events.
4. Waits until Marten's async daemon has built every view up to the newest event.
5. Calls every GET route of the contract on both apps (contract_routes.py): each list unfiltered and filtered by the
   values of each filter in it, each single view for each id the lists show and for an unknown id, each global view.
   The JSON must be equal (lists compared in a fixed order: both say "in no set order"). The status codes of a bad
   filter, no sign-in and a caller with no role of the app must be equal too.

Run it:  uv run pytest -m contract -s
Needs: a container engine and the .NET SDK of the C# app. Without them the tests are skipped with the reason
"cannot-run", and the run exits 2 (conftest.py).
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from conftest import NO_ROLE_OF_THIS_APP, as_role
from contract_routes import APP_ROOT, by_shape, get_operations, load_contract
from product_data_read.app import create_app
from product_data_read.roles import ALL_ROLES
from product_data_read.settings import Settings
from product_data_read.store import PostgresDocumentStore

pytestmark = pytest.mark.contract

# Kit parameters: the C# app's folder (relative to this app's folder) and its project (relative to the C# app's folder).
CSHARP_APP = (APP_ROOT / "../product-lifecycle-app").resolve()
CSHARP_PROJECT_IN_APP = "src/ProductLifecycle.csproj"

EVERYONE = as_role(*ALL_ROLES, user="contract-test")
NO_ROLE = as_role(NO_ROLE_OF_THIS_APP, user="contract-test")
OPS = get_operations(load_contract())
MAX_VALUES = 15


def _docker_host() -> None:
    """Points testcontainers at Podman when Docker is not there (Windows: the Podman machine's named pipe)."""
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    if "DOCKER_HOST" in os.environ or shutil.which("podman") is None:
        return
    try:
        pipe = subprocess.run(["podman", "machine", "inspect", "--format", "{{.ConnectionInfo.PodmanPipe.Path}}"],
                              capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return
    if pipe.startswith("\\\\.\\pipe\\"):
        os.environ["DOCKER_HOST"] = "npipe:////./pipe/" + pipe.rsplit("\\", 1)[-1]
    elif pipe:
        os.environ["DOCKER_HOST"] = "unix://" + pipe


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def postgres():
    _docker_host()
    try:
        from testcontainers.postgres import PostgresContainer

        container = PostgresContainer("docker.io/library/postgres:17-alpine", username="kairos", password="kairos",
                                      dbname="contract", driver="psycopg")
        container.start()
    except Exception as e:  # no engine, no image, no pipe: the check cannot run here
        pytest.skip(f"cannot-run: no container engine for Postgres ({type(e).__name__}: {e})")
    try:
        # Ask the engine for the port once: on Windows, the Podman pipe drops some of the repeated API calls.
        port = None
        for _ in range(10):
            try:
                port = container.get_exposed_port(5432)
                break
            except Exception:
                time.sleep(1)
        assert port, "the container engine did not say which port Postgres has"
        host = container.get_container_host_ip()
        yield {
            "url": f"postgresql+psycopg://kairos:kairos@{host}:{port}/contract",
            "dotnet": f"Host={host};Port={port};Database=contract;Username=kairos;Password=kairos",
        }
    finally:
        container.stop()


@pytest.fixture(scope="module")
def csharp(postgres, tmp_path_factory):
    if shutil.which("dotnet") is None:
        pytest.skip("cannot-run: no .NET SDK to start the C# app")
    if not CSHARP_APP.is_dir():
        pytest.skip(f"cannot-run: the C# app {CSHARP_APP} is not there")
    # Build a copy in a temporary folder, so the test never writes into the C# app (bin, obj).
    copy = tmp_path_factory.mktemp("csharp-app") / "app"
    shutil.copytree(CSHARP_APP, copy, ignore=shutil.ignore_patterns("bin", "obj", "TestResults", "tests", "node_modules"))
    project = copy / CSHARP_PROJECT_IN_APP
    build = subprocess.run(["dotnet", "build", str(project), "-v", "q", "-nologo"], capture_output=True, text=True)
    assert build.returncode == 0, build.stdout[-3000:]
    url = f"http://127.0.0.1:{_free_port()}"
    env = {**os.environ, "ASPNETCORE_ENVIRONMENT": "Development", "ASPNETCORE_URLS": url,
           "ConnectionStrings__Marten": postgres["dotnet"], "Kairos__DevEndpoints": "true"}
    log = open(Path(os.environ["CONTRACT_LOG_DIR"]) / "csharp-app.log", "w", encoding="utf-8") \
        if os.environ.get("CONTRACT_LOG_DIR") else subprocess.DEVNULL
    proc = subprocess.Popen(["dotnet", "run", "--no-build", "--no-launch-profile", "--project", str(project)],
                            env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        client = httpx.Client(base_url=url, timeout=30)
        for _ in range(120):
            try:
                if client.get("/dev/scenarios", headers=EVERYONE).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            if proc.poll() is not None:
                pytest.fail(f"the C# app stopped with exit code {proc.returncode}")
            time.sleep(1)
        else:
            pytest.fail("the C# app did not answer within 120 s")
        yield client
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture(scope="module")
def seeded(csharp, postgres):
    scenarios = csharp.get("/dev/scenarios", headers=EVERYONE).json()
    for name in scenarios:
        r = csharp.post(f"/dev/scenarios/{name}", headers=EVERYONE)
        assert r.status_code == 200, (name, r.status_code, r.text)
    engine = sa.create_engine(postgres["url"])
    _wait_for_views(engine)
    return {"scenarios": len(scenarios), "engine": engine}


def _wait_for_views(engine, timeout: float = 120) -> None:
    """Until the newest event stays the same for 3 s and every async view has read up to it. Only the test reads
    Marten's event tables, to know when the views are ready; the app never does (kit rules.md)."""
    deadline, last, stable_since = time.time() + timeout, None, None
    while time.time() < deadline:
        with engine.connect() as c:
            newest = c.execute(sa.text("select coalesce(max(seq_id), 0) from mt_events")).scalar()
            behind = c.execute(sa.text(
                "select count(*) from mt_event_progression where name like :views and name not like :processors "
                "and last_seq_id < :n"), {"n": newest, "views": "%:All", "processors": "%processors%"}).scalar()
            views = c.execute(sa.text("select count(*) from mt_event_progression where name like :views"),
                              {"views": "%:All"}).scalar()
        if newest != last:
            last, stable_since = newest, time.time()
        elif views > 0 and behind == 0 and time.time() - stable_since >= 3:
            return
        time.sleep(0.5)
    pytest.fail("the async daemon did not catch up within the timeout")


@pytest.fixture(scope="module")
def python_app(seeded, postgres):
    engine = sa.create_engine(postgres["url"])
    return TestClient(create_app(Settings(dev_headers=True), PostgresDocumentStore(engine)))


def _canonical(rows):
    return sorted(rows, key=lambda r: json.dumps(r, sort_keys=True))


def _same(csharp, python_app, path, headers, params=None) -> tuple[int, object]:
    theirs = csharp.get(path, headers=headers, params=params)
    ours = python_app.get(path, headers=headers, params=params)
    assert ours.status_code == theirs.status_code, (path, params, theirs.status_code, ours.status_code, theirs.text[:300])
    if theirs.status_code != 200:
        return theirs.status_code, None
    a, b = theirs.json(), ours.json()
    if isinstance(a, list) and isinstance(b, list):
        a, b = _canonical(a), _canonical(b)
    if a != b:
        diff = json.dumps({"path": path, "params": params, "csharp": a, "python": b}, indent=1)[:4000]
        pytest.fail(f"JSON differs:\n{diff}")
    return 200, a


def test_every_get_route_answers_the_same_json(csharp, python_app, seeded):
    compared, empty, seen = 0, [], {}
    for op in by_shape(OPS, "list"):
        _, rows = _same(csharp, python_app, op.path, EVERYONE)
        compared += 1
        if not rows:
            empty.append(op.path)
        for row in rows:
            for key, value in row.items():
                if value:
                    seen.setdefault(key, set()).add(str(value))
        for name in op.query:
            for value in sorted({str(r[name]) for r in rows if r.get(name)})[:MAX_VALUES]:
                _same(csharp, python_app, op.path, EVERYONE, params={name: value})
                compared += 1
    no_ids = []
    for op in by_shape(OPS, "single"):
        name = op.path_params[0]
        ids = sorted(seen.get(name, set()))[:MAX_VALUES]
        if not ids:
            no_ids.append(op.path)
        for value in [*ids, str(uuid.uuid4())]:  # the unknown id: 404 on both
            _same(csharp, python_app, op.path.replace("{" + name + "}", value), EVERYONE)
            compared += 1
    for op in by_shape(OPS, "global"):
        _same(csharp, python_app, op.path, EVERYONE)
        compared += 1
    print(f"\ncontract: {seeded['scenarios']} scenarios seeded, {compared} GET calls compared; "
          f"empty lists: {empty or 'none'}; single views with no id from a list: {no_ids or 'none'}", file=sys.stderr)
    assert not empty, f"these lists stayed empty, so they prove nothing: {empty}"


def test_marten_keeps_the_csharp_property_names(seeded):
    """The store reads PascalCase keys from mt_doc_<type>; this checks it on the real tables."""
    with seeded["engine"].connect() as c:
        tables = c.execute(sa.text("select table_name from information_schema.tables "
                                   "where table_schema = 'public' and table_name like 'mt_doc_%' order by 1")).scalars()
        docs = [c.execute(sa.text(f'select data from "{t}" limit 1')).scalar() for t in tables]
    docs = [d for d in docs if isinstance(d, dict) and d]
    assert docs, "no view document to look at"
    assert all(next(iter(d))[0].isupper() for d in docs)


def test_the_error_statuses_match(csharp, python_app):
    for op in by_shape(OPS, "list"):
        if op.query:
            _same(csharp, python_app, op.path, EVERYONE, params={op.query[0]: "not-a-uuid"})  # 400 on both
        _same(csharp, python_app, op.path, {})  # 401 on both
        _same(csharp, python_app, op.path, NO_ROLE)  # 403 on both
