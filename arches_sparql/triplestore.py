from threading import local

import requests
from django.conf import settings


class TriplestoreError(Exception):
    def __init__(self, status_code, body=""):
        self.status_code = status_code
        self.body = body
        super().__init__(f"Triplestore returned HTTP {status_code}: {body}")


class TriplestoreClient:
    def __init__(self):
        self._local = local()

    @property
    def _session(self) -> requests.Session:
        if not hasattr(self._local, "session"):
            session = requests.Session()
            username = getattr(settings, "ARCHES_SPARQL_TRIPLESTORE_USERNAME", None)
            password = getattr(settings, "ARCHES_SPARQL_TRIPLESTORE_PASSWORD", None)
            token = getattr(settings, "ARCHES_SPARQL_TRIPLESTORE_TOKEN", None)
            if username and password:
                session.auth = (username, password)
            elif token:
                session.headers["Authorization"] = f"Bearer {token}"
            self._local.session = session
        return self._local.session

    def _named_graph_uri(self, resource_id: str) -> str:
        namespace = settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT
        return f"{namespace}resources/{resource_id}"

    def _base_url(self) -> str:
        url = settings.ARCHES_SPARQL_TRIPLESTORE_URL.rstrip("/")
        dataset = settings.ARCHES_SPARQL_DATASET
        return f"{url}/{dataset}"

    def _graph_store_url(self) -> str:
        return f"{self._base_url()}/data"

    def _update_url(self) -> str:
        return f"{self._base_url()}/update"

    def sync_resources_batch(self, batch: list) -> None:
        if not batch:
            return
        timeout = getattr(settings, "ARCHES_SPARQL_REQUEST_TIMEOUT", 60)
        parts = []
        for resource_id, rdf_bytes in batch:
            named_graph_uri = self._named_graph_uri(resource_id)
            triples = rdf_bytes.decode("utf-8").strip()
            parts.append(
                f"DROP SILENT GRAPH <{named_graph_uri}>;"
                f"\nINSERT DATA {{ GRAPH <{named_graph_uri}> {{\n{triples}\n}} }}"
            )
        sparql_update = " ;\n".join(parts)
        response = self._session.post(
            self._update_url(),
            data=sparql_update.encode("utf-8"),
            headers={"Content-Type": "application/sparql-update"},
            timeout=timeout,
        )
        if not response.ok:
            raise TriplestoreError(response.status_code, response.text[:500])

    def sync_resource(self, resource_id: str, rdf_bytes: bytes) -> None:
        timeout = getattr(settings, "ARCHES_SPARQL_REQUEST_TIMEOUT", 60)
        response = self._session.put(
            self._graph_store_url(),
            params={"graph": self._named_graph_uri(resource_id)},
            data=rdf_bytes,
            headers={"Content-Type": "application/n-triples"},
            timeout=timeout,
        )
        if not response.ok:
            raise TriplestoreError(response.status_code, response.text[:500])

    def delete_resource(self, resource_id: str) -> None:
        timeout = getattr(settings, "ARCHES_SPARQL_REQUEST_TIMEOUT", 60)
        response = self._session.delete(
            self._graph_store_url(),
            params={"graph": self._named_graph_uri(resource_id)},
            timeout=timeout,
        )
        if not response.ok and response.status_code != 404:
            raise TriplestoreError(response.status_code, response.text[:500])

    def clear_all(self) -> None:
        timeout = getattr(settings, "ARCHES_SPARQL_REQUEST_TIMEOUT", 60)
        response = self._session.post(
            self._update_url(),
            data="DROP ALL",
            headers={"Content-Type": "application/sparql-update"},
            timeout=timeout,
        )
        if not response.ok:
            raise TriplestoreError(response.status_code, response.text[:500])

    def sync_rdm_graph(self, named_graph_uri: str, turtle_bytes: bytes) -> None:
        timeout = getattr(settings, "ARCHES_SPARQL_REQUEST_TIMEOUT", 60)
        response = self._session.put(
            self._graph_store_url(),
            params={"graph": named_graph_uri},
            data=turtle_bytes,
            headers={"Content-Type": "text/turtle"},
            timeout=timeout,
        )
        if not response.ok:
            raise TriplestoreError(response.status_code, response.text[:500])

    def query_endpoint_url(self) -> str:
        return f"{self._base_url()}/sparql"


triplestore = TriplestoreClient()
