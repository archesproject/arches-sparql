import json
import logging

import shapely.geometry
import shapely.wkt
from rdflib import Graph, Literal, RDF
from rdflib.namespace import GEO

logger = logging.getLogger("arches_sparql")
coverage_logger = logging.getLogger("arches_sparql.coverage")


class DatatypeGapAuditPostProcessor:
    """Warn when rdf:value is used — the signature of BaseDataType.to_rdf() fallback."""

    def __call__(self, graph: Graph) -> Graph:
        for subject, _, _ in graph.triples((None, RDF.value, None)):
            coverage_logger.debug(
                "rdf:value fallback detected for subject %s — "
                "a datatype's to_rdf() is returning a base-class JSON-string literal. "
                "Run `manage.py audit_rdf_coverage` to identify the datatype.",
                subject,
            )
        return graph


class GeosparqlPostProcessor:
    """Convert GeoJSON string literals to geo:wktLiteral (GeoSPARQL standard)."""

    def __call__(self, graph: Graph) -> Graph:
        replacements = []

        for subject, predicate, rdf_object in graph:
            if not isinstance(rdf_object, Literal):
                continue

            literal_string = str(rdf_object)

            try:
                parsed_geojson = json.loads(literal_string)
            except json.JSONDecodeError:
                continue

            try:
                shapely_geometry = self._geojson_to_shapely(parsed_geojson)
            except Exception:
                logger.debug(
                    "GeosparqlPostProcessor: failed to convert literal to WKT",
                    exc_info=True,
                )
                continue

            wkt_string = shapely.wkt.dumps(shapely_geometry)
            wkt_literal = Literal(wkt_string, datatype=GEO.wktLiteral)

            replacements.append((subject, predicate, rdf_object, wkt_literal))

        for subject, predicate, original_literal, wkt_literal in replacements:
            graph.remove((subject, predicate, original_literal))
            graph.add((subject, predicate, wkt_literal))

        return graph

    def _geojson_to_shapely(
        self, parsed_geojson: dict
    ) -> shapely.geometry.base.BaseGeometry:
        if parsed_geojson["type"] != "FeatureCollection":
            return shapely.geometry.shape(parsed_geojson)

        geojson_features = parsed_geojson.get("features", [])

        if not geojson_features:
            raise ValueError()

        if len(geojson_features) == 1:
            return shapely.geometry.shape(geojson_features[0]["geometry"])

        return shapely.geometry.GeometryCollection(
            [
                shapely.geometry.shape(feature["geometry"])
                for feature in geojson_features
            ]
        )


def get_post_processors():
    return [DatatypeGapAuditPostProcessor(), GeosparqlPostProcessor()]
