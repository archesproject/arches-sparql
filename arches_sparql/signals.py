import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver

from arches.app.models.models import ResourceInstance, TileModel

logger = logging.getLogger("arches_sparql")


@receiver(post_save, sender=TileModel, dispatch_uid="arches_sparql.tile_post_save")
def on_tile_saved(sender, instance, **kwargs):
    resource_id = str(instance.resourceinstance_id)
    transaction.on_commit(lambda: _enqueue(resource_id))


@receiver(post_delete, sender=TileModel, dispatch_uid="arches_sparql.tile_post_delete")
def on_tile_deleted(sender, instance, **kwargs):
    resource_id = str(instance.resourceinstance_id)
    transaction.on_commit(lambda: _enqueue(resource_id))


@receiver(
    pre_delete,
    sender=ResourceInstance,
    dispatch_uid="arches_sparql.resource_pre_delete",
)
def on_resource_pre_delete(sender, instance, **kwargs):
    resource_id = str(instance.pk)
    graph_id = str(instance.graph_id)
    transaction.on_commit(lambda: _enqueue_delete(resource_id, graph_id))


def _enqueue(resource_id: str) -> None:
    from arches_sparql.sync import enqueue_sync

    enqueue_sync(resource_id)


def _enqueue_delete(resource_id: str, graph_id: str) -> None:
    from arches_sparql.sync import enqueue_delete

    enqueue_delete(resource_id, graph_id)
