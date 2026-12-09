import os
from dataclasses import dataclass


def _bool(value, default=False):
    if value is None:
        return default
    return str(value).lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    # Registry partner-api, e.g. http://<release>-partner-api (no ingress path prefix)
    partner_base_url: str
    verify_tls: bool
    readiness_timeout: int
    # Agent Portal API; empty when the component is not deployed
    agent_base_url: str = ""

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            partner_base_url=(os.environ.get("SANITY_PARTNER_BASE_URL") or "http://localhost:8000").rstrip("/"),
            verify_tls=_bool(os.environ.get("SANITY_VERIFY_TLS"), True),
            readiness_timeout=int(os.environ.get("SANITY_READINESS_TIMEOUT", "180")),
            agent_base_url=(os.environ.get("SANITY_AGENT_BASE_URL") or "").rstrip("/"),
        )

    @property
    def can_reach_agent(self) -> bool:
        """The Agent Portal API is deployed (the chart sets its URL only then)."""
        return bool(self.agent_base_url)
