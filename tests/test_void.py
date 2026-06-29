from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from arches_sparql.views.api.void import _fetch_triplestore_stats, _render_rdf

# these tests can be run from the command line via
# python manage.py test tests.test_void --settings="tests.test_settings"


class FetchTriplestoreStatsTests(SimpleTestCase):

    @patch(
        "arches_sparql.views.api.void.triplestore.query_endpoint_url",
        return_value="http://localhost:3030/test/sparql",
    )
    @patch("arches_sparql.views.api.void.requests.get")
    def test_parses_triple_count_from_response(self, mock_get, mock_url):
        total_response = MagicMock()
        total_response.ok = True
        total_response.json.return_value = {
            "results": {"bindings": [{"total": {"value": "42"}}]}
        }
        partitions_response = MagicMock()
        partitions_response.ok = True
        partitions_response.json.return_value = {"results": {"bindings": []}}
        mock_get.side_effect = [total_response, partitions_response]

        total_count, class_partitions = _fetch_triplestore_stats()

        self.assertEqual(total_count, "42")
        self.assertEqual(class_partitions, [])

    @patch(
        "arches_sparql.views.api.void.triplestore.query_endpoint_url",
        return_value="http://localhost:3030/test/sparql",
    )
    @patch("arches_sparql.views.api.void.requests.get")
    def test_parses_class_partitions_from_response(self, mock_get, mock_url):
        total_response = MagicMock()
        total_response.ok = True
        total_response.json.return_value = {"results": {"bindings": []}}
        partitions_response = MagicMock()
        partitions_response.ok = True
        partitions_response.json.return_value = {
            "results": {
                "bindings": [
                    {
                        "class": {
                            "value": "http://www.cidoc-crm.org/cidoc-crm/E22_Human-Made_Object"
                        },
                        "entities": {"value": "10"},
                    }
                ]
            }
        }
        mock_get.side_effect = [total_response, partitions_response]

        total_count, class_partitions = _fetch_triplestore_stats()

        self.assertEqual(len(class_partitions), 1)
        self.assertEqual(
            class_partitions[0]["class_uri"],
            "http://www.cidoc-crm.org/cidoc-crm/E22_Human-Made_Object",
        )
        self.assertEqual(class_partitions[0]["entities"], 10)

    @patch(
        "arches_sparql.views.api.void.triplestore.query_endpoint_url",
        return_value="http://localhost:3030/test/sparql",
    )
    @patch("arches_sparql.views.api.void.requests.get")
    def test_returns_none_count_when_triplestore_unavailable(self, mock_get, mock_url):
        mock_get.side_effect = Exception("Connection refused")

        total_count, class_partitions = _fetch_triplestore_stats()

        self.assertIsNone(total_count)
        self.assertEqual(class_partitions, [])

    @patch(
        "arches_sparql.views.api.void.triplestore.query_endpoint_url",
        return_value="http://localhost:3030/test/sparql",
    )
    @patch("arches_sparql.views.api.void.requests.get")
    def test_handles_non_ok_response_gracefully(self, mock_get, mock_url):
        error_response = MagicMock()
        error_response.ok = False
        mock_get.return_value = error_response

        total_count, class_partitions = _fetch_triplestore_stats()

        self.assertIsNone(total_count)
        self.assertEqual(class_partitions, [])


class RenderRdfTests(SimpleTestCase):

    def test_output_is_valid_rdf_xml(self):
        result = _render_rdf(
            namespace="http://example.org/",
            sparql_endpoint="http://example.org/api/sparql",
            total_triple_count="100",
            subsets=[{"title": "Buildings", "entities": 5}],
            class_partitions=[
                {"class_uri": "http://example.org/Building", "entities": 3}
            ],
            vocabularies=[],
        )
        self.assertIn('<?xml version="1.0"', result)
        self.assertIn("void#Dataset", result)

    def test_output_includes_triple_count(self):
        result = _render_rdf(
            namespace="http://example.org/",
            sparql_endpoint="http://example.org/api/sparql",
            total_triple_count="99",
            subsets=[],
            class_partitions=[],
            vocabularies=[],
        )
        self.assertIn(">99<", result)

    def test_output_omits_triple_count_when_none(self):
        result = _render_rdf(
            namespace="http://example.org/",
            sparql_endpoint="http://example.org/api/sparql",
            total_triple_count=None,
            subsets=[],
            class_partitions=[],
            vocabularies=[],
        )
        self.assertNotIn("void:triples", result)

    def test_special_characters_in_subset_title_are_escaped(self):
        result = _render_rdf(
            namespace="http://example.org/",
            sparql_endpoint="http://example.org/api/sparql",
            total_triple_count=None,
            subsets=[{"title": "Objects & Artefacts", "entities": 1}],
            class_partitions=[],
            vocabularies=[],
        )
        self.assertIn("Objects &amp; Artefacts", result)
        self.assertNotIn("Objects & Artefacts", result)

    def test_subset_entities_included(self):
        result = _render_rdf(
            namespace="http://example.org/",
            sparql_endpoint="http://example.org/api/sparql",
            total_triple_count=None,
            subsets=[{"title": "Monuments", "entities": 42}],
            class_partitions=[],
            vocabularies=[],
        )
        self.assertIn(">42<", result)
