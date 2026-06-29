<script setup lang="ts">
import { ref } from "vue";
import Button from "primevue/button";
import Column from "primevue/column";
import Cookies from "js-cookie";
import DataTable from "primevue/datatable";
import Message from "primevue/message";
import ProgressSpinner from "primevue/progressspinner";
import Textarea from "primevue/textarea";

const queryText = ref(`SELECT ?type (COUNT(DISTINCT ?g) AS ?count)
WHERE {
  GRAPH ?g { ?g a ?type }
}
GROUP BY ?type
ORDER BY DESC(?count)`);
const isLoading = ref(false);
const errorMessage = ref("");
const selectColumns = ref<string[]>([]);
const selectRows = ref<Record<string, string>[]>([]);
const rawResultText = ref("");
const hasResults = ref(false);
const isSelectResult = ref(false);

async function runQuery() {
    if (!queryText.value.trim()) {
        return;
    }

    isLoading.value = true;
    errorMessage.value = "";
    hasResults.value = false;
    selectColumns.value = [];
    selectRows.value = [];
    rawResultText.value = "";

    try {
        const csrfToken = Cookies.get("csrftoken") ?? "";
        const response = await fetch("/api/sparql", {
            method: "POST",
            headers: {
                "Content-Type": "application/sparql-query",
                Accept: "application/sparql-results+json",
                "X-CSRFTOKEN": csrfToken,
            },
            body: queryText.value,
        });

        if (!response.ok) {
            const errorBody = await response.text();
            let parsedMessage = errorBody;
            try {
                const parsedError = JSON.parse(errorBody);
                parsedMessage = parsedError.message || errorBody;
            } catch {
                // not JSON — use raw text as-is
            }
            errorMessage.value = parsedMessage;
            return;
        }

        const contentType = response.headers.get("Content-Type") || "";

        if (contentType.includes("application/sparql-results+json")) {
            const responseData = await response.json();
            const variableNames: string[] = responseData.head?.vars ?? [];
            const resultBindings: Record<string, { value: string }>[] =
                responseData.results?.bindings ?? [];

            selectColumns.value = variableNames;
            selectRows.value = resultBindings.map((binding) => {
                const flattenedRow: Record<string, string> = {};
                for (const variableName of variableNames) {
                    flattenedRow[variableName] =
                        binding[variableName]?.value ?? "";
                }
                return flattenedRow;
            });
            isSelectResult.value = true;
        } else {
            rawResultText.value = await response.text();
            isSelectResult.value = false;
        }

        hasResults.value = true;
    } catch (caughtError) {
        errorMessage.value =
            caughtError instanceof Error
                ? caughtError.message
                : String(caughtError);
    } finally {
        isLoading.value = false;
    }
}
</script>

<template>
    <div class="sparql-editor">
        <Textarea
            v-model="queryText"
            class="query-textarea"
            :rows="12"
            :auto-resize="false"
            placeholder=""
        />

        <div
            v-if="isLoading"
            class="editor-loading"
        >
            <ProgressSpinner
                style="width: 1.5rem; height: 1.5rem"
                stroke-width="4"
            />
            <span>Running query…</span>
        </div>

        <Message
            v-if="errorMessage"
            severity="error"
            :closable="true"
            @close="errorMessage = ''"
        >
            {{ errorMessage }}
        </Message>

        <div
            v-if="hasResults && !isLoading"
            class="editor-results"
        >
            <DataTable
                v-if="isSelectResult"
                :value="selectRows"
                striped-rows
                paginator
                :rows="25"
                :rows-per-page-options="[10, 25, 50, 100]"
            >
                <Column
                    v-for="columnName in selectColumns"
                    :key="columnName"
                    :field="columnName"
                    :header="columnName"
                />
                <template #empty>No results returned.</template>
            </DataTable>

            <pre
                v-else
                class="raw-results"
                >{{ rawResultText }}</pre
            >
        </div>

        <div class="editor-toolbar">
            <Button
                label="Run Query"
                icon="pi pi-play"
                :loading="isLoading"
                :disabled="!queryText.trim()"
                @click="runQuery"
            />
        </div>
    </div>
</template>

<style scoped>
.sparql-editor {
    display: flex;
    flex-direction: column;
    gap: 1rem;
}

.editor-toolbar {
    display: flex;
    justify-content: flex-end;
}

.query-textarea {
    width: 100%;
    font-family: "Menlo", "Monaco", "Consolas", "Courier New", monospace;
    font-size: var(--p-lingo-font-size-smallnormal);
    resize: vertical;
}

.editor-loading {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    color: var(--p-text-muted-color);
}

.editor-results {
    overflow-x: auto;
}

.raw-results {
    background: var(--p-inputtext-background);
    border: 0.0625rem solid var(--p-content-border-color);
    border-radius: 0.125rem;
    padding: 1rem;
    font-family: "Menlo", "Monaco", "Consolas", "Courier New", monospace;
    font-size: var(--p-lingo-font-size-small);
    white-space: pre-wrap;
    word-break: break-word;
    overflow-x: auto;
    color: var(--p-text-color);
}
</style>
