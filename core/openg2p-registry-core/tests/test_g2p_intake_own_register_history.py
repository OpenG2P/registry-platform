"""Own-register UI sections that still need an intake history row."""

from types import SimpleNamespace

from openg2p_registry_core.services.g2p_intake_own_register_history import (
    select_own_register_history_sections,
)


def _section(section_id: str, section_register_id: str):
    return SimpleNamespace(section_id=section_id, section_register_id=section_register_id)


def test_header_on_the_ingested_register_is_selected_once_per_row_placement():
    header = _section("farmer_header_details_section", "farmer")
    selected = select_own_register_history_sections(
        [(header, "farmer_farmer_tab", "farmer")],
        inserted_register_ids={"farmer"},
        mapped_section_ids=set(),
    )
    assert selected == [(header, "farmer_farmer_tab", "farmer")]


def test_already_mapped_section_is_not_duplicated():
    personal = _section("farmer_farmer_personal_identification_section", "farmer")
    selected = select_own_register_history_sections(
        [(personal, "farmer_farmer_tab", "farmer")],
        inserted_register_ids={"farmer"},
        mapped_section_ids={personal.section_id},
    )
    assert selected == []


def test_section_whose_register_was_not_inserted_is_skipped():
    score = _section("household_computation_score", "score")
    selected = select_own_register_history_sections(
        [(score, "household_household_tab", "score")],
        inserted_register_ids={"farmer", "household"},
        mapped_section_ids=set(),
    )
    assert selected == []


def test_section_placed_on_a_different_register_ui_is_skipped():
    farmer_on_household = _section("household_farmer_personal_identification_section", "farmer")
    selected = select_own_register_history_sections(
        [(farmer_on_household, "household_farmer_tab", "household")],
        inserted_register_ids={"farmer"},
        mapped_section_ids=set(),
    )
    assert selected == []
