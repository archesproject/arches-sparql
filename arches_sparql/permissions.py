from django.conf import settings

from arches.app.utils.permission_backend import get_filtered_instances


def filter_results_by_permissions(user, sparql_json: dict) -> dict:
    namespace = settings.ARCHES_NAMESPACE_FOR_DATA_EXPORT
    resources_prefix = namespace + "resources/"

    resource_ids = list(
        {
            uri[len(resources_prefix) :]
            for result_row in sparql_json.get("results", {}).get("bindings", [])
            for term in result_row.values()
            if term.get("type") == "uri"
            and (uri := term["value"]).startswith(resources_prefix)
        }
    )

    if not resource_ids:
        return sparql_json

    exclusive_set, filtered_instance_ids = get_filtered_instances(
        user, resources=resource_ids
    )
    filtered_set = set(filtered_instance_ids)

    def is_accessible(resource_id):
        in_set = resource_id in filtered_set
        if exclusive_set:
            return in_set
        return not in_set

    filtered_rows = []

    for result_row in sparql_json.get("results", {}).get("bindings", []):
        accessible = True
        for term in result_row.values():
            if term.get("type") == "uri":
                uri = term["value"]
                if uri.startswith(resources_prefix):
                    if not is_accessible(uri[len(resources_prefix) :]):
                        accessible = False
                        break
        if accessible:
            filtered_rows.append(result_row)

    sparql_json.setdefault("results", {})["bindings"] = filtered_rows
    return sparql_json
