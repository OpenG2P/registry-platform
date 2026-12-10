# ruff: noqa: E402
import logging

from .config import Settings

_config = Settings.get_config()

from openg2p_fastapi_common.app import Initializer as BaseInitializer
from openg2p_registry_core.app import Initializer as CoreInitializer
from openg2p_registry_extensions.app import Initializer as ExtensionsInitializer

from .controllers import (
    G2PChangeRequestCoreController,
    G2PIntakeFormDataController,
    G2PIntakeFormMetadataController,
    G2PRegisterChangerequestController,
    G2PRegisterDataController,
    G2PRegisterMetadataController,
    G2PRegisterSectionMetadataController,
    G2PRegisterTabMetadataController,
    VcIssuanceController,
    VcVerificationController,
)
from .helpers import RequestResponseHelper
from .services import (
    CredentialVerificationService,
    BeneficiaryAuthService,
    CertifyIssuanceService,
    IssuanceLogService,
    PdfRenderService,
    RegistryLookupService,
)

_logger = logging.getLogger(_config.logging_default_logger_name)


class Initializer(BaseInitializer):
    def initialize(self, **kwargs):
        RequestResponseHelper()
        G2PRegisterMetadataController().post_init()
        G2PRegisterTabMetadataController().post_init()
        G2PRegisterSectionMetadataController().post_init()
        G2PRegisterDataController().post_init()
        G2PRegisterChangerequestController().post_init()
        G2PChangeRequestCoreController().post_init()
        G2PIntakeFormMetadataController().post_init()
        G2PIntakeFormDataController().post_init()

        RegistryLookupService()
        BeneficiaryAuthService()
        CertifyIssuanceService()
        CredentialVerificationService()
        PdfRenderService()
        IssuanceLogService()

        # The feature switch inside the service. When off, the issuance routes
        # are never mounted — they are absent from the app and from the OpenAPI
        # document, rather than present and returning an error. That way a
        # deployment that has not opted in exposes no issuance surface at all.
        if _config.vc_issuance_enabled:
            VcIssuanceController().post_init()
            # Say which delivery channels are live. Paper and wallet are separate
            # switches on the same controller, and "issuance is enabled" alone
            # does not tell an operator whether a wallet download is possible.
            _logger.info(
                "VC issuance is ENABLED; agent portal issuance routes mounted "
                "(paper: yes, wallet: %s).",
                "yes" if _config.wallet_issuance_enabled else "no",
            )
        else:
            _logger.info(
                "VC issuance is DISABLED (registry_agent_portal_api_vc_issuance_enabled). "
                "No issuance routes are mounted."
            )

        # Verification is switched independently of issuance: checking a card
        # someone presents is a different act from creating one, and a
        # deployment may reasonably want only the first.
        if _config.vc_verification_enabled:
            VcVerificationController().post_init()
            _logger.info(
                "VC verification is ENABLED; agent portal verification routes mounted."
            )
        else:
            _logger.info(
                "VC verification is DISABLED "
                "(registry_agent_portal_api_vc_verification_enabled). "
                "No verification routes are mounted."
            )

    def migrate_database(self, args):
        _logger.info("Starting database migration")

        CoreInitializer().get_component().migrate_database(args)
        ExtensionsInitializer().get_component().migrate_database(args)

        _logger.info("Database migration completed")
