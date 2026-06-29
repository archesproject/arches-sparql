from django.core.management.base import BaseCommand
from django.utils.translation import gettext as _

from arches.app.datatypes.base import BaseDataType
from arches.app.datatypes.datatypes import DataTypeFactory
from arches.app.models.models import Node

from arches_sparql.sync import _SYSTEM_GRAPH_IDS


class Command(BaseCommand):
    help = _(
        "Audit RDF coverage for all node types across all installed graph models. "
        "Reports which datatypes use the base-class to_rdf() fallback "
        "(emitting rdf:value JSON-string literals instead of typed RDF)."
    )

    def handle(self, *args, **options):
        factory = DataTypeFactory()
        nodes = (
            Node.objects.select_related("graph")
            .exclude(graph_id__in=_SYSTEM_GRAPH_IDS)
            .order_by("graph__name", "alias")
        )

        has_gaps = False
        graph_label = _("Graph")
        node_label = _("Node")
        datatype_label = _("Datatype")
        status_label = _("Status")
        header = (
            f"{graph_label:30}  {node_label:30}  {datatype_label:25}  {status_label}"
        )
        self.stdout.write(header)
        self.stdout.write("-" * len(header))

        for node in nodes:
            try:
                datatype_instance = factory.get_instance(node.datatype)
            except Exception as exc:
                self.stdout.write(
                    f"{str(node.graph.name)[:30]:30}  "
                    f"{str(node.alias or node.nodeid)[:30]:30}  "
                    f"{node.datatype[:25]:25}  "
                    + _("ERROR loading datatype: {exc}").format(exc=exc)
                )
                has_gaps = True
                continue

            overrides_to_rdf = type(datatype_instance).to_rdf is not BaseDataType.to_rdf
            if overrides_to_rdf:
                status = _("OK")
            else:
                status = _("WARN base-class fallback (rdf:value JSON literal)")
                has_gaps = True

            self.stdout.write(
                f"{str(node.graph.name)[:30]:30}  "
                f"{str(node.alias or node.nodeid)[:30]:30}  "
                f"{node.datatype[:25]:25}  "
                f"{status}"
            )

        if has_gaps:
            self.stdout.write(
                "\n"
                + _(
                    "Some datatypes will produce rdf:value fallback literals. "
                    "These are synced as opaque JSON strings. "
                    "Override to_rdf() in the relevant datatype class to produce proper RDF."
                )
            )
        else:
            self.stdout.write(
                "\n"
                + _(
                    "All datatypes have to_rdf() implementations. Full RDF coverage confirmed."
                )
            )
