import logging
import threading

from django.conf import settings
from django.urls import reverse
from rdflib import ConjunctiveGraph, Graph, Literal, Namespace, RDF, RDFS, URIRef

from arches.app.models import models
from arches.app.utils.data_management.resources.formats.rdffile import RdfWriter
from arches.app.utils.permission_backend import get_nodegroups_by_perm

from arches_sparql.rdf.postprocessors import get_post_processors


_CONCEPT_TYPES = frozenset({"concept", "concept-list"})
_RESOURCE_INSTANCE_TYPES = frozenset({"resource-instance", "resource-instance-list"})
_POST_PROCESSORS = get_post_processors()

logger = logging.getLogger("arches_sparql")

_concept_values: dict = {}
_concept_identifiers: dict = {}
_schema_cache: dict = {}

_caches_lock = threading.Lock()
_caches_loaded = False


def _add_rdf_type(graph, domain_uri, ontology_class):
    if ontology_class:
        graph.add((domain_uri, RDF.type, URIRef(ontology_class)))


def warm_caches():
    global _caches_loaded

    with _caches_lock:
        if _caches_loaded:
            return

        logger.info("Warming caches (one-time setup)...")

        concept_values = {}
        for value_record in models.Value.objects.filter(
            valuetype__category="label"
        ).select_related("valuetype"):
            concept_values[str(value_record.pk)] = {
                "conceptid": str(value_record.concept_id),
                "value": value_record.value,
                "language": value_record.language_id or "",
            }
        _concept_values.update(concept_values)
        logger.info("  %s concept values loaded", f"{len(concept_values):,}")

        concept_identifiers = {}
        for value_record in models.Value.objects.filter(
            valuetype__category="identifiers"
        ):
            concept_identifiers.setdefault(str(value_record.concept_id), []).append(
                value_record.value
            )
        _concept_identifiers.update(concept_identifiers)
        logger.info("  %s concept identifiers loaded", f"{len(concept_identifiers):,}")

        _caches_loaded = True
        logger.info("Cache warm-up complete.")


class ArchesSPARQLSerializer(RdfWriter):

    def __init__(self):
        super().__init__(format="ntriples")

    def serialize(
        self, resource_id: str, graph_id: str, user=None, resource=None
    ) -> bytes:
        graph = self.get_graph(graph_id, [resource_id], user=user)
        if graph is None:
            return b""

        self._add_display_name(graph, resource_id, resource=resource)

        for processor in _POST_PROCESSORS:
            graph = processor(graph)

        return graph.serialize(format="ntriples").encode()

    def _add_display_name(self, graph, resource_id, resource=None):
        try:
            if resource is None:
                resource = models.ResourceInstance.objects.only("descriptors").get(
                    pk=resource_id
                )
            if not resource.descriptors:
                return

            namespace = settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT
            resource_uri = URIRef(f"{namespace}resources/{resource_id}")

            for lang_code, descriptor_dict in resource.descriptors.items():
                name = descriptor_dict.get("name")
                if name and name != "Undefined":
                    graph.add((resource_uri, RDFS.label, Literal(name, lang=lang_code)))

        except Exception:
            logger.debug(
                "_add_display_name failed for resource %s", resource_id, exc_info=True
            )

    def get_graph(self, graph_id, resourceinstanceids, user=None):
        self.graph_id = graph_id
        self.resourceinstances = {}

        queryset = models.TileModel.objects.filter(
            resourceinstance_id__in=resourceinstanceids
        ).select_related("parenttile", "nodegroup")

        if user:
            permitted_nodegroups = get_nodegroups_by_perm(user, "models.read_nodegroup")
            queryset = queryset.filter(nodegroup_id__in=permitted_nodegroups)

        for tile in queryset:
            self.resourceinstances.setdefault(tile.resourceinstance_id, []).append(tile)

        return self.get_rdf_graph()

    def get_rdf_graph(self):
        arches_namespace = Namespace(settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT)
        conjunctive_graph = ConjunctiveGraph()
        conjunctive_graph.bind("archesproject", arches_namespace, False)

        schema = self._load_schema(self.graph_id)

        for resourceinstanceid, tiles in self.resourceinstances.items():
            for edge in schema["rootedges"]:
                domain_node_uri = arches_namespace[str(edge.domainnode_id)]
                range_node_uri = arches_namespace[str(edge.rangenode_id)]
                self._add_edge_to_graph(
                    conjunctive_graph,
                    domain_node_uri,
                    range_node_uri,
                    edge,
                    None,
                    schema,
                )

            for tile in tiles:
                tile_schema = schema["subgraphs"][tile.nodegroup]

                for edge in tile_schema["edges"]:
                    domain_node_uri = arches_namespace[
                        f"tile/{tile.pk}/node/{edge.domainnode_id}"
                    ]
                    range_node_uri = arches_namespace[
                        f"tile/{tile.pk}/node/{edge.rangenode_id}"
                    ]
                    self._add_edge_to_graph(
                        conjunctive_graph,
                        domain_node_uri,
                        range_node_uri,
                        edge,
                        tile,
                        schema,
                    )

                incoming_edge = tile_schema["inedge"]
                if tile_schema["parentnode_nodegroup"] is None:
                    if incoming_edge.domainnode.istopnode:
                        domain_node_uri = arches_namespace[
                            reverse("resources", args=[resourceinstanceid]).lstrip("/")
                        ]
                    else:
                        domain_node_uri = arches_namespace[
                            str(incoming_edge.domainnode_id)
                        ]
                else:
                    domain_node_uri = arches_namespace[
                        f"tile/{tile.parenttile_id}/node/{incoming_edge.domainnode_id}"
                    ]

                range_node_uri = arches_namespace[
                    f"tile/{tile.pk}/node/{incoming_edge.rangenode_id}"
                ]
                self._add_edge_to_graph(
                    conjunctive_graph,
                    domain_node_uri,
                    range_node_uri,
                    incoming_edge,
                    tile,
                    schema,
                )

        return conjunctive_graph

    def _load_schema(self, graph_id):
        if graph_id in _schema_cache:
            return _schema_cache[graph_id]

        schema = {"rootedges": [], "subgraphs": {}, "nodedatatypes": {}}

        arches_graph = (
            models.GraphModel.objects.filter(pk=graph_id)
            .prefetch_related("node_set__nodegroup")
            .get()
        )

        nodegroups = set()
        top_node = None
        for node in arches_graph.node_set.all():
            schema["nodedatatypes"][str(node.nodeid)] = node.datatype
            if node.nodegroup:
                nodegroups.add(node.nodegroup)
            if node.istopnode:
                top_node = node

        all_graph_edges = list(
            models.Edge.objects.filter(domainnode__graph_id=graph_id).select_related(
                "domainnode__nodegroup",
                "rangenode__nodegroup",
            )
        )

        edges_by_domain_node_id = {}
        for edge in all_graph_edges:
            edges_by_domain_node_id.setdefault(edge.domainnode_id, []).append(edge)

        if top_node:
            for edge in self._collect_nodegroup_edges(
                top_node, edges_by_domain_node_id
            ):
                if edge.rangenode.nodegroup is None:
                    schema["rootedges"].append(edge)

        nodegroup_ids = {ng.pk for ng in nodegroups}

        edges_by_nodegroup = {}
        incoming_by_rangenode_id = {}
        for edge in all_graph_edges:
            domain_ng_id = edge.domainnode.nodegroup_id
            range_ng_id = edge.rangenode.nodegroup_id
            if domain_ng_id is not None and domain_ng_id == range_ng_id:
                edges_by_nodegroup.setdefault(edge.domainnode.nodegroup, []).append(
                    edge
                )
            if edge.rangenode_id in nodegroup_ids:
                incoming_by_rangenode_id[edge.rangenode_id] = edge

        for nodegroup in nodegroups:
            incoming_edge = incoming_by_rangenode_id.get(nodegroup.pk)
            if incoming_edge is None:
                continue
            schema["subgraphs"][nodegroup] = {
                "edges": edges_by_nodegroup.get(nodegroup, []),
                "inedge": incoming_edge,
                "parentnode_nodegroup": incoming_edge.domainnode.nodegroup,
            }

        _schema_cache[graph_id] = schema
        return schema

    def _collect_nodegroup_edges(self, start_node, edges_by_domain_node_id):
        nodegroup = start_node.nodegroup
        edges = []
        stack = [start_node]

        while stack:
            current_node = stack.pop()
            for edge in edges_by_domain_node_id.get(current_node.pk, []):
                if edge.rangenode.nodegroup == nodegroup:
                    edges.append(edge)
                    stack.append(edge.rangenode)

        return edges

    def _extract_tile_data(self, tile, edge):
        if tile is None:
            return None, None

        range_tile_data = tile.data.get(str(edge.rangenode_id))

        if str(edge.domainnode_id) in tile.data:
            domain_tile_data = tile.data[str(edge.domainnode_id)]
        elif (
            tile.parenttile is not None
            and str(edge.domainnode_id) in tile.parenttile.data
        ):
            domain_tile_data = tile.parenttile.data[str(edge.domainnode_id)]
        else:
            domain_tile_data = None

        return range_tile_data, domain_tile_data

    def _add_edge_to_graph(
        self, graph, domain_node_uri, range_node_uri, edge, tile, schema
    ):
        domain_datatype_name = schema["nodedatatypes"].get(str(edge.domainnode_id))
        domain_datatype = self.datatype_factory.get_instance(domain_datatype_name)
        if domain_datatype.is_a_literal_in_rdf():
            return

        range_datatype_name = schema["nodedatatypes"].get(str(edge.rangenode_id))
        range_tile_data, domain_tile_data = self._extract_tile_data(tile, edge)

        if range_datatype_name in _CONCEPT_TYPES:
            self._serialize_concept_edge(
                graph,
                domain_node_uri,
                domain_datatype,
                domain_tile_data,
                range_tile_data,
                edge,
            )
        elif range_datatype_name in _RESOURCE_INSTANCE_TYPES:
            self._serialize_resource_instance_edge(
                graph,
                domain_node_uri,
                domain_datatype,
                domain_tile_data,
                range_tile_data,
                edge,
            )
        else:
            range_datatype = self.datatype_factory.get_instance(range_datatype_name)
            self._serialize_generic_edge(
                graph,
                domain_node_uri,
                range_node_uri,
                edge,
                domain_datatype,
                range_datatype,
                domain_tile_data,
                range_tile_data,
                schema,
            )

    def _serialize_concept_edge(
        self,
        graph,
        domain_node_uri,
        domain_datatype,
        domain_tile_data,
        range_tile_data,
        edge,
    ):
        if not range_tile_data:
            return

        domain_uri = domain_datatype.get_rdf_uri(domain_node_uri, domain_tile_data, "d")

        if domain_uri is None:
            return

        _add_rdf_type(graph, domain_uri, edge.domainnode.ontologyclass)
        graph += self._build_concept_triples(domain_uri, range_tile_data, edge)

    def _serialize_resource_instance_edge(
        self,
        graph,
        domain_node_uri,
        domain_datatype,
        domain_tile_data,
        range_tile_data,
        edge,
    ):
        if not range_tile_data:
            return

        domain_uri = domain_datatype.get_rdf_uri(domain_node_uri, domain_tile_data, "d")
        if domain_uri is None:
            return

        _add_rdf_type(graph, domain_uri, edge.domainnode.ontologyclass)
        graph += self._build_resource_instance_triples(
            domain_uri, range_tile_data, edge
        )

    def _serialize_generic_edge(
        self,
        graph,
        domain_node_uri,
        range_node_uri,
        edge,
        domain_datatype,
        range_datatype,
        domain_tile_data,
        range_tile_data,
        schema,
    ):
        domain_uri = domain_datatype.get_rdf_uri(domain_node_uri, domain_tile_data, "d")
        range_uri = (
            None
            if range_datatype.collects_multiple_values()
            else range_datatype.get_rdf_uri(range_node_uri, range_tile_data, "r")
        )

        if range_uri is None and range_tile_data is None:
            return

        if domain_uri is None:
            if range_tile_data:
                self.logger.debug(
                    "Unable to return range value because domain is None, "
                    "re https://github.com/archesproject/arches/pull/9783/files"
                )
            return

        domain_uris = domain_uri if isinstance(domain_uri, list) else [domain_uri]
        for single_domain_uri in domain_uris:
            _add_rdf_type(graph, single_domain_uri, edge.domainnode.ontologyclass)
            edge_package = {
                "d_datatype": schema["nodedatatypes"].get(str(edge.domainnode_id)),
                "r_datatype": schema["nodedatatypes"].get(str(edge.rangenode_id)),
                "range_tile_data": range_tile_data,
                "domain_tile_data": domain_tile_data,
                "d_uri": single_domain_uri,
                "r_uri": range_uri,
            }
            try:
                graph += range_datatype.to_rdf(edge_package, edge)
            except Exception:
                self.logger.warning(
                    "to_rdf() raised for edge domain=%s range=%s datatype=%s — triple skipped",
                    edge.domainnode_id,
                    edge.rangenode_id,
                    schema["nodedatatypes"].get(str(edge.rangenode_id)),
                    exc_info=True,
                )

    def _resolve_concept_uri(self, value_uuid):
        if not value_uuid:
            return None

        value_uuid_str = str(value_uuid)
        data = _concept_values.get(value_uuid_str)

        if data is None:
            try:
                value_record = models.Value.objects.select_related("valuetype").get(
                    pk=value_uuid_str
                )
            except models.Value.DoesNotExist:
                return None

            if value_record.valuetype.category != "label":
                return None

            concept_id_str = str(value_record.concept_id)
            data = {
                "conceptid": concept_id_str,
                "value": value_record.value,
                "language": value_record.language_id or "",
            }
            _concept_values[value_uuid_str] = data
            _concept_identifiers[concept_id_str] = list(
                models.Value.objects.filter(
                    concept_id=concept_id_str, valuetype__category="identifiers"
                ).values_list("value", flat=True)
            )

        concept_id = data["conceptid"]
        preferred_schemes = getattr(settings, "PREFERRED_CONCEPT_SCHEMES", [])
        for external_uri in _concept_identifiers.get(concept_id, []):
            for scheme in preferred_schemes:
                if str(external_uri).startswith(scheme):
                    return URIRef(external_uri)

        return URIRef(
            f"{settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT}concepts/{concept_id}"
        )

    def _build_concept_triples(self, domain_uri, range_tile_data, edge):
        result_graph = Graph()
        value_uuids = (
            range_tile_data if isinstance(range_tile_data, list) else [range_tile_data]
        )

        for value_uuid in value_uuids:
            if not value_uuid:
                continue

            concept_uri = self._resolve_concept_uri(value_uuid)

            if concept_uri is None:
                continue

            label = _concept_values.get(str(value_uuid), {}).get("value", "")

            result_graph.add((domain_uri, URIRef(edge.ontologyproperty), concept_uri))

            if edge.rangenode.ontologyclass:
                result_graph.add(
                    (concept_uri, RDF.type, URIRef(edge.rangenode.ontologyclass))
                )
            if label:
                result_graph.add((concept_uri, RDFS.label, Literal(label)))

        return result_graph

    def _build_resource_instance_triples(self, domain_uri, range_tile_data, edge):
        result_graph = Graph()
        if not range_tile_data:
            return result_graph

        references = (
            range_tile_data if isinstance(range_tile_data, list) else [range_tile_data]
        )
        namespace = settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT

        for ref in references:
            resource_id = ref["resourceId"]
            if not resource_id:
                continue

            resource_uri = URIRef(f"{namespace}resources/{resource_id}")
            ontology_class = edge.rangenode.ontologyclass

            if ontology_class:
                result_graph.add((resource_uri, RDF.type, URIRef(ontology_class)))
            result_graph.add((domain_uri, URIRef(edge.ontologyproperty), resource_uri))

        return result_graph
