from celery import shared_task

from arches_sparql.sync import sync_resource


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def sync_resource_task(self, resource_id: str):
    try:
        sync_resource(resource_id)
    except Exception as exception:
        raise self.retry(exc=exception)
