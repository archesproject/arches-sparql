<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import Tab from "primevue/tab";
import TabList from "primevue/tablist";
import Tabs from "primevue/tabs";
import EndpointInfo from "@/arches_sparql/components/EndpointInfo.vue";
import VoidExplorer from "@/arches_sparql/components/VoidExplorer.vue";
import SparqlEditor from "@/arches_sparql/components/SparqlEditor.vue";
import type { VoidJson } from "@/arches_sparql/types/void.ts";

const TAB_INFO = "info";
const TAB_DATASET = "dataset";
const TAB_QUERY = "query";

const activeTab = ref(TAB_INFO);

const isLoadingVoid = ref(true);
const voidError = ref(false);
const voidData = ref<VoidJson | null>(null);

const totalTriples = computed(() => voidData.value?.triples ?? null);

const totalResourceCount = computed(() =>
    (voidData.value?.class_partitions ?? []).reduce(
        (runningTotal, partition) => runningTotal + partition.entities,
        0,
    ),
);

async function loadVoidData() {
    isLoadingVoid.value = true;
    voidError.value = false;
    try {
        const response = await fetch("/api/void", {
            headers: { Accept: "application/json" },
        });
        if (!response.ok) {
            throw new Error(`VoID endpoint returned ${response.status}`);
        }
        voidData.value = (await response.json()) as VoidJson;
    } catch {
        voidError.value = true;
    } finally {
        isLoadingVoid.value = false;
    }
}

onMounted(loadVoidData);
</script>

<template>
    <div class="sparql-explorer">
        <Tabs v-model:value="activeTab">
            <TabList>
                <Tab :value="TAB_INFO">Info</Tab>
                <Tab :value="TAB_DATASET">Dataset</Tab>
                <Tab :value="TAB_QUERY">Query Editor</Tab>
            </TabList>
        </Tabs>
        <div class="tab-content">
            <EndpointInfo
                v-show="activeTab === TAB_INFO"
                :triples="totalTriples"
                :resource-count="totalResourceCount"
            />
            <VoidExplorer
                v-show="activeTab === TAB_DATASET"
                :void-data="voidData"
                :is-loading-void="isLoadingVoid"
                :void-error="voidError"
            />
            <SparqlEditor v-show="activeTab === TAB_QUERY" />
        </div>
    </div>
</template>

<style scoped>
.sparql-explorer {
    padding: 1.5rem;
    max-width: 1400px;
    margin: 0 auto;
}

.tab-content {
    padding-top: 1.5rem;
}
</style>
