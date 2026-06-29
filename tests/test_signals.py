import uuid
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from arches.app.models.models import ResourceInstance, TileModel

from arches_sparql.signals import on_resource_pre_delete, on_tile_deleted, on_tile_saved

# these tests can be run from the command line via
# python manage.py test tests.test_signals --settings="tests.test_settings"


class OnTileSavedTests(SimpleTestCase):

    @patch("arches_sparql.signals._enqueue")
    @patch(
        "arches_sparql.signals.transaction.on_commit",
        side_effect=lambda callback: callback(),
    )
    def test_enqueues_correct_resource_id_on_save(self, mock_on_commit, mock_enqueue):
        resource_uuid = uuid.uuid4()
        mock_tile = MagicMock()
        mock_tile.resourceinstance_id = resource_uuid

        on_tile_saved(sender=TileModel, instance=mock_tile, created=True)

        mock_enqueue.assert_called_once_with(str(resource_uuid))

    @patch("arches_sparql.signals.transaction.on_commit")
    def test_defers_enqueue_via_on_commit(self, mock_on_commit):
        mock_tile = MagicMock()
        mock_tile.resourceinstance_id = uuid.uuid4()

        on_tile_saved(sender=TileModel, instance=mock_tile, created=False)

        mock_on_commit.assert_called_once()


class OnTileDeletedTests(SimpleTestCase):

    @patch("arches_sparql.signals._enqueue")
    @patch(
        "arches_sparql.signals.transaction.on_commit",
        side_effect=lambda callback: callback(),
    )
    def test_enqueues_correct_resource_id_on_delete(self, mock_on_commit, mock_enqueue):
        resource_uuid = uuid.uuid4()
        mock_tile = MagicMock()
        mock_tile.resourceinstance_id = resource_uuid

        on_tile_deleted(sender=TileModel, instance=mock_tile)

        mock_enqueue.assert_called_once_with(str(resource_uuid))

    @patch("arches_sparql.signals.transaction.on_commit")
    def test_defers_enqueue_via_on_commit(self, mock_on_commit):
        mock_tile = MagicMock()
        mock_tile.resourceinstance_id = uuid.uuid4()

        on_tile_deleted(sender=TileModel, instance=mock_tile)

        mock_on_commit.assert_called_once()


class OnResourcePreDeleteTests(SimpleTestCase):

    @patch("arches_sparql.signals._enqueue_delete")
    @patch(
        "arches_sparql.signals.transaction.on_commit",
        side_effect=lambda callback: callback(),
    )
    def test_enqueues_delete_with_correct_resource_and_graph_ids(
        self, mock_on_commit, mock_enqueue_delete
    ):
        resource_uuid = uuid.uuid4()
        graph_uuid = uuid.uuid4()
        mock_resource = MagicMock()
        mock_resource.pk = resource_uuid
        mock_resource.graph_id = graph_uuid

        on_resource_pre_delete(sender=ResourceInstance, instance=mock_resource)

        mock_enqueue_delete.assert_called_once_with(str(resource_uuid), str(graph_uuid))

    @patch("arches_sparql.signals.transaction.on_commit")
    def test_defers_enqueue_delete_via_on_commit(self, mock_on_commit):
        mock_resource = MagicMock()
        mock_resource.pk = uuid.uuid4()
        mock_resource.graph_id = uuid.uuid4()

        on_resource_pre_delete(sender=ResourceInstance, instance=mock_resource)

        mock_on_commit.assert_called_once()
