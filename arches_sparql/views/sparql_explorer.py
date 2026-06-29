from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie

from arches.app.views.base import BaseManagerView


@method_decorator(login_required, name="dispatch")
@method_decorator(ensure_csrf_cookie, name="dispatch")
class SparqlExplorerView(BaseManagerView):
    def get(self, request):
        context = self.get_context_data(main_script="views/sparql-explorer")
        context["page_title"] = _("SPARQL Explorer")
        return render(request, "arches_sparql/sparql-explorer.htm", context)
