from django.test import SimpleTestCase, override_settings

from arches_sparql.checks import check_namespace, check_triplestore_url

# these tests can be run from the command line via
# python manage.py test tests.test_checks --settings="tests.test_settings"


class CheckNamespaceTests(SimpleTestCase):

    @override_settings(ARCHES_NAMESPACE_FOR_DATA_EXPORT="http://localhost:8000/")
    def test_localhost_namespace_returns_warning(self):
        issues = check_namespace(None)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].id, "arches_sparql.W001")

    @override_settings(ARCHES_NAMESPACE_FOR_DATA_EXPORT="http://127.0.0.1:8000/")
    def test_loopback_ip_namespace_returns_warning(self):
        issues = check_namespace(None)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].id, "arches_sparql.W001")

    @override_settings(
        ARCHES_NAMESPACE_FOR_DATA_EXPORT="https://collection.example.org/"
    )
    def test_production_namespace_returns_no_issues(self):
        self.assertEqual(check_namespace(None), [])

    @override_settings(ARCHES_NAMESPACE_FOR_DATA_EXPORT="")
    def test_empty_namespace_returns_no_issues(self):
        self.assertEqual(check_namespace(None), [])


class CheckTriplestoreUrlTests(SimpleTestCase):

    @override_settings(ARCHES_SPARQL_TRIPLESTORE_URL="")
    def test_empty_triplestore_url_returns_warning(self):
        issues = check_triplestore_url(None)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].id, "arches_sparql.W002")

    @override_settings(ARCHES_SPARQL_TRIPLESTORE_URL="http://localhost:3030")
    def test_configured_triplestore_url_returns_no_issues(self):
        self.assertEqual(check_triplestore_url(None), [])

    @override_settings(ARCHES_SPARQL_TRIPLESTORE_URL="http://fuseki.internal:3030")
    def test_non_localhost_triplestore_url_returns_no_issues(self):
        self.assertEqual(check_triplestore_url(None), [])
