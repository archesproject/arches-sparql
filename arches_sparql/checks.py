from django.core.checks import Error, Warning, register


@register()
def check_namespace(app_configs, **kwargs):
    from django.conf import settings

    namespace = getattr(settings, "ARCHES_NAMESPACE_FOR_DATA_EXPORT", "")
    if "localhost" in namespace or "127.0.0.1" in namespace:
        return [
            Warning(
                "ARCHES_NAMESPACE_FOR_DATA_EXPORT is set to a localhost address. "
                "All RDF resource URIs will be non-dereferenceable in production.",
                hint="Set PUBLIC_SERVER_ADDRESS to your actual public domain.",
                id="arches_sparql.W001",
            )
        ]
    return []


@register()
def check_triplestore_url(app_configs, **kwargs):
    from django.conf import settings

    if not getattr(settings, "ARCHES_SPARQL_TRIPLESTORE_URL", ""):
        return [
            Error(
                "ARCHES_SPARQL_TRIPLESTORE_URL is not configured.",
                hint="Add ARCHES_SPARQL_TRIPLESTORE_URL = 'http://host:port' to settings.",
                id="arches_sparql.E001",
            )
        ]
    return []
