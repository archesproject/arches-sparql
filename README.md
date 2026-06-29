# arches-sparql

An [Arches](https://www.archesproject.org/) application that syncs resource data to an external RDF triplestore and exposes a SPARQL query endpoint.

## What it does

- **Real-time sync** — listens for tile saves and deletions and pushes updated RDF to the triplestore automatically (via Celery if configured, inline otherwise); deletions are retryable through the same outbox path as saves
- **Bulk sync** — management command to (re-)sync all resources, a specific graph type, or only resources that have never been synced
- **RDM sync** — exports all SKOS concept schemes to a dedicated named graph
- **SPARQL proxy** — `/api/sparql` forwards read-only SPARQL SELECT/CONSTRUCT/DESCRIBE/ASK queries to the triplestore; SPARQL Update is blocked
- **VoID description** — `/api/void` returns a [VoID](https://www.w3.org/TR/void/) dataset description with total triple count from the triplestore, resource counts by graph model, and a CIDOC-CRM class breakdown

All resource data is serialized using Arches' own `RdfWriter`, so every installed datatype and custom extension is handled automatically. GeoJSON geometries are converted to GeoSPARQL `geo:wktLiteral` values. The `audit_rdf_coverage` management command identifies any datatypes that fall back to the generic `rdf:value` serialization.

## Requirements

- Arches ≥ 8.1.2
- A SPARQL 1.1 triplestore that supports the [Graph Store HTTP Protocol](https://www.w3.org/TR/sparql11-http-rdf-update/) (Apache Jena Fuseki, Ontotext GraphDB, OpenLink Virtuoso, Oxigraph, Blazegraph, etc.)
- Python packages: `rdflib` (bundled with Arches), `shapely` (installed automatically as a dependency of this package)

## Installation

```bash
pip install arches-sparql
```

Add to `INSTALLED_APPS` in your project's `settings.py`, before `"arches"`:

```python
INSTALLED_APPS = [
    ...
    "arches_sparql",
]
```

Run migrations:

```bash
python manage.py migrate
```

## Configuration

Add these settings to your `settings.py` (or `settings_local.py`):

```python
# Required
ARCHES_SPARQL_TRIPLESTORE_URL = "http://localhost:3030"  # base URL of your triplestore
ARCHES_SPARQL_DATASET = "arches"                          # dataset/repository name

# Optional — authentication (choose one)
ARCHES_SPARQL_TRIPLESTORE_USERNAME = None   # HTTP Basic username
ARCHES_SPARQL_TRIPLESTORE_PASSWORD = None   # HTTP Basic password
ARCHES_SPARQL_TRIPLESTORE_TOKEN = None      # Bearer token (alternative to user/pass)

# Optional — behaviour
ARCHES_SPARQL_SYNC_USER = None       # Django user PK for nodegroup permission filtering
ARCHES_SPARQL_EXCLUDE_GRAPH_IDS = [] # additional graph UUIDs to skip
ARCHES_SPARQL_REQUEST_TIMEOUT = 60   # seconds before upstream SPARQL requests time out
ARCHES_SPARQL_SYNC_WORKERS = 8       # default thread pool size for sync_triplestore (overridable per-run with --workers)
ARCHES_SPARQL_SYNC_BATCH_SIZE = 100  # resources per SPARQL Update transaction (overridable per-run with --batch-size)
ARCHES_SPARQL_VOID_VOCABULARIES = [  # vocabulary URIs advertised in the VoID description
    "http://www.cidoc-crm.org/cidoc-crm/",
    "http://www.w3.org/2004/02/skos/core#",
]
```

### Setting up the triplestore

The quickest way to get a local triplestore running is with Docker:

```bash
docker run -p 3030:3030 -e ADMIN_PASSWORD=admin stain/fuseki
```

Then open `http://localhost:3030` and create a persistent dataset named `arches`. Set `ARCHES_SPARQL_TRIPLESTORE_URL = "http://localhost:3030"` and `ARCHES_SPARQL_DATASET = "arches"` in your settings.

## Getting started

1. Install and configure the app (see above).
2. Run migrations: `python manage.py migrate`
3. Do an initial bulk sync of all existing resources:

```bash
python manage.py sync_triplestore --all
```

From this point on, the app automatically keeps the triplestore in sync as resources are edited.

## Management commands

### `sync_triplestore`

Bulk-sync resources to the triplestore. Exactly one scope flag is required.

```
python manage.py sync_triplestore --all                     # every non-system resource
python manage.py sync_triplestore --unsynced                # resources never successfully synced (use after bulk ETL imports)
python manage.py sync_triplestore --resource-type <slug>    # all resources of a specific graph model
python manage.py sync_triplestore --resource-id <uuid>      # a single resource
python manage.py sync_triplestore --rdm                     # all SKOS concept schemes
python manage.py sync_triplestore --clear                   # drop all named graphs without re-syncing
```

Optional flags:

| Flag | Default | Description |
|------|---------|-------------|
| `--workers N` | 8 | Thread pool size for parallel sync |
| `--batch-size N` | 40 | Resources per SPARQL Update transaction |

The `TriplestoreSyncLog` table tracks sync state for every resource. Possible values for `sync_status`:

| Status | Meaning |
|--------|---------|
| `pending` | Queued for sync |
| `pending_delete` | Queued for deletion from the triplestore |
| `synced` | Last sync succeeded |
| `error` | Last sync failed; see `error_message` for the traceback |

Inspect failures with:

```python
from arches_sparql.models import TriplestoreSyncLog
TriplestoreSyncLog.objects.filter(sync_status="error")
```

### `audit_rdf_coverage`

Checks which installed Arches datatypes have a custom `to_rdf()` implementation and which fall back to the generic `rdf:value` serialization.

```bash
python manage.py audit_rdf_coverage
```

Datatypes using the fallback will emit `WARNING` log messages (via the `arches_sparql.coverage` logger) whenever they are encountered during sync.

## API endpoints

### `GET /api/sparql?query=<SPARQL>`

Submits a SPARQL SELECT, CONSTRUCT, DESCRIBE, or ASK query via URL parameter.

### `POST /api/sparql`

Submits a query as a form parameter (`application/x-www-form-urlencoded`) or as a raw request body (`Content-Type: application/sparql-query` or `application/sparql-update`).

Both methods forward the query to the configured triplestore and stream the response back to the client. SPARQL Update operations are rejected with `400 Bad Request`. The `Accept` header is forwarded, so clients can request any supported result format (JSON, XML, Turtle, etc.).

### `GET /api/void`

Returns a [VoID](https://www.w3.org/TR/void/) dataset description listing:
- The SPARQL endpoint URL
- The CIDOC-CRM and SKOS vocabularies in use
- Total triple count from the triplestore (`void:triples`)
- Each resource graph model and its resource count (`void:entities` per subset)
- A `void:classPartition` breakdown by class

Responds with RDF/XML by default; pass `Accept: application/json` for a JSON representation (used by the built-in VoID Explorer UI):

```bash
curl http://localhost:8000/api/void
curl -H "Accept: application/json" http://localhost:8000/api/void
```

## License

[GNU Affero General Public License v3.0](https://www.gnu.org/licenses/agpl-3.0.html)
