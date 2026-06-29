from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.http import HttpResponse
from django.test import TestCase

# these tests can be run from the command line via
# python manage.py test tests.test_views_http --settings="tests.test_settings"


class SparqlQueryViewTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin = User.objects.get(username="admin")

    @patch("arches_sparql.views.api.sparql.requests.get")
    def test_get_with_select_query_returns_200(self, mock_get):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.headers = {"Content-Type": "application/sparql-results+json"}
        mock_response.iter_content.return_value = iter([b""])
        mock_get.return_value = mock_response
        self.client.force_login(self.admin)

        response = self.client.get(
            "/api/sparql",
            {"query": "SELECT ?subject WHERE { ?subject ?predicate ?object }"},
        )

        self.assertEqual(response.status_code, 200)
        mock_get.assert_called_once()

    @patch("arches_sparql.views.api.sparql.requests.get")
    def test_post_with_sparql_query_content_type_returns_200(self, mock_get):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.headers = {"Content-Type": "application/sparql-results+json"}
        mock_response.iter_content.return_value = iter([b""])
        mock_get.return_value = mock_response
        self.client.force_login(self.admin)

        response = self.client.post(
            "/api/sparql",
            data="SELECT ?subject WHERE { ?subject ?predicate ?object }",
            content_type="application/sparql-query",
        )

        self.assertEqual(response.status_code, 200)
        mock_get.assert_called_once()

    def test_get_without_query_returns_400(self):
        self.client.force_login(self.admin)

        response = self.client.get("/api/sparql")

        self.assertEqual(response.status_code, 400)


class SparqlExplorerViewTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin = User.objects.get(username="admin")

    @patch(
        "arches_sparql.views.sparql_explorer.SparqlExplorerView.get_context_data",
        return_value={},
    )
    @patch("arches_sparql.views.sparql_explorer.render")
    def test_get_authenticated_returns_200(self, mock_render, mock_context):
        mock_render.return_value = HttpResponse(status=200)
        self.client.force_login(self.admin)

        response = self.client.get("/sparql-explorer")

        self.assertEqual(response.status_code, 200)
        mock_render.assert_called_once()
        template_name = mock_render.call_args.args[1]
        self.assertEqual(template_name, "arches_sparql/sparql-explorer.htm")
