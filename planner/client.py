import requests
from django.conf import settings

from .errors import PlannerError

TIMEOUT_S = 15


def get_json(service, url, params, accepted=(200,)):
    unavailable = PlannerError(f"{service} service is unavailable.")
    try:
        response = requests.get(
            url,
            params=params,
            headers={"User-Agent": settings.HTTP_USER_AGENT},
            timeout=TIMEOUT_S,
        )
        if response.status_code == 429:
            raise PlannerError(
                f"{service} provider is rate limited. Try again in a minute.", status=503
            )
        if response.status_code not in accepted:
            raise unavailable
        return response.json()
    except requests.RequestException as error:
        raise unavailable from error
