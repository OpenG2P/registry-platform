import importlib
import logging
from datetime import datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from openg2p_registry_core.interfaces import G2PIdGeneratorFactory
from openg2p_registry_core.models import (
    G2PFunctionalIdGenerationQueue,
    G2PRegisterDefinition,
)
from openg2p_registry_core.models.g2p_functional_id_generation_queue import (
    ProcessStatusEnum as FunctionalIdGenerationStatusEnum,
)

from ..app import celery_app
from ..config import Settings
from ..engine import Engine
from ..control import task_enabled

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)
_engine = Engine.get_engine()


@celery_app.task(name="functional_id_allocation_worker")
def functional_id_allocation_worker(queue_ids: list[str] | str):
    if not task_enabled():
        _logger.info("%s is disabled", "functional_id_allocation_worker")
        return
    if isinstance(queue_ids, str):
        queue_ids = [queue_ids]
    if not queue_ids:
        return
    _logger.info(
        f"Starting functional_id_allocation_worker for queue_ids: {queue_ids}"
    )
    session_maker = sessionmaker(bind=_engine, expire_on_commit=False)

    with session_maker() as session:
        queue_items: list[G2PFunctionalIdGenerationQueue] = []
        try:
            queue_items = (
                session.execute(
                    select(G2PFunctionalIdGenerationQueue).where(
                        G2PFunctionalIdGenerationQueue.queue_id.in_(queue_ids)
                    )
                )
                .scalars()
                .all()
            )
            if not queue_items:
                raise Exception(
                    "Functional ID generation queue items not found: "
                    + ", ".join(queue_ids)
                )

            register = session.get(
                G2PRegisterDefinition, queue_items[0].register_id
            )
            mnemonic = register.register_mnemonic
            register_class = _get_register_class(mnemonic)
            records = (
                session.execute(
                    select(register_class).where(
                        register_class.internal_record_id.in_(
                            [item.internal_record_id for item in queue_items]
                        )
                    )
                )
                .scalars()
                .all()
            )
            records_by_id = {
                record.internal_record_id: record for record in records
            }

            prepared = []
            for queue_item in queue_items:
                register_record = records_by_id[queue_item.internal_record_id]
                resolved_affix = _resolve_prefix_suffix(register_record, mnemonic)
                prepared.append((queue_item, register_record, resolved_affix))

            resolved_ids = _allocate_functional_record_ids(
                mnemonic.lower(), len(prepared)
            )
            for (queue_item, register_record, resolved_affix), resolved_id in zip(
                prepared, resolved_ids
            ):
                register_record.functional_record_id = (
                    f"{resolved_affix.prefix or ''}{resolved_id}"
                    f"{resolved_affix.suffix or ''}"
                )
                queue_item.resolved_id = resolved_id
                queue_item.resolved_prefix = resolved_affix.prefix
                queue_item.resolved_suffix = resolved_affix.suffix
                queue_item.id_allocation_status = (
                    FunctionalIdGenerationStatusEnum.COMPLETED.value
                )
                queue_item.id_updation_status = (
                    FunctionalIdGenerationStatusEnum.PENDING.value
                )
                queue_item.id_allocation_no_of_attempts += 1
                queue_item.id_allocation_latest_timestamp = datetime.now()
                queue_item.id_allocation_latest_error_code = None
                session.add(register_record)
                session.add(queue_item)
            session.commit()

        except Exception as e:
            _logger.error(
                "Error during processing functional_id_allocation_worker "
                f"for queue_ids {queue_ids}: {str(e)}"
            )
            session.rollback()

            for queue_item in queue_items:
                _record_allocation_failure(queue_item, str(e))
                session.add(queue_item)
            if queue_items:
                session.commit()

            raise e

        _logger.info(
            f"Completed functional_id_allocation_worker for queue_ids: {queue_ids}"
        )


def _record_allocation_failure(
    queue_item: G2PFunctionalIdGenerationQueue, error: str
) -> None:
    queue_item.id_allocation_no_of_attempts += 1
    queue_item.id_allocation_latest_timestamp = datetime.now()
    queue_item.id_allocation_latest_error_code = error
    if queue_item.id_allocation_no_of_attempts < _config.worker_max_attempts:
        queue_item.id_allocation_status = FunctionalIdGenerationStatusEnum.PENDING.value
    else:
        queue_item.id_allocation_status = FunctionalIdGenerationStatusEnum.FAILED.value


def _get_register_class(register_mnemonic: str):
    module = importlib.import_module("openg2p_registry_extensions.register_domain.models")
    implementation_class_name = f"G2PRegister{register_mnemonic}"
    return getattr(module, implementation_class_name)


def _resolve_prefix_suffix(register_record, register_mnemonic: str):
    id_generator_factory = G2PIdGeneratorFactory.get_component() or G2PIdGeneratorFactory()

    id_generator_service = id_generator_factory.get_id_generator()
    if not id_generator_service:
        raise Exception(
            f"No ID generator service found for register mnemonic: {register_mnemonic}"
        )

    return id_generator_service.generate_prefix_suffix(register_record, register_mnemonic)


def _allocate_functional_record_ids(id_type: str, count: int) -> list[str]:
    allocation_url = _build_functional_id_generation_url(id_type, count)
    try:
        response = httpx.post(
            allocation_url,
            timeout=30.0,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise Exception(
            _build_http_error_message(exc.response, allocation_url)
        ) from exc
    except httpx.HTTPError as exc:
        raise Exception(
            f"Functional ID allocation request failed for url: {allocation_url}: {str(exc)}"
        ) from exc

    response_json = response.json()
    response_body = response_json.get("response") or {}
    ids = response_body.get("ids") if isinstance(response_body, dict) else None
    if (
        not isinstance(ids, list)
        or len(ids) != count
        or not all(isinstance(value, str) and value for value in ids)
    ):
        raise Exception(
            "Functional ID generation response did not include "
            f"{count} ids for url: {allocation_url}"
        )
    return ids


def _build_functional_id_generation_url(
    register_mnemonic_lower: str, count: int
) -> str:
    allocation_path = _config.id_generation_allocation_batch_path.format(
        id_type=register_mnemonic_lower
    )
    base_url = (
        f"{_config.functional_id_generation_url.rstrip('/')}/"
        f"{allocation_path.lstrip('/')}"
    )
    return f"{base_url}?count={count}"


def _build_http_error_message(response: httpx.Response, allocation_url: str) -> str:
    error_code = None
    try:
        error_payload = response.json()
        errors = error_payload.get("errors") or []
        if errors and isinstance(errors, list):
            first_error = errors[0]
            if isinstance(first_error, dict):
                error_code = first_error.get("code") or first_error.get("errorCode")
            elif isinstance(first_error, str):
                error_code = first_error
    except ValueError:
        error_payload = None

    if error_code:
        return (
            f"Functional ID allocation failed with status {response.status_code} "
            f"and error code {error_code} for url: {allocation_url}"
        )

    return (
        f"Functional ID allocation failed with status {response.status_code} "
        f"for url: {allocation_url}: {response.text}"
    )
