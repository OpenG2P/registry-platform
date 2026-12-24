from openg2p_registry_extensions.config import Settings as ExtSettings
from pydantic_settings import SettingsConfigDict

from . import __version__


class Settings(ExtSettings):
    model_config = SettingsConfigDict(
        env_prefix="registry_partner_api_", env_file=".env", extra="allow"
    )

    openapi_title: str = "OpenG2P Registry Partner API"
    openapi_description: str = """
        FastAPI Service for OpenG2P Registry Partner API
        ***********************************
        Further details goes here
        ***********************************
        """
    openapi_version: str = __version__

    # Registry Database
    db_username: str = "postgres"
    db_password: str = "password"
    db_hostname: str = "localhost"
    db_port: int = 5432
    db_dbname: str = "registrydb"

    # Columns a partner may name in any DCI query type and in sort.
    # The register model's column type is the type; this list is names only.
    dci_allowed_search_fields: list[str] = [
        "functional_record_id",
        "first_name",
        "middle_name",
        "last_name",
        "given_name",
        "gender",
        "birth_date",
        "foundational_id",
        "record_name",
        "record_status",
        "search_text",
        "marital_status",
        "income_level",
        "education_level",
        "residency_status",
        "disability_status",
        "displacement_status"
    ]

    # DCI id type -> register column. The column must also be allowlisted.
    # Lookup is case-insensitive (the spec uses "UIN"; GraphQL samples use "uin").
    dci_id_type_columns: dict[str, str] = {
        "UIN": "foundational_id",
        "FID": "functional_record_id",
    }

    # Under a person's consent, every record an entity register returns must be
    # that person's. By default a record is the person's when its
    # foundational_id (the national ID) or functional_record_id is the
    # consent's subject: right for a register of people. A register whose
    # records belong to a person rather than being one (a Livestock Registry's
    # animals, kept by a farmer) names the columns that hold that person,
    # per register mnemonic, e.g. {"Animal": ["owner_national_id", "owner_farmer_id"]}.
    dci_consent_subject_fields: dict[str, list[str]] = {}

    # ------------------------------------------------------------------
    # Partner signature verification (transport) + Consent enforcement
    # ------------------------------------------------------------------
    # Two INDEPENDENT kill-switches. Both default ON (safe PII-egress
    # posture); dev/sanity deployments turn them OFF for testing. When a
    # switch is OFF the bypass is logged loudly and stamped into the
    # response header meta so a bypassed record is never mistaken for a
    # legitimately-authorised one.
    #
    #  * signature_validation_enabled -> verify the DCI envelope signature
    #    (the partner's detached JWS over {header, message}). OFF = accept
    #    any/unsigned caller.
    #  * consent_enforcement_enabled  -> call the Consent Manager /validate
    #    for the embedded consent object and clamp returned fields to the
    #    effective data scopes. OFF = skip CM entirely, return ALL fields.
    signature_validation_enabled: bool = True
    consent_enforcement_enabled: bool = True

    # Every partner API call that returns or accepts data is signed (DCI search,
    # /ingest_data, activity append/correct, POST /partner/data_scopes) and
    # checked under signature_validation_enabled. GET /partner/data_scopes, the
    # data scope catalogue for Partner Management, is the one unsigned read and
    # is always served (see its controller).

    # /partner/documents: largest file, and most files or ids in one message.
    partner_document_max_bytes: int = 10 * 1024 * 1024
    partner_documents_max_per_message: int = 10

    # Crypto backend selector (openg2p-fastapi-common build_crypto_helper):
    #   "partner-mgmt" -> verify partner keys fetched from Partner Management
    #                     (GET {partner_mgmt_api_url}/keys/{reference_id}).
    #   "keymanager"   -> legacy Mosip Keymanager service (kept selectable,
    #                     not the default; we are not encrypting yet).
    #   "local"        -> seed keys, for tests.
    crypto_backend: str = "partner-mgmt"
    # Algorithms accepted on the partner's DCI envelope JWS. fastapi-common
    # defaults to "RS256" only; partners commonly use EdDSA/ES256, so widen it.
    crypto_allowed_algorithms: str = "EdDSA,ES256,RS256"
    partner_mgmt_api_url: str = ""  # e.g. http://commons-services-pm-partner-api
    # In-process TTL for partner lookups, including the async-search WebSub topic.
    # 0 falls through to the FastAPI cache default.
    partner_mgmt_cache_seconds: int = 1800

    # Consent Manager (PDP) — the /validate endpoint the registry (PEP) calls.
    consent_manager_url: str = ""  # e.g. http://consent-manager-partner-api
    consent_manager_timeout: float = 5.0
    # This registry's data-controller ID in the Consent Manager (e.g.
    # "social-registry"). Sent with every /validate so CM uses this registry's
    # grant in a consent that covers several registries.
    consent_data_controller: str = ""
    # A search without a consent: the registry asks the CM for the consent it
    # holds for the partner and the subject searched (an idtype-value search).
    # The CM matches subject ID types exactly: map the search's identifier
    # type to the consent's subject ID type. JSON in env, e.g.
    # {"UIN": "FAYDA_FAN"}; a type not listed is sent as is.
    consent_subject_id_types: dict[str, str] = {}

    # Summaries across subjects (an activity register's aggregates searched with
    # no subject_id, e.g. every worker's monthly attendance for a benefit run).
    # Off unless the registry operator lists the partner here: sender_id → the
    # data scopes it may receive (scope IDs from the data scope catalogue,
    # GET /partner/data_scopes; a bare name means this registry's scope).
    # There is no per-person consent for such a search, so these scopes
    # replace the Consent Manager's for it, at their current versions; the
    # signature is still verified. JSON in env, e.g.
    # {"benefits-system": ["crop-sown-registry.crop_season"]}.
    dci_bulk_aggregate_partners: dict[str, list[str]] = {}
    dci_bulk_aggregate_max_page_size: int = 500

    # Keymanager settings
    keymanager_api_base_url: str = ""
    keymanager_api_timeout: int = 10
    keymanager_api_domain: str = "AUTH"
    keymanager_ssl_verify: bool = False
    keymanager_auth_enabled: bool = False
    keymanager_auth_url: str = ""
    keymanager_auth_client_id: str = "openg2p-registry-partner"
    keymanager_auth_client_secret: str = ""
    keymanager_sign_app_id: str = "REGISTRY"
    keymanager_sign_ref_id: str = ""

    # OpenG2P Audit Manager integration
    # Both `audit_enabled=true` AND a non-empty `audit_manager_url` are
    # required to actually emit audits. Default = disabled / no-op.
    audit_enabled: bool = False
    audit_manager_url: str | None = None
    audit_timeout_seconds: float = 2.0
    audit_source: str = "/openg2p/registry-partner-api"
    audit_module: str = "registry-partner-api"

    # When true, also audit anonymous-looking calls that get rejected
    # (any non-2xx response without controller-supplied actor enrichment).
    # Captures attempted unauthorized partner access. Set to false to
    # revert to "audit only enriched calls" rule.
    audit_anonymous_failures: bool = True

