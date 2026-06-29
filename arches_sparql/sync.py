import logging
import traceback

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.timezone import now

from arches.app.models.models import ResourceInstance
from arches.app.models.system_settings import SystemSettings

from arches_sparql.triplestore import triplestore
from arches_sparql.models import TriplestoreSyncLog
from arches_sparql.rdf.serializer import ArchesSPARQLSerializer


logger = logging.getLogger("arches_sparql")

_SYSTEM_GRAPH_IDS = frozenset(
    {
        str(SystemSettings.SYSTEM_SETTINGS_RESOURCE_MODEL_ID),
        str(SystemSettings.RESOURCE_INSTANCE_ID),
    }
)


def enqueue_sync(resource_id: str) -> None:
    resource = ResourceInstance.objects.only("graph_id").filter(pk=resource_id).first()
    if resource is None:
        return

    graph_id = str(resource.graph_id)
    if graph_id in _SYSTEM_GRAPH_IDS:
        return

    if graph_id in {
        str(g) for g in getattr(settings, "ARCHES_SPARQL_EXCLUDE_GRAPH_IDS", [])
    }:
        return

    # Row-lock so two concurrent tile saves for the same resource can't both
    # decide "not pending" and enqueue duplicate tasks.
    with transaction.atomic():
        try:
            log = TriplestoreSyncLog.objects.select_for_update().get(
                resourceinstanceid=resource_id
            )
            already_pending = log.sync_status == "pending"

            if not already_pending:
                log.sync_status = "pending"
                log.graph_id = resource.graph_id
                log.save(update_fields=["sync_status", "graph_id"])

        except TriplestoreSyncLog.DoesNotExist:
            already_pending = False

            TriplestoreSyncLog.objects.create(
                resourceinstanceid=resource_id,
                sync_status="pending",
                graph_id=resource.graph_id,
            )

    if already_pending:
        return

    if getattr(settings, "CELERY_BROKER_URL", ""):
        from arches_sparql.tasks import sync_resource_task  # circular import

        sync_resource_task.delay(resource_id)
    else:
        sync_resource(resource_id)


def enqueue_delete(resource_id: str, graph_id: str) -> None:
    # Called after the ResourceInstance row is gone,  graph_id comes from the
    # pre_delete signal rather than a re-query.
    TriplestoreSyncLog.objects.update_or_create(
        resourceinstanceid=resource_id,
        defaults={"sync_status": "pending_delete", "graph_id": graph_id},
    )
    if getattr(settings, "CELERY_BROKER_URL", ""):
        from arches_sparql.tasks import sync_resource_task  # circular import

        sync_resource_task.delay(resource_id)
    else:
        sync_resource(resource_id)


def sync_resource_batch(resource_ids: list) -> None:
    sync_user = _load_sync_user()
    serializer = ArchesSPARQLSerializer()
    to_push = []

    for resource_id in resource_ids:
        resource = (
            ResourceInstance.objects.only(
                "resourceinstanceid", "graph_id", "descriptors"
            )
            .filter(pk=resource_id)
            .first()
        )

        if resource is None:
            log = TriplestoreSyncLog.objects.filter(
                resourceinstanceid=resource_id
            ).first()
            if log and log.sync_status == "pending_delete":
                try:
                    triplestore.delete_resource(resource_id)
                except Exception:
                    error_traceback = traceback.format_exc()
                    logger.error(
                        "Failed to delete named graph for resource %s:\n%s",
                        resource_id,
                        error_traceback,
                    )
                    TriplestoreSyncLog.objects.filter(
                        resourceinstanceid=resource_id
                    ).update(sync_status="error", error_message=error_traceback)
                    continue
            TriplestoreSyncLog.objects.filter(resourceinstanceid=resource_id).delete()
            continue

        try:
            rdf_bytes = serializer.serialize(
                resource_id, str(resource.graph_id), user=sync_user, resource=resource
            )
        except Exception:
            error_traceback = traceback.format_exc()
            logger.error(
                "Failed to serialize resource %s:\n%s", resource_id, error_traceback
            )
            TriplestoreSyncLog.objects.update_or_create(
                resourceinstanceid=resource_id,
                defaults={
                    "graph_id": resource.graph_id,
                    "sync_status": "error",
                    "error_message": error_traceback,
                },
            )
            continue

        to_push.append((resource_id, resource, rdf_bytes))

    if not to_push:
        return

    try:
        triplestore.sync_resources_batch([(rid, rdf) for rid, _, rdf in to_push])

        for resource_id, resource, _ in to_push:
            TriplestoreSyncLog.objects.update_or_create(
                resourceinstanceid=resource_id,
                defaults={
                    "graph_id": resource.graph_id,
                    "sync_status": "synced",
                    "synced_at": now(),
                    "error_message": "",
                },
            )

    except Exception:
        error_traceback = traceback.format_exc()
        for resource_id, resource, _ in to_push:
            logger.error(
                "Failed to sync resource %s:\n%s", resource_id, error_traceback
            )
            TriplestoreSyncLog.objects.update_or_create(
                resourceinstanceid=resource_id,
                defaults={
                    "graph_id": resource.graph_id,
                    "sync_status": "error",
                    "error_message": error_traceback,
                },
            )
        raise


def sync_resource(resource_id: str) -> None:
    resource = (
        ResourceInstance.objects.only("resourceinstanceid", "graph_id", "descriptors")
        .filter(pk=resource_id)
        .first()
    )

    if resource is None:
        log = TriplestoreSyncLog.objects.filter(resourceinstanceid=resource_id).first()
        if log and log.sync_status == "pending_delete":
            try:
                triplestore.delete_resource(resource_id)
            except Exception:
                error_traceback = traceback.format_exc()
                logger.error(
                    "Failed to delete named graph for resource %s:\n%s",
                    resource_id,
                    error_traceback,
                )
                TriplestoreSyncLog.objects.filter(
                    resourceinstanceid=resource_id
                ).update(sync_status="error", error_message=error_traceback)
                raise
        TriplestoreSyncLog.objects.filter(resourceinstanceid=resource_id).delete()
        return

    try:
        sync_user = _load_sync_user()
        rdf_bytes = ArchesSPARQLSerializer().serialize(
            resource_id, str(resource.graph_id), user=sync_user, resource=resource
        )
        triplestore.sync_resource(resource_id, rdf_bytes)

        TriplestoreSyncLog.objects.update_or_create(
            resourceinstanceid=resource_id,
            defaults={
                "graph_id": resource.graph_id,
                "sync_status": "synced",
                "synced_at": now(),
                "error_message": "",
            },
        )

    except Exception:
        error_traceback = traceback.format_exc()
        logger.error("Failed to sync resource %s:\n%s", resource_id, error_traceback)
        TriplestoreSyncLog.objects.update_or_create(
            resourceinstanceid=resource_id,
            defaults={
                "graph_id": resource.graph_id,
                "sync_status": "error",
                "error_message": error_traceback,
            },
        )
        raise


def _load_sync_user():
    user_id = getattr(settings, "ARCHES_SPARQL_SYNC_USER", None)
    if user_id is None:
        return None

    return get_user_model().objects.get(pk=user_id)
