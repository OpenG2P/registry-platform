"""Postgres identifier length helper used when auto-naming register indexes."""

from openg2p_registry_core.utils.pg_ident import pg_index_name


def test_pg_index_name_passes_through_short_names():
    name = "idx_g2p_register_individual_land_search_text_trigram"
    assert len(name) <= 63
    assert pg_index_name(name) == name


def test_pg_index_name_shortens_housing_and_services_trigram():
    # This name previously aborted migrate_database (IdentifierError > 63).
    name = "idx_g2p_register_household_housing_and_services_search_text_trigram"
    assert len(name) > 63
    shortened = pg_index_name(name)
    assert len(shortened) <= 63
    assert shortened != name
    # Stable across calls so recreate_all stays idempotent by name.
    assert pg_index_name(name) == shortened


def test_pg_index_name_shortens_history_and_intake_variants():
    for name in (
        "idx_g2p_register_history_household_housing_and_services_search_text_trigram",
        "idx_g2p_intake_form_household_housing_and_services_search_text_trigram",
        "idx_g2p_register_history_household_housing_and_services_export_active",
        "idx_g2p_intake_form_household_housing_and_services_export_active",
    ):
        assert len(pg_index_name(name)) <= 63
