"""History placements for register UI sections that share an ingested row.

Intake forms do not list every section on a register. A header, for example,
reads columns of the same live row but has no intake section of its own.
Version history filters by that section id, so ingest copies the live row
once for each such section that is not already covered by an intake mapping.

A section whose data register was not written by this submission is skipped.
That leaves score sections, which read another table, out of this copy.
"""

from __future__ import annotations

from sqlalchemy import select

from ..models import G2PRegisterSection, G2PRegisterUITabSection


def select_own_register_history_sections(
    placements: list[tuple],
    inserted_register_ids: set[str],
    mapped_section_ids: set[str],
) -> list[tuple]:
    """Keep placements whose data row was inserted and whose section is not mapped.

    Each placement is ``(section, tab_id, ui_register_id)``. The section is
    kept only when its UI register is the same register as its data row.
    """
    selected = []
    for section, tab_id, ui_register_id in placements:
        if section.section_register_id not in inserted_register_ids:
            continue
        if ui_register_id != section.section_register_id:
            continue
        if section.section_id in mapped_section_ids:
            continue
        selected.append((section, tab_id, ui_register_id))
    return selected


async def list_own_register_history_sections(
    session,
    inserted_register_ids: set[str],
    mapped_section_ids: set[str],
) -> list[tuple]:
    if not inserted_register_ids:
        return []

    rows = (
        await session.execute(
            select(
                G2PRegisterSection,
                G2PRegisterUITabSection.tab_id,
                G2PRegisterUITabSection.register_id,
            )
            .join(
                G2PRegisterUITabSection,
                G2PRegisterUITabSection.section_id == G2PRegisterSection.section_id,
            )
            .where(
                G2PRegisterUITabSection.register_id == G2PRegisterSection.section_register_id,
                G2PRegisterSection.section_register_id.in_(inserted_register_ids),
            )
            .order_by(
                G2PRegisterUITabSection.section_order.asc(),
                G2PRegisterSection.section_id.asc(),
            )
        )
    ).all()
    return select_own_register_history_sections(
        [(row[0], row[1], row[2]) for row in rows],
        inserted_register_ids,
        mapped_section_ids,
    )
