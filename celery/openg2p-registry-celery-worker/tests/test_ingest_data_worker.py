import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException

from document_catalog import OTHER_PARTNER, OWN, OWN_TEMPLATE, PARTNER_ID, catalog_session

from openg2p_registry_celery_worker.tasks.ingest_data_worker import (
    _merge_section_records,
    _split_section_documents,
    _validate_transformed_data_json,
)

ingest_data_worker = importlib.import_module("openg2p_registry_celery_worker.tasks.ingest_data_worker")


class IngestDataWorkerTests(unittest.TestCase):
    def test_subject_sections_reuse_same_internal_record_id(self):
        subject_section = SimpleNamespace(
            section_register_id="farmer-register",
            is_list=False,
            section_mnemonic="farmer_personal",
        )
        later_subject_section = SimpleNamespace(
            section_register_id="farmer-register",
            is_list=False,
            section_mnemonic="farmer_location",
        )

        first_records = _merge_section_records(
            section=subject_section,
            subject_register_id="farmer-register",
            incoming_records=[{"first_name": "John"}],
            accumulated_records=[],
            accumulated_ids=[],
        )
        second_records = _merge_section_records(
            section=later_subject_section,
            subject_register_id="farmer-register",
            incoming_records=[{"address_line_1": "Village Road"}],
            accumulated_records=first_records,
            accumulated_ids=[first_records[0]["internal_record_id"]],
        )

        self.assertEqual(len(second_records), 1)
        self.assertEqual(
            second_records[0]["internal_record_id"],
            first_records[0]["internal_record_id"],
        )
        self.assertEqual(second_records[0]["first_name"], "John")
        self.assertEqual(second_records[0]["address_line_1"], "Village Road")

    def test_list_sections_append_new_rows_for_same_register(self):
        list_section = SimpleNamespace(
            section_register_id="land-register",
            is_list=True,
            section_mnemonic="land_basic",
        )
        later_list_section = SimpleNamespace(
            section_register_id="land-register",
            is_list=True,
            section_mnemonic="land_more",
        )

        first_records = _merge_section_records(
            section=list_section,
            subject_register_id="farmer-register",
            incoming_records=[{"acreage": 1}, {"acreage": 2}],
            accumulated_records=[],
            accumulated_ids=[],
        )
        second_records = _merge_section_records(
            section=later_list_section,
            subject_register_id="farmer-register",
            incoming_records=[{"soil_type": "clay"}, {"soil_type": "loam"}, {"soil_type": "sand"}],
            accumulated_records=first_records,
            accumulated_ids=[record["internal_record_id"] for record in first_records],
        )

        self.assertEqual(len(second_records), 3)
        self.assertEqual(second_records[0]["internal_record_id"], first_records[0]["internal_record_id"])
        self.assertEqual(second_records[1]["internal_record_id"], first_records[1]["internal_record_id"])
        self.assertEqual(second_records[0]["soil_type"], "clay")
        self.assertEqual(second_records[1]["soil_type"], "loam")
        self.assertEqual(second_records[2]["soil_type"], "sand")

    def test_validate_transformed_data_rejects_unknown_section_mnemonic(self):
        incoming_classified_data = SimpleNamespace(
            intake_form_id="form-1",
            register_id="farmer-register",
        )
        transformed_data = SimpleNamespace(
            transformed_data_json={"unknown_section": [{}]},
        )
        ordered_sections = [
            SimpleNamespace(
                section_mnemonic="farmer_personal",
                section_register_id="farmer-register",
                is_list=False,
            )
        ]

        with self.assertRaisesRegex(ValueError, "not present in intake form"):
            _validate_transformed_data_json(
                incoming_classified_data,
                transformed_data,
                ordered_sections,
            )

    def test_validate_transformed_data_requires_subject_section(self):
        incoming_classified_data = SimpleNamespace(
            intake_form_id="form-1",
            register_id="farmer-register",
        )
        transformed_data = SimpleNamespace(
            transformed_data_json={"land_section": [{"acreage": 1}]},
        )
        ordered_sections = [
            SimpleNamespace(
                section_mnemonic="land_section",
                section_register_id="land-register",
                is_list=True,
            )
        ]

        with self.assertRaisesRegex(ValueError, "must include at least one subject-register section"):
            _validate_transformed_data_json(
                incoming_classified_data,
                transformed_data,
                ordered_sections,
            )


if __name__ == "__main__":
    unittest.main()


class SplitSectionDocumentsTests(unittest.TestCase):
    def test_rows_without_documents_leave_section_documents_unchanged(self):
        rows, documents = _split_section_documents([{"first_name": "Abebe"}])

        self.assertEqual(rows, [{"first_name": "Abebe"}])
        self.assertIsNone(documents)

    def test_documents_are_removed_from_rows_and_merged_per_section(self):
        records = [
            {"acreage": 1, "documents": [{"document_id": "d1", "label": "Title deed"}]},
            {"acreage": 2, "documents": [
                {"document_id": "d1", "label": "Duplicate"},
                {"document_id": "d2", "label": "Survey map"},
            ]},
        ]

        rows, documents = _split_section_documents(records)

        self.assertEqual(rows, [{"acreage": 1}, {"acreage": 2}])
        self.assertEqual(
            [(d.document_id, d.label) for d in documents],
            [("d1", "Title deed"), ("d2", "Survey map")],
        )
        self.assertIn("documents", records[0])

    def test_empty_documents_list_clears_section_documents(self):
        rows, documents = _split_section_documents([{"acreage": 1, "documents": None}])

        self.assertEqual(rows, [{"acreage": 1}])
        self.assertEqual(documents, [])

    def test_document_without_label_is_rejected(self):
        with self.assertRaises(ValueError):
            _split_section_documents([{"documents": [{"document_id": "d1"}]}])


class SaveSectionsDocumentsTests(unittest.IsolatedAsyncioTestCase):
    """ADD: the documents a partner put on a section row attach to the intake section."""

    async def asyncSetUp(self):
        self.engine, self.session = await catalog_session(OWN, OTHER_PARTNER, OWN_TEMPLATE)
        self.addAsyncCleanup(self.engine.dispose)
        self.intake_service = SimpleNamespace(save_intake_form_submission_with_session=AsyncMock())
        patcher = patch.object(
            ingest_data_worker.G2PIntakeFormDataService, "get_component", return_value=self.intake_service
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    async def _save(self, document_id):
        section = SimpleNamespace(
            section_id="sec-attachments",
            section_register_id="household-register",
            is_list=False,
            section_mnemonic="household_attachment",
        )
        classified = SimpleNamespace(
            register_id="household-register", intake_form_id="form-1", partner_id=PARTNER_ID
        )
        transformed = {
            "household_attachment": [{"documents": [{"document_id": document_id, "label": "Consent form"}]}]
        }
        await ingest_data_worker._save_sections_async(
            "submission-1", classified, [section], transformed, session=self.session
        )

    async def test_uploaded_document_attaches_to_the_intake_section(self):
        await self._save("d-own")

        call = self.intake_service.save_intake_form_submission_with_session.await_args.kwargs
        self.assertEqual(call["section_id"], "sec-attachments")
        self.assertNotIn("documents", call["section_payload"][0])
        self.assertEqual([(d.document_id, d.label) for d in call["documents"]], [("d-own", "Consent form")])

    async def test_unknown_another_partners_or_template_document_is_rejected(self):
        for document_id in ("d-unknown", "d-other", "d-template"):
            with self.subTest(document_id=document_id):
                with self.assertRaises(G2PRegistryException) as raised:
                    await self._save(document_id)
                self.assertEqual(raised.exception.code, G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1])
        self.intake_service.save_intake_form_submission_with_session.assert_not_awaited()
