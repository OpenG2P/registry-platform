import logging

import httpx
import pytest

from sanity.config import Config

# Silence the noisy third-party loggers so the Job log is only pytest's own
# PASSED/FAILED lines and the banners below.
for _n in ("httpx", "httpcore", "asyncio", "urllib3", "hpack"):
    logging.getLogger(_n).setLevel(logging.WARNING)


@pytest.fixture(scope="session")
def cfg() -> Config:
    return Config.from_env()


@pytest.fixture(scope="session")
def partner_client(cfg):
    # The registry PARTNER api (DCI search).
    with httpx.Client(base_url=cfg.partner_base_url, verify=cfg.verify_tls, timeout=30) as c:
        yield c


@pytest.fixture(scope="session")
def agent_client(cfg):
    """Unauthenticated client against the Agent Portal API.

    Used by the smoke tests: liveness, the API description, and — importantly —
    that the issuance routes REJECT an unauthenticated caller.
    """
    if not cfg.can_reach_agent:
        pytest.skip("SANITY_AGENT_BASE_URL not set — Agent Portal API not deployed")
    with httpx.Client(base_url=cfg.agent_base_url, verify=cfg.verify_tls, timeout=30) as c:
        yield c


def _title(item) -> str:
    """Human title for a test = the first line of its docstring, else its name."""
    doc = (getattr(item, "function", None) and item.function.__doc__) or ""
    doc = doc.strip()
    return doc.splitlines()[0].strip() if doc else item.name


def pytest_runtest_setup(item):
    """Print a titled START banner so every test has an obvious boundary in the Job log."""
    print(f"\n{'═' * 78}", flush=True)
    print(f"  SANITY TEST — {_title(item)}", flush=True)
    print(f"  ({item.nodeid.split('::')[-1]})", flush=True)
    print(f"{'═' * 78}", flush=True)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.when == "call":
        item._sanity_result = rep.outcome
        item._sanity_dur = getattr(rep, "duration", 0.0)


def pytest_runtest_teardown(item, nextitem):
    """Print a RESULT footer closing the test's boundary."""
    result = getattr(item, "_sanity_result", None)
    if result is not None:
        print(f"    {'─' * 74}", flush=True)
        print(f"    RESULT — {result.upper()}   ({getattr(item, '_sanity_dur', 0.0):.2f}s)\n", flush=True)
