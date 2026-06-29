import logging

import requests
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.utils.decorators import method_decorator
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF, XSD

from arches.app.models.models import GraphModel, ResourceInstance
from arches.app.utils.response import JSONResponse as ArchesJSONResponse
from arches.app.views.api.base import APIBase

from arches_sparql.sync import _SYSTEM_GRAPH_IDS
from arches_sparql.triplestore import triplestore


logger = logging.getLogger("arches_sparql")

VOID = Namespace("http://rdfs.org/ns/void#")


@method_decorator(login_required, name="dispatch")
class VoidView(APIBase):
    def get(self, request):
        namespace = settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT
        sparql_endpoint = request.build_absolute_uri("/api/sparql")
        subsets = _fetch_subsets()
        total_triple_count, class_partitions = _fetch_triplestore_stats()
        vocabularies = settings.ARCHES_SPARQL_VOID_VOCABULARIES

        if "application/json" in request.META.get("HTTP_ACCEPT", ""):
            return ArchesJSONResponse(
                {
                    "dataset_uri": f"{namespace}void",
                    "sparql_endpoint": sparql_endpoint,
                    "void_endpoint": request.build_absolute_uri("/api/void"),
                    "vocabularies": vocabularies,
                    "triples": int(total_triple_count) if total_triple_count else None,
                    "subsets": subsets,
                    "class_partitions": class_partitions,
                }
            )

        return HttpResponse(
            _render_rdf(
                namespace,
                sparql_endpoint,
                total_triple_count,
                subsets,
                class_partitions,
                vocabularies,
            ),
            content_type="application/rdf+xml",
        )


def _fetch_subsets() -> list:
    subsets = []

    for graph_model in GraphModel.objects.exclude(graphid__in=_SYSTEM_GRAPH_IDS):
        resource_count = ResourceInstance.objects.filter(graph=graph_model).count()
        if resource_count:
            subsets.append({"title": str(graph_model.name), "entities": resource_count})

    return subsets


def _fetch_triplestore_stats() -> tuple:
    timeout = getattr(settings, "ARCHES_SPARQL_REQUEST_TIMEOUT", 60)
    query_url = triplestore.query_endpoint_url()
    total_triple_count = None
    class_partitions = []

    try:
        total_response = requests.get(
            query_url,
            params={
                "query": "SELECT (COUNT(*) AS ?total) WHERE { GRAPH ?g { ?s ?p ?o } }"
            },
            headers={"Accept": "application/sparql-results+json"},
            timeout=timeout,
        )

        if total_response.ok:
            result_rows = total_response.json().get("results", {}).get("bindings", [])
            if result_rows:
                raw_count = result_rows[0].get("total", {}).get("value", "")
                if raw_count:
                    total_triple_count = raw_count

        partitions_response = requests.get(
            query_url,
            params={
                "query": (
                    "SELECT ?class (COUNT(DISTINCT ?g) AS ?entities) WHERE {"
                    " GRAPH ?g { ?g a ?class } } GROUP BY ?class ORDER BY DESC(?entities)"
                )
            },
            headers={"Accept": "application/sparql-results+json"},
            timeout=timeout,
        )

        if partitions_response.ok:
            for result_row in (
                partitions_response.json().get("results", {}).get("bindings", [])
            ):
                class_uri = result_row.get("class", {}).get("value", "")
                entity_count = result_row.get("entities", {}).get("value", "")
                if class_uri and entity_count:
                    class_partitions.append(
                        {"class_uri": class_uri, "entities": int(entity_count)}
                    )

    except Exception:
        logger.warning("_fetch_triplestore_stats failed", exc_info=True)

    return total_triple_count, class_partitions


def _render_rdf(
    namespace,
    sparql_endpoint,
    total_triple_count,
    subsets,
    class_partitions,
    vocabularies,
) -> str:
    graph = Graph()
    graph.bind("void", VOID)
    graph.bind("dcterms", DCTERMS)

    dataset = URIRef(f"{namespace}void")
    graph.add((dataset, RDF.type, VOID.Dataset))
    graph.add((dataset, VOID.sparqlEndpoint, URIRef(sparql_endpoint)))

    for vocab_uri in vocabularies:
        graph.add((dataset, VOID.vocabulary, URIRef(vocab_uri)))

    if total_triple_count:
        graph.add(
            (
                dataset,
                VOID.triples,
                Literal(int(total_triple_count), datatype=XSD.integer),
            )
        )

    for subset in subsets:
        subset_node = BNode()
        graph.add((dataset, VOID.subset, subset_node))
        graph.add((subset_node, RDF.type, VOID.Dataset))
        graph.add((subset_node, DCTERMS.title, Literal(subset["title"])))
        graph.add(
            (
                subset_node,
                VOID.entities,
                Literal(subset["entities"], datatype=XSD.integer),
            )
        )

    for partition in class_partitions:
        partition_node = BNode()
        graph.add((dataset, VOID.classPartition, partition_node))
        graph.add((partition_node, RDF.type, VOID.Dataset))
        graph.add((partition_node, VOID["class"], URIRef(partition["class_uri"])))
        graph.add(
            (
                partition_node,
                VOID.entities,
                Literal(partition["entities"], datatype=XSD.integer),
            )
        )

    return graph.serialize(format="xml")
