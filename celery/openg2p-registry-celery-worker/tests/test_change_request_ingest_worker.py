import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.models import G2PRegisterSection

from document_catalog import OTHER_PARTNER, OWN, PARTNER_ID, catalog_session

worker = importlib.import_module("openg2p_registry_celery_worker.tasks.change_request_ingest_worker")
SECTION = SimpleNamespace(section_mnemonic="household_attachment", section_register_id="reg-1")


class ChangeRequestPayloadDocumentsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine, self.session = await catalog_session(OWN, OTHER_PARTNER)
        get = self.session.get
        self.session.get = AsyncMock(
            side_effect=lambda model, key: SECTION if model is G2PRegisterSection else get(model, key)
        )
        patcher = patch.object(worker, "_resolve_tab_id_for_section", AsyncMock(return_value="tab-1"))
        patcher.start()
        self.addAsyncCleanup(self.engine.dispose)
        self.addCleanup(patcher.stop)

    async def _build(self, row):
        classified = SimpleNamespace(
            internal_record_id="rec-1", section_id="sec-1", register_id="reg-1", partner_id=PARTNER_ID
        )
        enriched = SimpleNamespace(transformed_data_json={"household_attachment": [row]})
        return await worker._build_change_request_payload_async(self.session, classified, enriched)

    async def test_partners_own_document_is_kept_on_the_change(self):
        payload = await self._build({"remarks": "x", "documents": [{"document_id": "d-own", "label": "Consent"}]})

        change = payload.change_payload[0]
        self.assertEqual([(d.document_id, d.label) for d in change.documents], [("d-own", "Consent")])
        self.assertEqual(change.internal_record_id, "rec-1")

    async def test_unknown_document_id_is_rejected(self):
        with self.assertRaises(G2PRegistryException) as raised:
            await self._build({"documents": [{"document_id": "d-unknown", "label": "Consent"}]})
        self.assertEqual(raised.exception.code, G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1])

    async def test_another_partners_document_is_rejected(self):
        with self.assertRaises(G2PRegistryException) as raised:
            await self._build({"documents": [{"document_id": "d-other", "label": "Consent"}]})
        self.assertEqual(raised.exception.code, G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1])

    async def test_rows_without_documents_have_none(self):
        payload = await self._build({"remarks": "x"})

        self.assertIsNone(payload.change_payload[0].documents)


if __name__ == "__main__":
    unittest.main()
