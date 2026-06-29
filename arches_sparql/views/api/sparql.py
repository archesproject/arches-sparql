from http import HTTPStatus

import requests
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import StreamingHttpResponse
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _

from arches.app.utils.response import JSONErrorResponse, JSONResponse
from arches.app.views.api.base import APIBase

from arches_sparql.permissions import filter_results_by_permissions
from arches_sparql.triplestore import triplestore


@method_decorator(login_required, name="dispatch")
class SparqlQueryView(APIBase):
    def get(self, request):
        query = request.GET.get("query", "")
        return self._handle_sparql_query(request, query)

    def post(self, request):
        if request.content_type == "application/sparql-update":
            return JSONErrorResponse(
                message=_("SPARQL Update queries are not permitted via this endpoint"),
                status=HTTPStatus.BAD_REQUEST,
            )
        if request.content_type == "application/sparql-query":
            query = request.body.decode()
        else:
            query = request.POST.get("query", "")
        return self._handle_sparql_query(request, query)

    def _handle_sparql_query(self, request, query):
        if not query:
            return JSONErrorResponse(
                message=_("Missing SPARQL query"), status=HTTPStatus.BAD_REQUEST
            )

        timeout = getattr(settings, "ARCHES_SPARQL_REQUEST_TIMEOUT", 60)
        accept_header = request.META.get(
            "HTTP_ACCEPT", "application/sparql-results+json"
        )
        if accept_header.strip() == "text/html":
            accept_header = "application/sparql-results+json"

        triplestore_response = requests.get(
            triplestore.query_endpoint_url(),
            params={"query": query},
            headers={"Accept": accept_header},
            stream=True,
            timeout=timeout,
        )

        if not triplestore_response.ok:
            return JSONErrorResponse(
                message=triplestore_response.text[:500],
                status=triplestore_response.status_code,
            )

        response_content_type = triplestore_response.headers.get(
            "Content-Type", "application/sparql-results+json"
        )

        if (
            not request.user.is_superuser
            and "application/sparql-results+json" in response_content_type
        ):
            filtered_json = filter_results_by_permissions(
                request.user, triplestore_response.json()
            )
            return JSONResponse(filtered_json)

        def stream_chunks():
            for chunk in triplestore_response.iter_content(chunk_size=8192):
                if chunk:
                    yield chunk

        return StreamingHttpResponse(
            stream_chunks(), content_type=response_content_type
        )
