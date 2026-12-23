import json

from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from .errors import PlannerError
from .forms import PlanForm
from .geocoding import search_places
from .plan import build_plan


@require_GET
def health(request):
    return JsonResponse({"status": "ok"})


@require_GET
def geocode(request):
    try:
        return JsonResponse({"results": search_places(request.GET.get("q", "").strip())})
    except PlannerError as error:
        return error_response(error)


@require_POST
def plan(request):
    try:
        return JsonResponse(build_plan(**validate(request.body)))
    except PlannerError as error:
        return error_response(error)


def server_error(request):
    return JsonResponse({"error": "Something went wrong."}, status=500)


def validate(body):
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise PlannerError("Send the trip as a JSON object.", status=400)
    form = PlanForm(data)
    if not form.is_valid():
        fields = {name: messages[0] for name, messages in form.errors.items()}
        raise PlannerError("Check the highlighted fields.", status=400, fields=fields)
    return form.cleaned_data


def error_response(error):
    body = {"error": error.message}
    if error.fields:
        body["fields"] = error.fields
    return JsonResponse(body, status=error.status)
