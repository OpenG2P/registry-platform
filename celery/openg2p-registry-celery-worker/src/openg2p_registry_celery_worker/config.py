from openg2p_registry_extensions.config import Settings as ExtSettings
from pydantic_settings import SettingsConfigDict

from . import __version__


class Settings(ExtSettings):
    model_config = SettingsConfigDict(
        env_prefix="registry_celery_workers_", env_file=".env", extra="allow"
    )
    openapi_title: str = "OpenG2P Registry Celery Workers"
    openapi_description: str = """
        Celery workers for OpenG2P Registry
        ***********************************
        Further details goes here
        ***********************************
        """
    openapi_version: str = __version__

    # Registry Database
    db_username: str = "postgres"
    db_password: str = "postgres"
    db_hostname: str = "localhost"
    db_port: int = 5432
    db_dbname: str = "registrydb"

    # Celery Configuration
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_backend_url: str = "redis://localhost:6379/0"
    worker_queue: str = "celery_jobs_worker_queue"

    worker_max_attempts: int = 5

    # Enabled false makes that worker return without doing the work.
    # Ingest. change_request shares the ingest_data beat producer.
    ingest_data_worker_enabled: bool = True
    change_request_ingest_worker_enabled: bool = True
    ingest_data_classification_worker_enabled: bool = True
    ingest_data_transformation_worker_enabled: bool = True

    # Outgest
    outgest_data_transformation_worker_enabled: bool = True
    outgest_data_publish_worker_enabled: bool = True
    outgest_topic_register_worker_enabled: bool = True

    # Deduplication
    deduplication_register_worker_enabled: bool = True
    deduplication_change_request_worker_enabled: bool = True
    deduplication_intake_forms_vs_register_worker_enabled: bool = True
    deduplication_intake_forms_vs_intake_forms_worker_enabled: bool = True

    # Intake register ingest
    intake_form_register_ingest_worker_enabled: bool = True

    # Functional id
    functional_id_allocation_worker_enabled: bool = True
    functional_id_updation_worker_enabled: bool = True

    # Score
    score_compute_worker_enabled: bool = True
    completion_score_worker_enabled: bool = True

    # Import file
    import_file_process_worker_enabled: bool = True

    # Register export
    register_export_worker_enabled: bool = True
    export_batch_size: int = 2000
    export_worker_max_attempts: int = 3
    export_presigned_url_expiry_hours: int = 48
    export_files_prefix: str = "register-exports/"

    functional_id_generation_url: str = "http://functional-id-generation-service-url/v1"
    id_generation_allocation_path: str = "/idgenerator/{id_type}/id"
    id_generation_allocation_batch_path: str = "/idgenerator/{id_type}/ids"
    id_generation_updation_path: str = ""

    # Import File Configuration
    import_file_sender_id: str = "Staff Portal"
    import_file_signature: str = "signature"

    # Install-time sample activities (python -m openg2p_registry_celery_worker.load_activity_samples,
    # run by the chart's activity-samples hook Job): how long to wait for db-seed's
    # activity types to appear, and how often to look.
    activity_samples_wait_seconds: int = 600
    activity_samples_poll_seconds: int = 10
