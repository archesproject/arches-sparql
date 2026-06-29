import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import timedelta

from arches.app.models.concept import Concept
from arches.app.models.models import (
    Concept as ConceptModel,
    GraphModel,
    ResourceInstance,
)
from arches.app.utils.skos import SKOSWriter
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils.translation import gettext as _

from arches_sparql.triplestore import triplestore
from arches_sparql.models import TriplestoreSyncLog
from arches_sparql.rdf.serializer import warm_caches
from arches_sparql.sync import _SYSTEM_GRAPH_IDS, sync_resource, sync_resource_batch

_QUEUE_DEPTH_MULTIPLIER = 10


class Command(BaseCommand):
    help = _("Sync Arches resource data to the configured SPARQL triplestore.")

    def add_arguments(self, parser):
        default_workers = getattr(settings, "ARCHES_SPARQL_SYNC_WORKERS", 8)
        default_batch_size = getattr(settings, "ARCHES_SPARQL_SYNC_BATCH_SIZE", 40)

        scope = parser.add_mutually_exclusive_group(required=True)
        scope.add_argument(
            "--all",
            action="store_true",
            dest="sync_all",
            help=_("Re-sync every non-system resource."),
        )
        scope.add_argument(
            "--unsynced",
            action="store_true",
            help=_(
                "Sync resources with no log entry or status=pending/error. Run this after any bulk ETL import."
            ),
        )
        scope.add_argument(
            "--resource-type",
            metavar="SLUG",
            help=_("Sync all resources belonging to a graph model (by slug)."),
        )
        scope.add_argument(
            "--resource-id",
            metavar="UUID",
            help=_("Sync a single resource by UUID."),
        )
        scope.add_argument(
            "--rdm",
            action="store_true",
            help=_("Sync all RDM concepts as SKOS to a dedicated named graph."),
        )
        scope.add_argument(
            "--clear",
            action="store_true",
            help=_("Drop all named graphs from the triplestore without re-syncing."),
        )
        parser.add_argument(
            "--workers",
            type=int,
            default=default_workers,
            metavar="N",
            help=_("Thread pool size (default: {worker_count}).").format(
                worker_count=default_workers
            ),
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=default_batch_size,
            metavar="N",
            help=_(
                "Resources per SPARQL Update transaction (default: {batch_size})."
            ).format(batch_size=default_batch_size),
        )

    def handle(self, *args, **options):
        if not getattr(settings, "ARCHES_SPARQL_TRIPLESTORE_URL", ""):
            raise CommandError(
                _(
                    "ARCHES_SPARQL_TRIPLESTORE_URL is not configured. "
                    "Add it to your settings before running this command."
                )
            )

        if options["rdm"]:
            self._sync_rdm()
            return

        if options["clear"]:
            self.stdout.write(_("Clearing triplestore ..."))
            triplestore.clear_all()
            self.stdout.write(_("Triplestore cleared."))
            return

        if options["resource_id"]:
            self.stdout.write(
                _("Syncing resource {resource_id} ...").format(
                    resource_id=options["resource_id"]
                )
            )
            sync_resource(options["resource_id"])
            self.stdout.write(_("Done."))
            return

        warm_caches()

        if options["sync_all"]:
            self.stdout.write(_("Clearing triplestore ..."))
            triplestore.clear_all()
            self.stdout.write(_("Triplestore cleared."))

        resource_ids, total_resource_count = self._get_resources(options)
        resource_label = (
            _("{resource_count:,} resources").format(
                resource_count=total_resource_count
            )
            if total_resource_count
            else _("resources")
        )
        self.stdout.write(
            _("Syncing {resource_label} with {worker_count} workers ...").format(
                resource_label=resource_label, worker_count=options["workers"]
            )
        )

        self._sync_batch(
            resource_ids,
            workers=options["workers"],
            total=total_resource_count,
            batch_size=options["batch_size"],
        )

    def _get_resources(self, options):
        if options["sync_all"]:
            queryset = ResourceInstance.objects.exclude(graph_id__in=_SYSTEM_GRAPH_IDS)
            resource_id_generator = (
                str(resource.resourceinstanceid)
                for resource in queryset.only("resourceinstanceid").iterator(
                    chunk_size=500
                )
            )
            return resource_id_generator, queryset.count()

        if options["unsynced"]:
            already_synced_ids = frozenset(
                str(resource_id)
                for resource_id in TriplestoreSyncLog.objects.filter(
                    sync_status="synced"
                ).values_list("resourceinstanceid", flat=True)
            )
            queryset = ResourceInstance.objects.exclude(graph_id__in=_SYSTEM_GRAPH_IDS)
            resource_id_generator = (
                str(resource.resourceinstanceid)
                for resource in queryset.only("resourceinstanceid").iterator(
                    chunk_size=500
                )
                if str(resource.resourceinstanceid) not in already_synced_ids
            )
            total_resource_count = max(
                0,
                queryset.count()
                - TriplestoreSyncLog.objects.filter(sync_status="synced").count(),
            )
            return resource_id_generator, total_resource_count

        if options["resource_type"]:
            slug = options["resource_type"]

            try:
                graph_model = GraphModel.objects.get(slug=slug)
            except GraphModel.DoesNotExist:
                raise CommandError(
                    _("No graph model found with slug '{slug}'.").format(slug=slug)
                )

            if str(graph_model.graphid) in _SYSTEM_GRAPH_IDS:
                raise CommandError(
                    _(
                        "Graph model '{slug}' is a system graph and cannot be synced."
                    ).format(slug=slug)
                )

            queryset = ResourceInstance.objects.filter(graph=graph_model)
            resource_id_generator = (
                str(resource.resourceinstanceid)
                for resource in queryset.only("resourceinstanceid").iterator(
                    chunk_size=500
                )
            )
            return resource_id_generator, queryset.count()

    def _sync_batch(self, resource_ids, workers, total=None, batch_size=20):
        self._synced_count = 0
        self._error_count = 0
        self._in_flight = {}
        self._total = total
        self._start_time = time.monotonic()
        self._last_progress_at = self._start_time
        max_in_flight = workers * _QUEUE_DEPTH_MULTIPLIER

        def run_sync(batch):
            try:
                sync_resource_batch(batch)
            finally:
                connection.close()

        def submit(batch):
            while len(self._in_flight) >= max_in_flight:
                self._drain_completed()
            self._in_flight[pool.submit(run_sync, batch)] = batch

        with ThreadPoolExecutor(max_workers=workers) as pool:
            current_batch = []
            for resource_id in resource_ids:
                current_batch.append(resource_id)
                if len(current_batch) >= batch_size:
                    submit(current_batch)
                    current_batch = []
            if current_batch:
                submit(current_batch)
            while self._in_flight:
                self._drain_completed()

        elapsed_seconds = time.monotonic() - self._start_time

        self.stdout.write(
            _(
                "Done. {synced_count:,} synced, {error_count} errors in {duration}."
            ).format(
                synced_count=self._synced_count,
                error_count=self._error_count,
                duration=str(timedelta(seconds=int(elapsed_seconds))),
            )
        )

        if self._error_count:
            self.stdout.write(
                _(
                    "Inspect errors via the Django shell: TriplestoreSyncLog.objects.filter(sync_status='error')"
                )
            )

    def _print_progress(self):
        current_time = time.monotonic()
        processed_count = self._synced_count + self._error_count
        not_at_end = self._total is None or processed_count < self._total

        if (
            current_time - self._last_progress_at < 2.0
            and processed_count > 0
            and not_at_end
        ):
            return

        self._last_progress_at = current_time
        elapsed_seconds = current_time - self._start_time
        resources_per_second = (
            processed_count / elapsed_seconds if elapsed_seconds > 0 else 0
        )

        if self._total:
            percent_complete = processed_count * 100 // self._total
            estimated_time_remaining = (
                str(
                    timedelta(
                        seconds=int(
                            (self._total - processed_count) / resources_per_second
                        )
                    )
                )
                if processed_count > 0
                else "?"
            )
            print(
                _(
                    "  {processed_count:,}/{total:,} ({percent_complete}%)  {in_flight_count} running  {error_count} err  {resources_per_second:.1f}/s  ETA {estimated_time_remaining}"
                ).format(
                    processed_count=processed_count,
                    total=self._total,
                    percent_complete=percent_complete,
                    in_flight_count=len(self._in_flight),
                    error_count=self._error_count,
                    resources_per_second=resources_per_second,
                    estimated_time_remaining=estimated_time_remaining,
                ),
                flush=True,
            )
        else:
            print(
                _(
                    "  {processed_count:,} done  {in_flight_count} running  {error_count} err  {resources_per_second:.1f}/s"
                ).format(
                    processed_count=processed_count,
                    in_flight_count=len(self._in_flight),
                    error_count=self._error_count,
                    resources_per_second=resources_per_second,
                ),
                flush=True,
            )

    def _drain_completed(self):
        completed_futures, _pending_futures = wait(
            list(self._in_flight.keys()), timeout=5.0, return_when=FIRST_COMPLETED
        )

        for future in completed_futures:
            batch = self._in_flight.pop(future)
            try:
                future.result()
                self._synced_count += len(batch)
            except Exception as exception:
                self._error_count += len(batch)
                self.stderr.write(
                    _("ERROR syncing batch of {count} resources: {exception}").format(
                        count=len(batch), exception=exception
                    )
                )

        self._print_progress()

    def _sync_rdm(self):
        self.stdout.write(_("Loading concept schemes ..."))
        concept_schemes = [
            Concept().get(
                id=concept_record.pk,
                include_subconcepts=True,
                include_parentconcepts=False,
                include_relatedconcepts=True,
                depth_limit=None,
                up_depth_limit=None,
            )
            for concept_record in ConceptModel.objects.filter(nodetype="ConceptScheme")
        ]

        if not concept_schemes:
            self.stdout.write(_("No concept schemes found."))
            return

        self.stdout.write(
            _("Serializing {scheme_count} concept scheme(s) ...").format(
                scheme_count=len(concept_schemes)
            )
        )
        serialized = SKOSWriter().write(concept_schemes, format="turtle")
        turtle_bytes = (
            serialized.encode() if isinstance(serialized, str) else serialized
        )

        named_graph_uri = f"{settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT}rdm/"
        self.stdout.write(_("Pushing to {uri} ...").format(uri=named_graph_uri))
        triplestore.sync_rdm_graph(named_graph_uri, turtle_bytes)
        self.stdout.write(_("RDM sync complete."))
