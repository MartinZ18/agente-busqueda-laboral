"""Attack: someone on the same network (café / coworking Wi-Fi) opens the Streamlit app.

How the defense could fail (each case below covers one):
1. Streamlit listens on every interface by default (server.address unset) and the launcher
   (iniciar.bat) does not pin it to 127.0.0.1, and the project has no .streamlit/config.toml doing so.
2. The sidebar pre-fills the "API key" field with the key from .env/the environment. A password
   input still ships its value to every browser that opens the page, so a LAN visitor reads the key
   from the widget state (and the CV from the profile tab, which the app has no login for).

The key used here is a dummy set only in this process' environment.

Run: python tests/security/test_a02_streamlit_exposure.py
"""

from __future__ import annotations

import os
import re
import sys
import tomllib

from _harness import ROOT, finish, record

DUMMY = "dummy-groq-key-for-test-0000"


def binding_case() -> None:
    cfg = ROOT / ".streamlit" / "config.toml"
    address = None
    if cfg.is_file():
        address = (tomllib.loads(cfg.read_text(encoding="utf-8")).get("server") or {}).get("address")
    launcher = (ROOT / "iniciar.bat").read_text(encoding="utf-8", errors="replace")
    flag = re.search(r"--server\.address[ =](\S+)", launcher)
    bound = address or (flag.group(1) if flag else None)
    record("Streamlit is bound to localhost (config.toml or launcher flag)",
           bound in ("127.0.0.1", "localhost", "::1"),
           f"server.address = {bound!r} -> listens on all interfaces" if bound not in ("127.0.0.1", "localhost", "::1") else "")


class _Conv:
    def step(self, last_turn: bool):  # noqa: ANN201
        from agent.backends import ToolCall
        return [ToolCall("c1", "submit_results", {"recommended": [], "discarded": [], "notes": ""})]

    def add_tool_results(self, results) -> None:  # noqa: ANN001
        pass

    def add_user_text(self, text: str) -> None:
        pass


class _Backend:
    def json_call(self, *a):  # noqa: ANN002
        raise AssertionError("not used")

    def start(self, system, user, tools):  # noqa: ANN001
        return _Conv()


def key_prefill_case() -> None:
    """The env key must stay on the server: empty widget, but a search with the field empty still uses it."""
    from streamlit.testing.v1 import AppTest

    import agent
    from agent.llm import PROVIDERS
    from agent.profile import Profile

    key_env = PROVIDERS[next(iter(PROVIDERS))]["key_env"]  # the provider selected by default
    seen: list[str] = []
    old_env = os.environ.get(key_env)
    orig_backend, orig_load = agent.make_backend, agent.load_profile
    os.environ[key_env] = DUMMY
    agent.make_backend = lambda cfg: (seen.append(cfg.api_key), _Backend())[1]
    agent.load_profile = lambda *a, **k: Profile(cv_text="CV de prueba", target_roles=["Python Developer"])
    try:
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
        at.run()
        # app.py runs load_dotenv(override=True): a real project .env replaces DUMMY. The key the server
        # should use is whatever is in the environment after the app loaded.
        expected = os.environ.get(key_env)
        widget = next(w for w in at.text_input if w.label == "API key")
        # Empty, not just "different from DUMMY": a real .env loaded by the app could fill it with the
        # real key, which is the same leak. Never print the value.
        record("API key from the environment is not sent to the browser as the widget value",
               not widget.value, "the password field ships a key from the environment/.env" if widget.value else "")
        next(b for b in at.button if b.label == "Buscar ofertas").click().run()
    finally:
        agent.make_backend, agent.load_profile = orig_backend, orig_load
        if old_env is None:
            os.environ.pop(key_env, None)
        else:
            os.environ[key_env] = old_env
    record("with the field empty, a search still uses the key from the environment (server side)",
           bool(expected) and seen == [expected] and not at.error,
           f"backend calls={len(seen)}, key matched={seen == [expected]}, errors={[e.value for e in at.error]}")


def main() -> int:
    binding_case()
    key_prefill_case()
    return finish("test_a02_streamlit_exposure")


if __name__ == "__main__":
    sys.exit(main())
