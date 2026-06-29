<script setup lang="ts">
import Button from "primevue/button";
import Card from "primevue/card";
import Divider from "primevue/divider";
import InputGroup from "primevue/inputgroup";
import InputGroupAddon from "primevue/inputgroupaddon";
import InputText from "primevue/inputtext";

const props = defineProps<{
    triples: number | null;
    resourceCount: number;
}>();

const sparqlEndpointUrl = `${window.location.origin}/api/sparql`;
const voidEndpointUrl = `${window.location.origin}/api/void`;

const exampleQueries = [
    {
        label: "Count resources by type",
        query: `SELECT ?type (COUNT(DISTINCT ?g) AS ?count)
WHERE {
  GRAPH ?g { ?g a ?type }
}
GROUP BY ?type
ORDER BY DESC(?count)`,
    },
    {
        label: "List all named graphs",
        query: `SELECT DISTINCT ?graph
WHERE {
  GRAPH ?graph { }
}
ORDER BY ?graph`,
    },
    {
        label: "Browse triples in a resource",
        query: `SELECT ?subject ?predicate ?object
WHERE {
  GRAPH ?graph {
    ?subject ?predicate ?object
  }
}
LIMIT 50`,
    },
    {
        label: "Find resources with a label",
        query: `PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?graph ?label
WHERE {
  GRAPH ?graph {
    ?graph rdfs:label ?label
  }
}
LIMIT 50`,
    },
];

async function copyToClipboard(text: string) {
    await navigator.clipboard.writeText(text);
}
</script>

<template>
    <Card class="endpoint-info-card">
        <template #content>
            <div class="endpoint-info">
                <section class="info-section">
                    <p class="description">
                        This explorer gives you direct access to the RDF data
                        stored in the triplestore. Use the
                        <strong>Dataset</strong> tab to browse resources by
                        type, or the <strong>Query Editor</strong> tab to run
                        custom SPARQL queries.
                    </p>
                    <div
                        v-if="props.triples !== null || props.resourceCount > 0"
                        class="stats-strip"
                    >
                        <span
                            v-if="props.resourceCount > 0"
                            class="stats-item"
                        >
                            <span class="stats-value">{{
                                props.resourceCount.toLocaleString()
                            }}</span>
                            resources
                        </span>
                        <span
                            v-if="
                                props.triples !== null &&
                                props.resourceCount > 0
                            "
                            class="stats-sep"
                            >·</span
                        >
                        <span
                            v-if="props.triples !== null"
                            class="stats-item"
                        >
                            <span class="stats-value">{{
                                props.triples.toLocaleString()
                            }}</span>
                            triples
                        </span>
                    </div>
                </section>

                <Divider />

                <section class="info-section">
                    <h3 class="section-heading">Endpoints</h3>

                    <div class="endpoint-row">
                        <label class="endpoint-label">SPARQL Query</label>
                        <InputGroup>
                            <InputText
                                :value="sparqlEndpointUrl"
                                readonly
                                class="endpoint-url-input"
                            />
                            <InputGroupAddon>
                                <Button
                                    icon="pi pi-copy"
                                    text
                                    severity="secondary"
                                    aria-label="Copy SPARQL endpoint URL"
                                    @click="copyToClipboard(sparqlEndpointUrl)"
                                />
                            </InputGroupAddon>
                        </InputGroup>
                        <p class="endpoint-hint">
                            Accepts GET or POST. Send the query as
                            <code>?query=…</code>
                            or as the request body with
                            <code>Content-Type: application/sparql-query</code>.
                        </p>
                    </div>

                    <div class="endpoint-row">
                        <label class="endpoint-label">VoID Description</label>
                        <InputGroup>
                            <InputText
                                :value="voidEndpointUrl"
                                readonly
                                class="endpoint-url-input"
                            />
                            <InputGroupAddon>
                                <Button
                                    icon="pi pi-copy"
                                    text
                                    severity="secondary"
                                    aria-label="Copy VoID endpoint URL"
                                    @click="copyToClipboard(voidEndpointUrl)"
                                />
                            </InputGroupAddon>
                        </InputGroup>
                        <p class="endpoint-hint">
                            Returns RDF/XML or JSON describing the dataset,
                            triple count, and resource type breakdown. Pass
                            <code>Accept: application/json</code> for JSON.
                        </p>
                    </div>
                </section>

                <Divider />

                <section class="info-section">
                    <h3 class="section-heading">Example Queries</h3>
                    <div class="example-queries">
                        <div
                            v-for="exampleQuery in exampleQueries"
                            :key="exampleQuery.label"
                            class="example-query-card"
                        >
                            <div class="example-query-header">
                                <span class="example-query-label">{{
                                    exampleQuery.label
                                }}</span>
                                <Button
                                    icon="pi pi-copy"
                                    text
                                    severity="secondary"
                                    size="small"
                                    :aria-label="`Copy ${exampleQuery.label} query`"
                                    @click="copyToClipboard(exampleQuery.query)"
                                />
                            </div>
                            <pre class="example-query-body">{{
                                exampleQuery.query
                            }}</pre>
                        </div>
                    </div>
                </section>
            </div>
        </template>
    </Card>
</template>

<style scoped>
.endpoint-info-card {
    border-radius: 0.25rem;
}

.endpoint-info {
    display: flex;
    flex-direction: column;
    gap: 0;
}

.info-section {
    display: flex;
    flex-direction: column;
    gap: 1rem;
}

.description {
    margin: 0;
    font-size: var(--p-lingo-font-size-normal);
    line-height: 1.6;
    color: var(--p-text-color);
    max-width: 42.5rem;
}

.stats-strip {
    display: flex;
    align-items: baseline;
    gap: 0.75rem;
    font-size: var(--p-lingo-font-size-smallnormal);
    color: var(--p-text-muted-color);
}

.stats-value {
    font-size: var(--p-lingo-font-size-large);
    font-weight: var(--p-lingo-font-weight-semibold);
    color: var(--p-text-color);
    margin-right: 0.25rem;
}

.stats-sep {
    color: var(--p-text-muted-color);
}

.section-heading {
    margin: 0;
    font-size: var(--p-lingo-font-size-medium);
    font-weight: var(--p-lingo-font-weight-semibold);
}

.endpoint-row {
    display: flex;
    flex-direction: column;
    gap: 0.375rem;
}

.endpoint-label {
    font-size: var(--p-lingo-font-size-smallnormal);
    font-weight: var(--p-lingo-font-weight-semibold);
}

.endpoint-url-input {
    font-family: monospace;
    font-size: var(--p-lingo-font-size-smallnormal);
}

.endpoint-hint {
    font-size: var(--p-lingo-font-size-small);
    color: var(--p-text-muted-color);
    margin: 0;
}

.endpoint-hint code {
    font-family: monospace;
    background: var(--p-inputtext-background);
    color: var(--p-text-color);
    border: 0.0625rem solid var(--p-content-border-color);
    padding: 0 0.25rem;
    border-radius: 0.25rem;
    box-shadow: 0 0.0625rem 0.25rem rgba(0, 0, 0, 0.06);
}

.example-queries {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(20rem, 1fr));
    gap: 1rem;
}

.example-query-card {
    border: 0.0625rem solid var(--p-content-border-color);
    border-radius: 0.25rem;
    overflow: hidden;
    box-shadow: 0 0.0625rem 0.25rem rgba(0, 0, 0, 0.06);
}

.example-query-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.375rem 0.75rem;
    background: var(--p-header-toolbar-background);
    border-bottom: 0.0625rem solid var(--p-content-border-color);
}

.example-query-label {
    font-size: var(--p-lingo-font-size-smallnormal);
    font-weight: var(--p-lingo-font-weight-semibold);
}

.example-query-body {
    margin: 0;
    padding: 0.75rem;
    font-family: monospace;
    font-size: var(--p-lingo-font-size-small);
    line-height: 1.5;
    white-space: pre;
    overflow-x: auto;
    background: var(--p-inputtext-background);
    color: var(--p-text-color);
}
</style>
