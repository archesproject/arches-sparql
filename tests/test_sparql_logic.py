import uuid
from unittest.mock import MagicMock, patch

from django.test import RequestFactory, SimpleTestCase

from arches_sparql.permissions import filter_results_by_permissions
from arches_sparql.views.api.sparql import SparqlQueryView

# these tests can be run from the command line via
# python manage.py test tests.test_sparql_logic --settings="tests.test_settings"


class SparqlQueryViewUpdateRejectionTests(SimpleTestCase):
    """Tests that the view rejects SPARQL Update requests via Content-Type."""

    def _make_post_request(self, content_type, body=""):
        factory = RequestFactory()
        request = factory.post("/sparql", data=body, content_type=content_type)
        request.user = MagicMock()
        return request

    def test_sparql_update_content_type_returns_400(self):
        request = self._make_post_request(
            "application/sparql-update",
            "INSERT DATA { <http://example.org/s> <http://example.org/p> 'v' }",
        )
        response = SparqlQueryView().post(request)
        self.assertEqual(response.status_code, 400)

    def test_sparql_query_content_type_calls_triplestore(self):
        request = self._make_post_request(
            "application/sparql-query",
            "SELECT * WHERE { ?s ?p ?o }",
        )
        mock_triplestore_response = MagicMock()
        mock_triplestore_response.ok = True
        mock_triplestore_response.headers = {
            "Content-Type": "application/sparql-results+json"
        }
        mock_triplestore_response.json.return_value = {"results": {"bindings": []}}
        request.user.is_superuser = True

        with patch(
            "arches_sparql.views.api.sparql.requests.get",
            return_value=mock_triplestore_response,
        ) as mock_get:
            SparqlQueryView()._handle_sparql_query(
                request, "SELECT * WHERE { ?s ?p ?o }"
            )

        mock_get.assert_called_once()

    def test_missing_query_returns_400(self):
        factory = RequestFactory()
        request = factory.post("/sparql", data={})
        request.user = MagicMock()
        response = SparqlQueryView().post(request)
        self.assertEqual(response.status_code, 400)

    def test_missing_get_query_returns_400(self):
        factory = RequestFactory()
        request = factory.get("/sparql")
        request.user = MagicMock()
        response = SparqlQueryView().get(request)
        self.assertEqual(response.status_code, 400)


class FilterResultsByPermissionsTests(SimpleTestCase):
    """Tests for filter_results_by_permissions() — strips result rows the user cannot access."""

    _NAMESPACE = "http://localhost:8000/"

    def _resource_result_row(self, resource_uuid):
        return {
            "resource": {
                "type": "uri",
                "value": f"{self._NAMESPACE}resources/{resource_uuid}",
            }
        }

    def _run_filter(self, result_rows, denied_ids=None):
        sparql_json = {
            "head": {"vars": ["resource"]},
            "results": {"bindings": result_rows},
        }
        user = MagicMock()
        with (
            patch(
                "arches_sparql.permissions.get_filtered_instances",
                return_value=(False, denied_ids or []),
            ),
            patch("arches_sparql.permissions.settings") as mock_settings,
        ):
            mock_settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT = self._NAMESPACE
            return filter_results_by_permissions(user, sparql_json)

    def test_accessible_resource_passes_through(self):
        resource_uuid = str(uuid.uuid4())
        result = self._run_filter(
            [self._resource_result_row(resource_uuid)], denied_ids=[]
        )
        self.assertEqual(len(result["results"]["bindings"]), 1)

    def test_inaccessible_resource_is_stripped(self):
        resource_uuid = str(uuid.uuid4())
        result = self._run_filter(
            [self._resource_result_row(resource_uuid)], denied_ids=[resource_uuid]
        )
        self.assertEqual(len(result["results"]["bindings"]), 0)

    def test_multiple_result_rows_filtered_independently(self):
        accessible_uuid = str(uuid.uuid4())
        restricted_uuid = str(uuid.uuid4())
        sparql_json = {
            "head": {"vars": ["resource"]},
            "results": {
                "bindings": [
                    self._resource_result_row(accessible_uuid),
                    self._resource_result_row(restricted_uuid),
                ]
            },
        }
        user = MagicMock()
        with (
            patch(
                "arches_sparql.permissions.get_filtered_instances",
                return_value=(False, [restricted_uuid]),
            ),
            patch("arches_sparql.permissions.settings") as mock_settings,
        ):
            mock_settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT = self._NAMESPACE
            result = filter_results_by_permissions(user, sparql_json)

        self.assertEqual(len(result["results"]["bindings"]), 1)
        self.assertIn(
            accessible_uuid, result["results"]["bindings"][0]["resource"]["value"]
        )

    def test_whitelist_mode_allows_only_listed_resources(self):
        allowed_uuid = str(uuid.uuid4())
        denied_uuid = str(uuid.uuid4())
        sparql_json = {
            "head": {"vars": ["resource"]},
            "results": {
                "bindings": [
                    self._resource_result_row(allowed_uuid),
                    self._resource_result_row(denied_uuid),
                ]
            },
        }
        user = MagicMock()
        with (
            patch(
                "arches_sparql.permissions.get_filtered_instances",
                return_value=(True, [allowed_uuid]),
            ),
            patch("arches_sparql.permissions.settings") as mock_settings,
        ):
            mock_settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT = self._NAMESPACE
            result = filter_results_by_permissions(user, sparql_json)

        self.assertEqual(len(result["results"]["bindings"]), 1)
        self.assertIn(
            allowed_uuid, result["results"]["bindings"][0]["resource"]["value"]
        )

    def test_non_resource_uri_passes_through_without_permission_check(self):
        sparql_json = {
            "head": {"vars": ["type"]},
            "results": {
                "bindings": [
                    {
                        "type": {
                            "type": "uri",
                            "value": "http://www.cidoc-crm.org/cidoc-crm/E22_Human-Made_Object",
                        }
                    }
                ]
            },
        }
        user = MagicMock()
        with (
            patch(
                "arches_sparql.permissions.get_filtered_instances"
            ) as mock_get_filtered,
            patch("arches_sparql.permissions.settings") as mock_settings,
        ):
            mock_settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT = self._NAMESPACE
            result = filter_results_by_permissions(user, sparql_json)

        mock_get_filtered.assert_not_called()
        self.assertEqual(len(result["results"]["bindings"]), 1)

    def test_literal_term_passes_through_without_permission_check(self):
        sparql_json = {
            "head": {"vars": ["label"]},
            "results": {
                "bindings": [{"label": {"type": "literal", "value": "Some label text"}}]
            },
        }
        user = MagicMock()
        with (
            patch(
                "arches_sparql.permissions.get_filtered_instances"
            ) as mock_get_filtered,
            patch("arches_sparql.permissions.settings") as mock_settings,
        ):
            mock_settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT = self._NAMESPACE
            result = filter_results_by_permissions(user, sparql_json)

        mock_get_filtered.assert_not_called()
        self.assertEqual(len(result["results"]["bindings"]), 1)

    def test_empty_result_rows_returns_empty(self):
        result = self._run_filter([])
        self.assertEqual(result["results"]["bindings"], [])
