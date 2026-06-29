<script setup lang="ts">
import { computed, ref } from "vue";
import Button from "primevue/button";
import Column from "primevue/column";
import DataTable from "primevue/datatable";
import Dialog from "primevue/dialog";
import InputText from "primevue/inputtext";
import Listbox from "primevue/listbox";
import Message from "primevue/message";
import ProgressSpinner from "primevue/progressspinner";
import Splitter from "primevue/splitter";
import SplitterPanel from "primevue/splitterpanel";
import { sparqlPost, extractLocalName } from "@/arches_sparql/utils/sparql.ts";
import type { VoidJson, ClassOption } from "@/arches_sparql/types/void.ts";

const props = defineProps<{
    voidData: VoidJson | null;
    isLoadingVoid: boolean;
    voidError: boolean;
}>();

// ── Derived dataset stats ───────────────────────────────────────────────────

const classOptions = computed<ClassOption[]>(() =>
    (props.voidData?.class_partitions ?? []).map((partition) => ({
        label: extractLocalName(partition.class_uri),
        classUri: partition.class_uri,
        entityCount: partition.entities,
    })),
);

const totalResourceCount = computed(() =>
    classOptions.value.reduce(
        (sum, classOption) => sum + classOption.entityCount,
        0,
    ),
);

const totalTriples = computed(() => props.voidData?.triples ?? null);

// ── Resource list ───────────────────────────────────────────────────────────

interface ResourceRow {
    resourceUri: string;
    label: string;
}

const selectedClass = ref<ClassOption | null>(null);
const searchTerm = ref("");
const searchDebounceTimer = ref<ReturnType<typeof setTimeout> | null>(null);
const isLoadingResources = ref(false);
const resourceError = ref("");
const resourceRows = ref<ResourceRow[]>([]);
const totalCount = ref(0);
const currentFirst = ref(0);
const pageRows = ref(50);
const resourceFetchController = ref<AbortController | null>(null);

// ── Triple detail ───────────────────────────────────────────────────────────

interface TripleRow {
    predicate: string;
    predicateLabel: string;
    object: string;
    objectIsUri: boolean;
    objectLabel: string;
    objectDatatype: string;
    objectDatatypeLabel: string;
}

interface NavigationEntry {
    uri: string;
    label: string;
}

const isDetailDialogVisible = ref(false);
const isLoadingTriples = ref(false);
const tripleRows = ref<TripleRow[]>([]);
const tripleError = ref("");
const navigationStack = ref<NavigationEntry[]>([]);
const originGraphUri = ref("");
const tripleFetchController = ref<AbortController | null>(null);

const currentEntry = computed(
    () => navigationStack.value[navigationStack.value.length - 1] ?? null,
);

// ── SPARQL query builders ───────────────────────────────────────────────────

const RDFS_LABEL_URI = "http://www.w3.org/2000/01/rdf-schema#label";
const SKOS_PREF_LABEL_URI = "http://www.w3.org/2004/02/skos/core#prefLabel";
const RDF_VALUE_URI = "http://www.w3.org/1999/02/22-rdf-syntax-ns#value";
const CIDOC_P190_URI =
    "http://www.cidoc-crm.org/cidoc-crm/P190_has_symbolic_content";

function buildResourceWhereClause(
    classUri: string,
    searchFilter: string,
): string {
    const filterClause = searchFilter
        ? `FILTER(!BOUND(?label) || CONTAINS(LCASE(STR(?label)), LCASE(${JSON.stringify(searchFilter)})))`
        : "";
    return `
  GRAPH ?resource {
    ?resource a <${classUri}>
    OPTIONAL {
      { ?resource <${RDFS_LABEL_URI}> ?label }
      UNION
      { ?resource <${SKOS_PREF_LABEL_URI}> ?label }
    }
  }
  ${filterClause}`.trim();
}

function buildResourceCountQuery(
    classUri: string,
    searchFilter: string,
): string {
    return `SELECT (COUNT(DISTINCT ?resource) AS ?total) WHERE { ${buildResourceWhereClause(classUri, searchFilter)} }`;
}

function buildResourcePageQuery(
    classUri: string,
    searchFilter: string,
    offset: number,
    limit: number,
): string {
    return `SELECT DISTINCT ?resource ?label WHERE { ${buildResourceWhereClause(classUri, searchFilter)} } ORDER BY ?label LIMIT ${limit} OFFSET ${offset}`;
}

// ── Event handlers ──────────────────────────────────────────────────────────

function onClassSelect(event: { value: ClassOption }) {
    currentFirst.value = 0;
    searchTerm.value = "";
    loadResources(event.value);
}

function onSearchInput() {
    if (searchDebounceTimer.value !== null) {
        clearTimeout(searchDebounceTimer.value);
    }
    searchDebounceTimer.value = setTimeout(() => {
        if (!selectedClass.value) return;
        currentFirst.value = 0;
        loadResources(selectedClass.value);
    }, 300);
}

function onPage(event: { first: number; rows: number }) {
    currentFirst.value = event.first;
    pageRows.value = event.rows;
    if (selectedClass.value) {
        loadResources(selectedClass.value);
    }
}

async function openResourceDetail(resourceRow: ResourceRow) {
    originGraphUri.value = resourceRow.resourceUri;
    navigationStack.value = [
        {
            uri: resourceRow.resourceUri,
            label:
                resourceRow.label || extractLocalName(resourceRow.resourceUri),
        },
    ];
    isDetailDialogVisible.value = true;
    await fetchTriplesForCurrentSubject();
}

async function drillIntoUri(uri: string, label: string = "") {
    navigationStack.value = [
        ...navigationStack.value,
        { uri, label: label || formatObjectUri(uri) },
    ];
    await fetchTriplesForCurrentSubject();
}

async function navigateToBreadcrumb(index: number) {
    navigationStack.value = navigationStack.value.slice(0, index + 1);
    await fetchTriplesForCurrentSubject();
}

// ── Data fetching ───────────────────────────────────────────────────────────

async function loadResources(classOption: ClassOption) {
    if (resourceFetchController.value) {
        resourceFetchController.value.abort();
    }
    const controller = new AbortController();
    resourceFetchController.value = controller;

    isLoadingResources.value = true;
    resourceError.value = "";
    resourceRows.value = [];

    try {
        const activeSearch = searchTerm.value.trim();

        if (activeSearch) {
            const countQuery = buildResourceCountQuery(
                classOption.classUri,
                activeSearch,
            );
            const countResult = await sparqlPost(countQuery, controller.signal);
            const countBindings =
                (
                    countResult as {
                        results: { bindings: { total: { value: string } }[] };
                    }
                ).results?.bindings ?? [];
            totalCount.value = parseInt(
                countBindings[0]?.total?.value ?? "0",
                10,
            );
        } else {
            totalCount.value = classOption.entityCount;
        }

        const pageQuery = buildResourcePageQuery(
            classOption.classUri,
            activeSearch,
            currentFirst.value,
            pageRows.value,
        );
        const pageResult = await sparqlPost(pageQuery, controller.signal);
        const bindings =
            (
                pageResult as {
                    results: {
                        bindings: {
                            resource: { value: string };
                            label?: { value: string };
                        }[];
                    };
                }
            ).results?.bindings ?? [];

        const seenResourceUris = new Set<string>();
        const rows: ResourceRow[] = [];
        for (const binding of bindings) {
            const resourceUri = binding.resource?.value ?? "";
            if (!seenResourceUris.has(resourceUri)) {
                seenResourceUris.add(resourceUri);
                rows.push({ resourceUri, label: binding.label?.value ?? "" });
            }
        }
        resourceRows.value = rows;
    } catch (caughtError) {
        if ((caughtError as Error).name === "AbortError") return;
        resourceError.value =
            caughtError instanceof Error
                ? caughtError.message
                : String(caughtError);
    } finally {
        if (!controller.signal.aborted) {
            isLoadingResources.value = false;
        }
    }
}

function formatObjectUri(uri: string): string {
    const localResourcePrefix = `${window.location.origin}/resources/`;
    const localTilePrefix = `${window.location.origin}/tile/`;
    if (uri.startsWith(localResourcePrefix)) {
        const uuid = uri.slice(localResourcePrefix.length);
        return `${uuid.slice(0, 8)}…`;
    }
    if (uri.startsWith(localTilePrefix)) {
        const localName = extractLocalName(uri);
        return `${localName.slice(0, 8)}…`;
    }
    return extractLocalName(uri);
}

async function fetchTriplesForCurrentSubject() {
    if (!currentEntry.value) return;

    if (tripleFetchController.value) {
        tripleFetchController.value.abort();
    }
    const controller = new AbortController();
    tripleFetchController.value = controller;

    isLoadingTriples.value = true;
    tripleRows.value = [];
    tripleError.value = "";

    try {
        const subjectUri = currentEntry.value.uri;
        const sparqlQuery = `SELECT ?predicate ?object ?objectLabel
WHERE {
  GRAPH <${originGraphUri.value}> { <${subjectUri}> ?predicate ?object }
  OPTIONAL {
    {
      GRAPH <${originGraphUri.value}> {
        { ?object <${RDFS_LABEL_URI}> ?objectLabel }
        UNION
        { ?object <${RDF_VALUE_URI}> ?objectLabel }
        UNION
        { ?object <${CIDOC_P190_URI}> ?objectLabel }
      }
    }
    UNION
    {
      GRAPH ?object {
        { ?object <${RDFS_LABEL_URI}> ?objectLabel }
        UNION
        { ?object <${SKOS_PREF_LABEL_URI}> ?objectLabel }
      }
    }
  }
}
ORDER BY ?predicate ?object`;

        const resultData = await sparqlPost(sparqlQuery, controller.signal);
        const bindings =
            (
                resultData as {
                    results: {
                        bindings: {
                            predicate: { type: string; value: string };
                            object: {
                                type: string;
                                value: string;
                                datatype?: string;
                            };
                            objectLabel?: { value: string };
                        }[];
                    };
                }
            ).results?.bindings ?? [];

        tripleRows.value = bindings.map((binding) => {
            const objectDatatype = binding.object?.datatype ?? "";
            return {
                predicate: binding.predicate?.value ?? "",
                predicateLabel: extractLocalName(
                    binding.predicate?.value ?? "",
                ),
                object: binding.object?.value ?? "",
                objectIsUri: binding.object?.type === "uri",
                objectLabel: binding.objectLabel?.value ?? "",
                objectDatatype,
                objectDatatypeLabel: objectDatatype
                    ? extractLocalName(objectDatatype)
                    : "",
            };
        });
    } catch (caughtError) {
        if ((caughtError as Error).name === "AbortError") return;
        tripleError.value =
            caughtError instanceof Error
                ? caughtError.message
                : String(caughtError);
    } finally {
        if (!controller.signal.aborted) {
            isLoadingTriples.value = false;
        }
    }
}
</script>

<template>
    <div class="void-explorer">
        <!-- ── Loading / error ── -->
        <div
            v-if="isLoadingVoid"
            class="explorer-status"
        >
            <ProgressSpinner
                style="width: 1.5rem; height: 1.5rem"
                stroke-width="4"
            />
            <span>Loading dataset…</span>
        </div>

        <div
            v-else-if="voidError"
            class="explorer-status"
        >
            Dataset endpoint unreachable.
        </div>

        <template v-else>
            <!-- ── Summary strip ── -->
            <div class="dataset-summary">
                <span class="summary-item">
                    <span class="summary-value">{{
                        classOptions.length.toLocaleString()
                    }}</span>
                    resource types
                </span>
                <span class="summary-sep">·</span>
                <span class="summary-item">
                    <span class="summary-value">{{
                        totalResourceCount.toLocaleString()
                    }}</span>
                    resources
                </span>
                <span class="summary-sep">·</span>
                <span class="summary-item">
                    <span class="summary-value">{{
                        totalTriples !== null
                            ? totalTriples.toLocaleString()
                            : "—"
                    }}</span>
                    triples
                </span>
            </div>

            <!-- ── Two-panel browser ── -->
            <Splitter class="explorer-splitter">
                <!-- Left: resource types -->
                <SplitterPanel
                    :size="25"
                    :min-size="15"
                    class="type-panel"
                >
                    <div class="panel-heading">Resource Types</div>
                    <Listbox
                        v-model="selectedClass"
                        :options="classOptions"
                        option-label="label"
                        class="type-listbox"
                        scroll-height="flex"
                        @change="onClassSelect"
                    >
                        <template #option="{ option }">
                            <div class="type-option">
                                <span class="type-option-name">{{
                                    option.label
                                }}</span>
                                <span class="type-option-count">{{
                                    option.entityCount.toLocaleString()
                                }}</span>
                            </div>
                        </template>
                    </Listbox>
                </SplitterPanel>

                <!-- Right: resource list -->
                <SplitterPanel
                    :size="75"
                    class="resource-panel"
                >
                    <template v-if="!selectedClass">
                        <div class="empty-state">
                            <i class="pi pi-arrow-left empty-state-icon" />
                            <span
                                >Select a resource type to browse its
                                records.</span
                            >
                        </div>
                    </template>

                    <template v-else>
                        <div class="panel-heading">
                            {{ selectedClass.label }}
                            <span class="panel-heading-count">
                                {{ totalCount.toLocaleString() }} resources
                            </span>
                        </div>

                        <div class="resource-search-row">
                            <InputText
                                v-model="searchTerm"
                                placeholder="Filter by name…"
                                class="resource-search-input"
                                @input="onSearchInput"
                            />
                        </div>

                        <Message
                            v-if="resourceError"
                            severity="error"
                        >
                            {{ resourceError }}
                        </Message>

                        <DataTable
                            v-else
                            :value="resourceRows"
                            :lazy="true"
                            :loading="isLoadingResources"
                            :total-records="totalCount"
                            :first="currentFirst"
                            striped-rows
                            paginator
                            :rows="pageRows"
                            :rows-per-page-options="[25, 50, 100]"
                            class="resource-table"
                            @page="onPage"
                        >
                            <Column
                                field="label"
                                header="Name"
                            >
                                <template #body="{ data }">
                                    <span class="resource-name">
                                        {{
                                            data.label ||
                                            extractLocalName(data.resourceUri)
                                        }}
                                    </span>
                                </template>
                            </Column>
                            <Column
                                header=""
                                style="width: 3rem"
                            >
                                <template #body="{ data }">
                                    <Button
                                        icon="pi pi-arrow-right"
                                        text
                                        rounded
                                        size="small"
                                        severity="secondary"
                                        aria-label="View resource"
                                        @click="openResourceDetail(data)"
                                    />
                                </template>
                            </Column>
                            <template #empty>No resources found.</template>
                        </DataTable>
                    </template>
                </SplitterPanel>
            </Splitter>
        </template>

        <!-- ── Triple detail dialog ── -->
        <Dialog
            v-model:visible="isDetailDialogVisible"
            :style="{ width: '80vw', maxWidth: '68.75rem' }"
            modal
            dismissable-mask
        >
            <template #header>
                <div class="dialog-header">
                    <div class="dialog-breadcrumb">
                        <template
                            v-for="(entry, entryIndex) in navigationStack"
                            :key="entry.uri"
                        >
                            <span
                                v-if="entryIndex < navigationStack.length - 1"
                                class="breadcrumb-link"
                                @click="navigateToBreadcrumb(entryIndex)"
                                >{{ entry.label }}</span
                            >
                            <span
                                v-else
                                class="breadcrumb-current"
                                >{{ entry.label }}</span
                            >
                            <span
                                v-if="entryIndex < navigationStack.length - 1"
                                class="breadcrumb-sep"
                                >›</span
                            >
                        </template>
                    </div>
                    <a
                        v-if="currentEntry"
                        :href="currentEntry.uri"
                        target="_blank"
                        rel="noopener noreferrer"
                        class="dialog-uri"
                        :title="currentEntry.uri"
                    >
                        {{ currentEntry.uri }}
                        <i class="pi pi-external-link dialog-uri-icon" />
                    </a>
                </div>
            </template>

            <div
                v-if="isLoadingTriples"
                class="explorer-status"
            >
                <ProgressSpinner
                    style="width: 1.25rem; height: 1.25rem"
                    stroke-width="4"
                />
                <span>Loading triples…</span>
            </div>

            <Message
                v-else-if="tripleError"
                severity="error"
                :closable="false"
            >
                {{ tripleError }}
            </Message>

            <DataTable
                v-else
                :value="tripleRows"
                striped-rows
            >
                <Column
                    field="predicateLabel"
                    header="Predicate"
                    sortable
                    style="width: 30%"
                >
                    <template #body="{ data }">
                        <span
                            class="predicate-label"
                            :title="data.predicate"
                            >{{ data.predicateLabel }}</span
                        >
                    </template>
                </Column>
                <Column
                    field="object"
                    header="Value"
                >
                    <template #body="{ data }">
                        <span
                            v-if="data.objectIsUri"
                            class="object-uri-chip"
                            :title="data.object"
                            @click="drillIntoUri(data.object, data.objectLabel)"
                        >
                            {{
                                data.objectLabel || formatObjectUri(data.object)
                            }}
                            <i class="pi pi-arrow-right object-uri-chip-icon" />
                        </span>
                        <span
                            v-else
                            class="object-literal"
                        >
                            {{ data.object
                            }}<span
                                v-if="data.objectDatatypeLabel"
                                class="object-datatype"
                            >
                                ({{ data.objectDatatypeLabel }})</span
                            >
                        </span>
                    </template>
                </Column>
                <template #empty>No triples found.</template>
            </DataTable>
        </Dialog>
    </div>
</template>

<style scoped>
.void-explorer {
    height: 100%;
    display: flex;
    flex-direction: column;
    gap: 1rem;
}

.explorer-status {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    color: var(--p-text-muted-color);
    padding: 1rem 0;
}

/* ── Summary strip ── */
.dataset-summary {
    display: flex;
    align-items: baseline;
    gap: 0.75rem;
    padding: 0.625rem 0.875rem;
    background: var(--p-content-background);
    border: 0.0625rem solid var(--p-content-border-color);
    border-radius: 0.125rem;
    font-size: var(--p-lingo-font-size-normal);
    color: var(--p-text-muted-color);
    flex-shrink: 0;
}

.summary-value {
    font-size: var(--p-lingo-font-size-medium);
    font-weight: var(--p-lingo-font-weight-semibold);
    color: var(--p-text-color);
    margin-right: 0.25rem;
}

.summary-sep {
    color: var(--p-text-muted-color);
}

/* ── Splitter ── */
.explorer-splitter {
    flex: 1;
    min-height: 31.25rem;
}

/* ── Type panel ── */
.type-panel {
    display: flex;
    flex-direction: column;
}

.panel-heading {
    font-weight: var(--p-lingo-font-weight-semibold);
    font-size: var(--p-lingo-font-size-smallnormal);
    padding: 0.625rem 0.75rem;
    border-bottom: 0.0625rem solid var(--p-content-border-color);
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
    flex-shrink: 0;
}

.panel-heading-count {
    font-weight: 400;
    font-size: var(--p-lingo-font-size-small);
    color: var(--p-text-muted-color);
}

.type-listbox {
    flex: 1;
    border: none;
    border-radius: 0;
}

.type-option {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.5rem;
    width: 100%;
}

.type-option-name {
    font-weight: 500;
}

.type-option-count {
    font-size: var(--p-lingo-font-size-xsmall);
    color: var(--p-text-muted-color);
    white-space: nowrap;
}

/* ── Resource panel ── */
.resource-panel {
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

.empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 0.75rem;
    height: 100%;
    color: var(--p-text-muted-color);
    font-size: var(--p-lingo-font-size-normal);
}

.empty-state-icon {
    font-size: var(--p-lingo-font-size-xxlarge);
    opacity: 0.4;
}

.resource-search-row {
    padding: 0.625rem 0.75rem;
    border-bottom: 0.0625rem solid var(--p-content-border-color);
    flex-shrink: 0;
}

.resource-search-input {
    width: 100%;
}

.resource-table {
    flex: 1;
}

.resource-name {
    font-weight: 500;
}

/* ── Triple dialog ── */
.dialog-header {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-width: 0;
    flex: 1;
}

.dialog-breadcrumb {
    display: flex;
    align-items: center;
    gap: 0.375rem;
    flex-wrap: wrap;
    font-size: var(--p-lingo-font-size-normal);
    font-weight: var(--p-lingo-font-weight-semibold);
}

.breadcrumb-link {
    color: var(--p-primary-color);
    cursor: pointer;
}

.breadcrumb-link:hover {
    text-decoration: underline;
}

.breadcrumb-current {
    color: var(--p-text-color);
}

.breadcrumb-sep {
    color: var(--p-text-muted-color);
    font-weight: 400;
}

.dialog-uri {
    font-family: "Menlo", "Monaco", "Consolas", "Courier New", monospace;
    font-size: var(--p-lingo-font-size-xsmall);
    color: var(--p-text-muted-color);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    text-decoration: none;
}

.dialog-uri:hover {
    text-decoration: underline;
}

.dialog-uri-icon {
    font-size: var(--p-lingo-font-size-xsmall);
}

/* ── Predicate column ── */
.predicate-label {
    font-family: "Menlo", "Monaco", "Consolas", "Courier New", monospace;
    font-size: var(--p-lingo-font-size-small);
    font-weight: var(--p-lingo-font-weight-semibold);
    cursor: default;
}

/* ── Object column ── */
.object-uri-chip {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.25rem 0.5rem;
    border: 0.0625rem solid var(--p-primary-color);
    border-radius: 0.25rem;
    color: var(--p-primary-color);
    font-family: "Menlo", "Monaco", "Consolas", "Courier New", monospace;
    font-size: var(--p-lingo-font-size-small);
    cursor: pointer;
    white-space: nowrap;
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
}

.object-uri-chip:hover {
    background: var(--p-primary-100);
}

:global(.arches-dark) .object-uri-chip:hover {
    background: var(--p-primary-900);
}

.object-uri-chip-icon {
    font-size: var(--p-lingo-font-size-xsmall);
    flex-shrink: 0;
}

.object-literal {
    font-size: var(--p-lingo-font-size-smallnormal);
    word-break: break-word;
}

.object-datatype {
    font-size: var(--p-lingo-font-size-xsmall);
    color: var(--p-text-muted-color);
}
</style>
