from django.apps import AppConfig


class ArchesSparqlConfig(AppConfig):
    name = "arches_sparql"
    verbose_name = "Arches SPARQL"
    is_arches_application = True

    def ready(self):
        from arches_sparql import checks  # noqa: F401
        from arches_sparql import signals  # noqa: F401
