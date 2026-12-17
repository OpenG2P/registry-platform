#!/usr/bin/env python3

# ruff: noqa: I001, E402

# --- Option C: select the domain-model extension module ---
# The platform code imports the domain model by the fixed name
# `openg2p_registry_extensions`. Here we alias the env-selected module into
# sys.modules BEFORE any such import runs, so the reference extension (default in
# RP images) or a variant extension is chosen purely by REGISTRY_EXTENSION_MODULE
# — no wheel.sources alias, no collision, both can coexist in one image.
import os as _os, sys as _sys, importlib as _il  # noqa: E402
_ext = _os.environ.get("REGISTRY_EXTENSION_MODULE", "openg2p_registry_extensions")
if _ext != "openg2p_registry_extensions":
    _sys.modules["openg2p_registry_extensions"] = _il.import_module(_ext)

from openg2p_registry_agent_portal_api.config import Settings
from openg2p_registry_agent_portal_api.audit_middleware import AuditMiddleware
Settings.get_config()

from openg2p_fastapi_common.ping import PingInitializer
from openg2p_registry_agent_portal_api.app import Initializer
from openg2p_registry_core.app import Initializer as CoreInitializer
from openg2p_registry_extensions.app import Initializer as ExtensionsInitializer

from iam_core.user_auth.app import Initializer as IAMInitializer
from iam_core.user_auth.helpers.data_policy_role_helper import AGC_ROLE_PREFIX, AGT_ROLE_PREFIX
from iam_core.user_auth.middleware.data_policy import DataPolicyMiddleware
from iam_core.user_auth.middleware import (
    CsrfMiddleware,
    ResolvePermissionMiddleware,
)
from iam_core.user_auth.middleware.agent_auth import AgentAuthMiddleware

# Unauthenticated by design: liveness and the API description. The eSignet
# callback is NOT here — it is served by the staff portal's registrant-auth
# callback route, which already excludes itself.
AGENT_CSRF_EXCLUDED_PATHS = (
    "/ping",
    "/openapi.json",
    "/docs",
    "/redoc",
    "/docs/oauth2-redirect",
)

IAMInitializer()
CoreInitializer()
ExtensionsInitializer()
initializer = Initializer()
PingInitializer()

_config = Settings.get_config()

app = initializer.return_app()

# Middleware order (last added = outermost on inbound):
# CSRF -> Audit -> ValidateAndRefresh -> ResolvePermission -> DataPolicy -> app
#
# Token validation runs only on @requires_auth / @require_permissions routes, and
# only accepts an agent application token. AgentAuthMiddleware also stores the
# single Keycloak group as request.state.agency_id. Data policy runs on
# @data_policy routes and reads AGC_ / AGT_ roles. ResolvePermission still
# guards the credential routes that declare @require_permissions.
# AGC_ / AGT_ roles are issued on the agent-app client, not the login client
# (agent-portal). Do not pin client_id here or those roles are ignored and
# search returns the unfiltered register.
app.add_middleware(
    DataPolicyMiddleware,
    iam_api_url=_config.auth_provider_api_url,
    role_prefix=AGC_ROLE_PREFIX,
    role_prefixes=(AGC_ROLE_PREFIX, AGT_ROLE_PREFIX),
)
app.add_middleware(
    ResolvePermissionMiddleware,
    client_id=_config.keycloak_client_id,
    allow_by_default=True,
)
app.add_middleware(
    AgentAuthMiddleware,
    iam_api_url=_config.auth_provider_api_url,
    application_mnemonic=_config.keycloak_client_id,
)
# Added LAST so it is the OUTERMOST wrapper: by the time it runs after
# call_next, token validation and the permission check have populated
# request.state, so the audit records the real actor and the real outcome.
app.add_middleware(
    AuditMiddleware,
    audit_manager_url=_config.audit_manager_url,
    enabled=_config.audit_enabled,
    timeout_seconds=_config.audit_timeout_seconds,
    source=_config.audit_source,
    module=_config.audit_module,
    client_id=_config.keycloak_client_id,
    audit_anonymous_failures=_config.audit_anonymous_failures,
)
app.add_middleware(
    CsrfMiddleware,
    enabled=_config.csrf_enabled,
    excluded_paths=AGENT_CSRF_EXCLUDED_PATHS,
)

if __name__ == "__main__":
    initializer.main()
