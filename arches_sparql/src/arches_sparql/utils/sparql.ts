import Cookies from "js-cookie";

export async function sparqlPost(
    query: string,
    signal?: AbortSignal,
): Promise<unknown> {
    const response = await fetch("/api/sparql", {
        method: "POST",
        headers: {
            "Content-Type": "application/sparql-query",
            Accept: "application/sparql-results+json",
            "X-CSRFTOKEN": Cookies.get("csrftoken") ?? "",
        },
        body: query,
        signal,
    });
    if (!response.ok) {
        throw new Error(`SPARQL returned ${response.status}`);
    }
    return response.json();
}

export function extractLocalName(uri: string): string {
    const hashIndex = uri.lastIndexOf("#");
    if (hashIndex !== -1) {
        return uri.slice(hashIndex + 1);
    }
    const slashIndex = uri.lastIndexOf("/");
    if (slashIndex !== -1) {
        return uri.slice(slashIndex + 1);
    }
    return uri;
}
