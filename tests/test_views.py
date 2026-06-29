import uuid
from unittest.mock import MagicMock, patch

from django.test import TestCase

# these tests can be run from the command line via
# python manage.py test tests.test_views --settings="tests.test_settings"


class PermissionFilterTests(TestCase):
    """Unit tests for _filter_sparql_json_by_permissions.

    Pure logic tests — no HTTP, no URL routing, no auth middleware.
    """

    _NAMESPACE = "http://localhost:8000/"

    def _make_resource_binding(self, resource_uuid):
        return {
            "resource": {
                "type": "uri",
                "value": f"{self._NAMESPACE}resources/{resource_uuid}",
            }
        }

    def _run_filter(self, bindings, can_read=True):
        from arches_sparql.views.api.sparql import filter_results_by_permissions

        sparql_json = {
            "head": {"vars": ["resource"]},
            "results": {"bindings": bindings},
        }
        user = MagicMock()
        # (False, []) = blacklist mode, empty deny list → all resources accessible
        # (True, []) = whitelist mode, empty allow list → no resources accessible
        get_filtered_return = (False, []) if can_read else (True, [])
        with (
            patch(
                "arches_sparql.permissions.get_filtered_instances",
                return_value=get_filtered_return,
            ),
            patch("arches_sparql.permissions.settings") as mock_settings,
        ):
            mock_settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT = self._NAMESPACE
            return filter_results_by_permissions(user, sparql_json)

    def test_accessible_resource_passes_through(self):
        binding = self._make_resource_binding(str(uuid.uuid4()))
        result = self._run_filter([binding], can_read=True)
        self.assertEqual(len(result["results"]["bindings"]), 1)

    def test_inaccessible_resource_is_stripped(self):
        binding = self._make_resource_binding(str(uuid.uuid4()))
        result = self._run_filter([binding], can_read=False)
        self.assertEqual(len(result["results"]["bindings"]), 0)

    def test_multiple_bindings_filtered_independently(self):
        accessible_uuid = str(uuid.uuid4())
        restricted_uuid = str(uuid.uuid4())

        sparql_json = {
            "head": {"vars": ["resource"]},
            "results": {
                "bindings": [
                    self._make_resource_binding(accessible_uuid),
                    self._make_resource_binding(restricted_uuid),
                ]
            },
        }
        user = MagicMock()

        from arches_sparql.views.api.sparql import filter_results_by_permissions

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
        kept_value = result["results"]["bindings"][0]["resource"]["value"]
        self.assertIn(accessible_uuid, kept_value)

    def test_non_resource_uri_not_filtered(self):
        """URIs that are not Arches resource URIs pass through without a permission check."""
        from arches_sparql.views.api.sparql import filter_results_by_permissions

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
