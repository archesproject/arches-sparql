from django.db import models
from django.utils.translation import gettext_lazy as _


class TriplestoreSyncLog(models.Model):
    resourceinstanceid = models.UUIDField(unique=True, db_index=True)
    graph_id = models.UUIDField(db_index=True)
    queued_at = models.DateTimeField(auto_now_add=True)
    synced_at = models.DateTimeField(null=True, blank=True)
    sync_status = models.CharField(
        max_length=20,
        choices=[
            ("pending", _("pending")),
            ("pending_delete", _("pending delete")),
            ("synced", _("synced")),
            ("error", _("error")),
        ],
        default="pending",
        db_index=True,
    )
    error_message = models.TextField(blank=True)

    class Meta:
        app_label = "arches_sparql"
        verbose_name = _("triplestore sync log")
        verbose_name_plural = _("triplestore sync logs")
