from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="TriplestoreSyncLog",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("resourceinstanceid", models.UUIDField(db_index=True, unique=True)),
                ("graph_id", models.UUIDField(db_index=True)),
                ("queued_at", models.DateTimeField(auto_now_add=True)),
                ("synced_at", models.DateTimeField(blank=True, null=True)),
                (
                    "sync_status",
                    models.CharField(
                        choices=[
                            ("pending", "pending"),
                            ("pending_delete", "pending delete"),
                            ("synced", "synced"),
                            ("error", "error"),
                        ],
                        db_index=True,
                        default="pending",
                        max_length=20,
                    ),
                ),
                ("error_message", models.TextField(blank=True)),
            ],
            options={
                "app_label": "arches_sparql",
                "verbose_name": "triplestore sync log",
                "verbose_name_plural": "triplestore sync logs",
            },
        ),
    ]
