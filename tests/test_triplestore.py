import uuid
from unittest.mock import MagicMock

from django.test import TestCase, override_settings

from arches_sparql.triplestore import TriplestoreClient, TriplestoreError

# these tests can be run from the command line via
# python manage.py test tests.test_triplestore --settings="tests.test_settings"


@override_settings(
    ARCHES_SPARQL_TRIPLESTORE_URL="http://localhost:3030",
    ARCHES_SPARQL_DATASET="arches",
    ARCHES_NAMESPACE_FOR_DATA_EXPORT="http://localhost:8000/",
    ARCHES_SPARQL_TRIPLESTORE_USERNAME=None,
    ARCHES_SPARQL_TRIPLESTORE_PASSWORD=None,
    ARCHES_SPARQL_TRIPLESTORE_TOKEN=None,
    ARCHES_SPARQL_REQUEST_TIMEOUT=30,
)
class TriplestoreClientUrlTests(TestCase):
    def _make_client(self):
        return TriplestoreClient()

    def test_query_endpoint_url(self):
        client = self._make_client()
        self.assertEqual(
            client.query_endpoint_url(), "http://localhost:3030/arches/sparql"
        )

    def test_graph_store_url_embedded_in_named_graph_uri(self):
        client = self._make_client()
        resource_id = str(uuid.uuid4())
        named_graph = client._named_graph_uri(resource_id)
        self.assertEqual(
            named_graph,
            f"http://localhost:8000/resources/{resource_id}",
        )


@override_settings(
    ARCHES_SPARQL_TRIPLESTORE_URL="http://localhost:3030",
    ARCHES_SPARQL_DATASET="arches",
    ARCHES_NAMESPACE_FOR_DATA_EXPORT="http://localhost:8000/",
    ARCHES_SPARQL_TRIPLESTORE_USERNAME=None,
    ARCHES_SPARQL_TRIPLESTORE_PASSWORD=None,
    ARCHES_SPARQL_TRIPLESTORE_TOKEN=None,
    ARCHES_SPARQL_REQUEST_TIMEOUT=30,
)
class TriplestoreClientOperationsTests(TestCase):
    def _make_client_with_mock_session(self):
        client = TriplestoreClient()
        mock_session = MagicMock()
        client._local.session = mock_session
        return client, mock_session

    def test_sync_resource_sends_put_to_graph_store(self):
        client, mock_session = self._make_client_with_mock_session()
        resource_id = str(uuid.uuid4())
        rdf_bytes = (
            b"<http://example.org/s> <http://example.org/p> <http://example.org/o> ."
        )

        mock_session.put.return_value = MagicMock(ok=True)
        client.sync_resource(resource_id, rdf_bytes)

        mock_session.put.assert_called_once()
        call_args = mock_session.put.call_args
        self.assertEqual(call_args.args[0], "http://localhost:3030/arches/data")
        self.assertIn(resource_id, call_args.kwargs["params"]["graph"])
        self.assertEqual(call_args.kwargs["data"], rdf_bytes)
        self.assertEqual(
            call_args.kwargs["headers"]["Content-Type"], "application/n-triples"
        )

    def test_sync_resource_raises_on_error(self):
        client, mock_session = self._make_client_with_mock_session()
        resource_id = str(uuid.uuid4())

        mock_session.put.return_value = MagicMock(
            ok=False, status_code=503, text="Service Unavailable"
        )
        with self.assertRaises(TriplestoreError):
            client.sync_resource(resource_id, b"")

    def test_delete_resource_tolerates_404(self):
        client, mock_session = self._make_client_with_mock_session()
        resource_id = str(uuid.uuid4())

        mock_session.delete.return_value = MagicMock(ok=False, status_code=404)
        client.delete_resource(resource_id)  # must not raise

    def test_delete_resource_raises_on_server_error(self):
        client, mock_session = self._make_client_with_mock_session()
        resource_id = str(uuid.uuid4())

        mock_session.delete.return_value = MagicMock(
            ok=False, status_code=500, text="Internal Server Error"
        )
        with self.assertRaises(TriplestoreError):
            client.delete_resource(resource_id)

    def test_delete_resource_sends_correct_graph_param(self):
        client, mock_session = self._make_client_with_mock_session()
        resource_id = str(uuid.uuid4())

        mock_session.delete.return_value = MagicMock(ok=True)
        client.delete_resource(resource_id)

        call_args = mock_session.delete.call_args
        self.assertIn(resource_id, call_args.kwargs["params"]["graph"])

    def test_sync_rdm_graph_sends_turtle(self):
        client, mock_session = self._make_client_with_mock_session()
        turtle_bytes = b"@prefix skos: <http://www.w3.org/2004/02/skos/core#> ."

        mock_session.put.return_value = MagicMock(ok=True)
        client.sync_rdm_graph("http://example.org/scheme", turtle_bytes)

        call_args = mock_session.put.call_args
        self.assertEqual(call_args.kwargs["headers"]["Content-Type"], "text/turtle")
        self.assertEqual(call_args.kwargs["data"], turtle_bytes)


@override_settings(
    ARCHES_SPARQL_TRIPLESTORE_URL="http://localhost:3030",
    ARCHES_SPARQL_DATASET="arches",
    ARCHES_NAMESPACE_FOR_DATA_EXPORT="http://localhost:8000/",
    ARCHES_SPARQL_REQUEST_TIMEOUT=30,
)
class TriplestoreClientAuthTests(TestCase):
    @override_settings(
        ARCHES_SPARQL_TRIPLESTORE_USERNAME="admin",
        ARCHES_SPARQL_TRIPLESTORE_PASSWORD="secret",
        ARCHES_SPARQL_TRIPLESTORE_TOKEN=None,
    )
    def test_basic_auth_credentials_set_on_session(self):
        client = TriplestoreClient()
        self.assertEqual(client._session.auth, ("admin", "secret"))

    @override_settings(
        ARCHES_SPARQL_TRIPLESTORE_USERNAME=None,
        ARCHES_SPARQL_TRIPLESTORE_PASSWORD=None,
        ARCHES_SPARQL_TRIPLESTORE_TOKEN="my-bearer-token",
    )
    def test_bearer_token_set_on_session(self):
        client = TriplestoreClient()
        self.assertIn(
            "Bearer my-bearer-token", client._session.headers.get("Authorization", "")
        )

    @override_settings(
        ARCHES_SPARQL_TRIPLESTORE_USERNAME=None,
        ARCHES_SPARQL_TRIPLESTORE_PASSWORD=None,
        ARCHES_SPARQL_TRIPLESTORE_TOKEN=None,
    )
    def test_no_auth_when_no_credentials(self):
        client = TriplestoreClient()
        self.assertIsNone(client._session.auth)
        self.assertNotIn("Authorization", client._session.headers)
