import logging
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from openg2p_registry_core.models import G2PFunctionalIdGenerationQueue
from openg2p_registry_core.models.g2p_functional_id_generation_queue import (
    ProcessStatusEnum as FunctionalIdGenerationStatusEnum,
)

from ..app import celery_app
from ..config import Settings
from ..engine import Engine
from ..control import task_batch_size, task_enabled, task_limit
from ..utils import Workers

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)
_engine = Engine.get_engine()


@celery_app.task(name="functional_id_allocation_beat_producer")
def functional_id_allocation_beat_producer():
    if not task_enabled():
        _logger.info("%s is disabled", "functional_id_allocation_beat_producer")
        return
    _logger.info("Checking for pending functional ID allocation requests")
    session_maker = sessionmaker(bind=_engine, expire_on_commit=False)

    with session_maker() as session:
        pending_queue_items = (
            session.execute(
                select(G2PFunctionalIdGenerationQueue)
                .filter(
                    G2PFunctionalIdGenerationQueue.id_allocation_status
                    == FunctionalIdGenerationStatusEnum.PENDING.value
                )
                .limit(task_limit())
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )
        _logger.info(
            f"Found {len(pending_queue_items)} PENDING functional ID allocation requests"
        )

        grouped_queue_items: dict[str, list[G2PFunctionalIdGenerationQueue]] = defaultdict(
            list
        )
        for queue_item in pending_queue_items:
            _logger.info(
                f"Queueing functional ID allocation for queue_id: {queue_item.queue_id}"
            )
            queue_item.id_allocation_status = (
                FunctionalIdGenerationStatusEnum.PROCESSING.value
            )
            session.add(queue_item)
            grouped_queue_items[queue_item.register_id].append(queue_item)
        session.commit()

        batch_size = task_batch_size()
        for register_id, queue_items in grouped_queue_items.items():
            queue_ids = [queue_item.queue_id for queue_item in queue_items]
            if batch_size:
                chunks = [
                    queue_ids[start : start + batch_size]
                    for start in range(0, len(queue_ids), batch_size)
                ]
            else:
                chunks = [queue_ids]
            for chunk in chunks:
                celery_app.send_task(
                    Workers.FUNCTIONAL_ID_ALLOCATION_WORKER,
                    args=(chunk,),
                    queue=_config.worker_queue,
                )
                _logger.info(
                    f"Sent task to {Workers.FUNCTIONAL_ID_ALLOCATION_WORKER} "
                    f"for register_id: {register_id}, queue_ids: {chunk}"
                )

    _logger.info("Completed processing pending functional ID allocation requests")
