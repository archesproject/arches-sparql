import re
from django_hosts import patterns, host

host_patterns = patterns(
    "",
    host(
        re.sub(r"_", r"-", r"arches_sparql"), "arches_sparql.urls", name="arches_sparql"
    ),
)
