import marshal
import pickle
import socketserver
import sys
from pathlib import Path

import pytest

# `import studio_testlib` (this folder) and `import services.studio` (repo root), wherever pytest is started.
_HERE = Path(__file__).resolve().parent
for _p in (_HERE, _HERE.parents[2]):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import studio_testlib  # noqa: E402

# `shutdown` waits until `serve_forever` looks up again, half a second unless it is told otherwise. Hundreds of tests start a server of their own.
socketserver.BaseServer.serve_forever.__defaults__ = (0.01,)


@pytest.fixture(scope="session", autouse=True)
def tools_generated_once():
    """The tool list of a plan is a third of the time of every answer of the practice company, and the generator has its own tests in services/operate. Here it
    runs once for each plan it accepts (the key is the whole plan with its types), and everybody gets their own copy."""
    from services.studio.practice import build
    real, made = build.generate_tool_api, {}

    def generate(plan):
        key = marshal.dumps(plan, 2)
        if key not in made:
            out = real(plan)
            if not out.ok:
                return out
            made[key] = pickle.dumps(out)
        return pickle.loads(made[key])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(build, "generate_tool_api", generate)
        yield


@pytest.fixture(scope="module")
def server():
    srv, client = studio_testlib.start_server()
    yield srv, client
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def client(server):
    """A client on a freshly reset session (fixture Blueprint, new site)."""
    _, c = server
    status, body, _ = c.post("/api/reset")
    assert status == 200 and body["ok"], body
    return c
