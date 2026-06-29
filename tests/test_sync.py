import uuid
from unittest.mock import MagicMock, patch

from django.test import TestCase

from arches_sparql.models import TriplestoreSyncLog
from arches_sparql.sync import (
    _SYSTEM_GRAPH_IDS,
    enqueue_delete,
    enqueue_sync,
    sync_resource,
)

# these tests can be run from the command line via
# python manage.py test tests.test_sync --settings="tests.test_settings"


def _mock_resource(graph_id=None):
    resource = MagicMock()
    resource.graph_id = graph_id or str(uuid.uuid4())
    return resource


def _patch_resource_instance(return_value):
    """Patch ResourceInstance.objects so enqueue_sync returns the given mock resource."""
    mock_ri = MagicMock()
    mock_ri.objects.only.return_value.filter.return_value.first.return_value = (
        return_value
    )
    return patch("arches_sparql.sync.ResourceInstance", mock_ri)


class EnqueueSyncTests(TestCase):
    def test_excluded_system_graph_does_not_enqueue(self):
        system_graph_id = next(iter(_SYSTEM_GRAPH_IDS))
        resource_id = str(uuid.uuid4())

        with (
            _patch_resource_instance(_mock_resource(system_graph_id)),
            patch("arches_sparql.sync.sync_resource") as mock_sync,
        ):
            enqueue_sync(resource_id)
            mock_sync.assert_not_called()

        self.assertFalse(
            TriplestoreSyncLog.objects.filter(resourceinstanceid=resource_id).exists()
        )

    def test_none_resource_does_not_enqueue(self):
        resource_id = str(uuid.uuid4())

        with (
            _patch_resource_instance(None),
            patch("arches_sparql.sync.sync_resource") as mock_sync,
        ):
            enqueue_sync(resource_id)
            mock_sync.assert_not_called()

        self.assertFalse(
            TriplestoreSyncLog.objects.filter(resourceinstanceid=resource_id).exists()
        )

    def test_enqueue_sync_creates_pending_log_entry(self):
        resource_id = str(uuid.uuid4())
        resource = _mock_resource()

        with (
            _patch_resource_instance(resource),
            patch("arches_sparql.sync.sync_resource"),
        ):
            enqueue_sync(resource_id)

        log = TriplestoreSyncLog.objects.get(resourceinstanceid=resource_id)
        self.assertEqual(log.sync_status, "pending")

    def test_enqueue_sync_coalesces_repeat_calls(self):
        """Three calls for the same resource while pending → sync_resource called once."""
        resource_id = str(uuid.uuid4())
        resource = _mock_resource()

        with (
            _patch_resource_instance(resource),
            patch("arches_sparql.sync.sync_resource") as mock_sync,
        ):
            enqueue_sync(resource_id)
            enqueue_sync(resource_id)
            enqueue_sync(resource_id)

        mock_sync.assert_called_once_with(resource_id)

    def test_enqueue_sync_re_enqueues_after_error(self):
        """A resource that previously errored can be re-enqueued."""
        resource_id = str(uuid.uuid4())
        resource = _mock_resource()

        TriplestoreSyncLog.objects.create(
            resourceinstanceid=resource_id,
            graph_id=resource.graph_id,
            sync_status="error",
        )

        with (
            _patch_resource_instance(resource),
            patch("arches_sparql.sync.sync_resource") as mock_sync,
        ):
            enqueue_sync(resource_id)
            mock_sync.assert_called_once()

        log = TriplestoreSyncLog.objects.get(resourceinstanceid=resource_id)
        self.assertEqual(log.sync_status, "pending")


class EnqueueDeleteTests(TestCase):
    def test_enqueue_delete_creates_pending_delete_log(self):
        resource_id = str(uuid.uuid4())
        graph_id = str(uuid.uuid4())

        with patch("arches_sparql.sync.sync_resource"):
            enqueue_delete(resource_id, graph_id)

        log = TriplestoreSyncLog.objects.get(resourceinstanceid=resource_id)
        self.assertEqual(log.sync_status, "pending_delete")

    def test_enqueue_delete_updates_existing_log(self):
        resource_id = str(uuid.uuid4())
        graph_id = str(uuid.uuid4())

        TriplestoreSyncLog.objects.create(
            resourceinstanceid=resource_id,
            graph_id=graph_id,
            sync_status="synced",
        )

        with patch("arches_sparql.sync.sync_resource"):
            enqueue_delete(resource_id, graph_id)

        log = TriplestoreSyncLog.objects.get(resourceinstanceid=resource_id)
        self.assertEqual(log.sync_status, "pending_delete")


class SyncResourcePendingDeleteTests(TestCase):
    def test_pending_delete_calls_backend_delete(self):
        resource_id = str(uuid.uuid4())
        graph_id = str(uuid.uuid4())

        TriplestoreSyncLog.objects.create(
            resourceinstanceid=resource_id,
            graph_id=graph_id,
            sync_status="pending_delete",
        )

        mock_triplestore = MagicMock()

        with (
            _patch_resource_instance(None),
            patch("arches_sparql.sync.triplestore", mock_triplestore),
        ):
            sync_resource(resource_id)

        mock_triplestore.delete_resource.assert_called_once_with(resource_id)

    def test_pending_delete_removes_log_on_success(self):
        resource_id = str(uuid.uuid4())
        graph_id = str(uuid.uuid4())

        TriplestoreSyncLog.objects.create(
            resourceinstanceid=resource_id,
            graph_id=graph_id,
            sync_status="pending_delete",
        )

        mock_triplestore = MagicMock()

        with (
            _patch_resource_instance(None),
            patch("arches_sparql.sync.triplestore", mock_triplestore),
        ):
            sync_resource(resource_id)

        self.assertFalse(
            TriplestoreSyncLog.objects.filter(resourceinstanceid=resource_id).exists()
        )

    def test_pending_delete_sets_error_on_backend_failure(self):
        resource_id = str(uuid.uuid4())
        graph_id = str(uuid.uuid4())

        TriplestoreSyncLog.objects.create(
            resourceinstanceid=resource_id,
            graph_id=graph_id,
            sync_status="pending_delete",
        )

        mock_triplestore = MagicMock()
        mock_triplestore.delete_resource.side_effect = Exception("triplestore offline")

        with (
            _patch_resource_instance(None),
            patch("arches_sparql.sync.triplestore", mock_triplestore),
            self.assertRaises(Exception),
        ):
            sync_resource(resource_id)

        log = TriplestoreSyncLog.objects.get(resourceinstanceid=resource_id)
        self.assertEqual(log.sync_status, "error")
        self.assertIn("triplestore offline", log.error_message)

    def test_nonexistent_resource_without_pending_delete_cleans_up_log(self):
        """Resource vanished without going through the delete flow — log is purged."""
        resource_id = str(uuid.uuid4())
        graph_id = str(uuid.uuid4())

        TriplestoreSyncLog.objects.create(
            resourceinstanceid=resource_id,
            graph_id=graph_id,
            sync_status="pending",
        )

        mock_triplestore = MagicMock()

        with (
            _patch_resource_instance(None),
            patch("arches_sparql.sync.triplestore", mock_triplestore),
        ):
            sync_resource(resource_id)

        # Backend delete NOT called — this was an orphaned log, not an intentional delete
        mock_triplestore.delete_resource.assert_not_called()
        self.assertFalse(
            TriplestoreSyncLog.objects.filter(resourceinstanceid=resource_id).exists()
        )
