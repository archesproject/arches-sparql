export interface VoidJson {
    dataset_uri: string;
    sparql_endpoint: string;
    void_endpoint: string;
    vocabularies: string[];
    triples: number | null;
    subsets: { title: string; entities: number }[];
    class_partitions: { class_uri: string; entities: number }[];
}

export interface ClassOption {
    label: string;
    classUri: string;
    entityCount: number;
}

export interface ResourceRow {
    resourceUri: string;
    label: string;
}

export interface TripleRow {
    predicate: string;
    predicateLabel: string;
    object: string;
    objectIsUri: boolean;
}
