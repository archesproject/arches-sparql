import json

from django.test import SimpleTestCase
from rdflib import Graph, Literal, URIRef

from arches_sparql.rdf.postprocessors import GeosparqlPostProcessor

# these tests can be run from the command line via
# python manage.py test tests.test_postprocessors --settings="tests.test_settings"

_WKT_LITERAL_TYPE = URIRef("http://www.opengis.net/ont/geosparql#wktLiteral")
_EXAMPLE_SUBJECT = URIRef("http://example.org/resource")
_EXAMPLE_PREDICATE = URIRef("http://example.org/hasGeometry")


def _graph_with_literal(literal_string):
    graph = Graph()
    graph.add((_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE, Literal(literal_string)))
    return graph


class GeosparqlPostProcessorTests(SimpleTestCase):

    def setUp(self):
        self.processor = GeosparqlPostProcessor()

    def test_geojson_point_converted_to_wkt_literal(self):
        geojson = json.dumps({"type": "Point", "coordinates": [13.4, 52.5]})
        result_graph = self.processor(_graph_with_literal(geojson))

        literals = list(result_graph.objects(_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE))
        self.assertEqual(len(literals), 1)
        self.assertEqual(literals[0].datatype, _WKT_LITERAL_TYPE)
        self.assertIn("POINT", str(literals[0]).upper())

    def test_geojson_polygon_converted_to_wkt_literal(self):
        geojson = json.dumps(
            {
                "type": "Polygon",
                "coordinates": [
                    [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]
                ],
            }
        )
        result_graph = self.processor(_graph_with_literal(geojson))

        literals = list(result_graph.objects(_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE))
        self.assertEqual(len(literals), 1)
        self.assertEqual(literals[0].datatype, _WKT_LITERAL_TYPE)

    def test_plain_string_literal_passes_through_unchanged(self):
        result_graph = self.processor(_graph_with_literal("Some plain string value"))

        literals = list(result_graph.objects(_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE))
        self.assertEqual(len(literals), 1)
        self.assertEqual(str(literals[0]), "Some plain string value")
        self.assertIsNone(literals[0].datatype)

    def test_invalid_json_starting_with_brace_passes_through(self):
        result_graph = self.processor(_graph_with_literal("{ this is not valid JSON }"))

        literals = list(result_graph.objects(_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE))
        self.assertEqual(len(literals), 1)
        self.assertEqual(str(literals[0]), "{ this is not valid JSON }")

    def test_json_object_with_non_geojson_type_passes_through(self):
        non_geojson = json.dumps({"type": "SomeArbitraryType", "data": "something"})
        result_graph = self.processor(_graph_with_literal(non_geojson))

        literals = list(result_graph.objects(_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE))
        self.assertEqual(len(literals), 1)
        self.assertEqual(str(literals[0]), non_geojson)

    def test_multipoint_geojson_converted_to_wkt(self):
        geojson = json.dumps(
            {
                "type": "MultiPoint",
                "coordinates": [[13.4, 52.5], [14.0, 53.0]],
            }
        )
        result_graph = self.processor(_graph_with_literal(geojson))

        literals = list(result_graph.objects(_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE))
        self.assertEqual(len(literals), 1)
        self.assertEqual(literals[0].datatype, _WKT_LITERAL_TYPE)

    def test_feature_collection_with_single_feature_converted(self):
        geojson = json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [10.0, 20.0]},
                    }
                ],
            }
        )
        result_graph = self.processor(_graph_with_literal(geojson))

        literals = list(result_graph.objects(_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE))
        self.assertEqual(len(literals), 1)
        self.assertEqual(literals[0].datatype, _WKT_LITERAL_TYPE)

    def test_empty_feature_collection_passes_through(self):
        geojson = json.dumps({"type": "FeatureCollection", "features": []})
        result_graph = self.processor(_graph_with_literal(geojson))

        literals = list(result_graph.objects(_EXAMPLE_SUBJECT, _EXAMPLE_PREDICATE))
        self.assertEqual(len(literals), 1)
        self.assertEqual(str(literals[0]), geojson)

    def test_non_uri_triples_not_affected(self):
        graph = Graph()
        subject = URIRef("http://example.org/resource")
        name_predicate = URIRef("http://example.org/name")
        graph.add((subject, name_predicate, Literal("Unchanged name")))
        graph.add(
            (
                subject,
                _EXAMPLE_PREDICATE,
                Literal(json.dumps({"type": "Point", "coordinates": [0.0, 0.0]})),
            )
        )

        result_graph = self.processor(graph)

        name_literals = list(result_graph.objects(subject, name_predicate))
        self.assertEqual(str(name_literals[0]), "Unchanged name")
