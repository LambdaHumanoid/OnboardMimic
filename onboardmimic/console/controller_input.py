"""HTTP-only access to the independently running controller shortcut worker."""
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def controller_input(lab, enabled=None):
    if not lab.get('enabled'):
        raise ValueError('Lab service is not configured')
    origin = lab['origin']
    def call(path, data=None, token=None):
        headers = {'Origin': origin}
        if token:
            headers.update({'X-Control-Token': token, 'Content-Type': 'application/json'})
        request = Request(origin+path, headers=headers,
                          data=json.dumps(data).encode() if data is not None else None)
        try:
            with urlopen(request, timeout=3) as response:
                return json.load(response)
        except HTTPError as exc:
            raise ValueError(json.load(exc).get('error', 'Controller input unavailable')) from exc
    if enabled is None:
        return call('/api/collection').get('controllers', {})
    if type(enabled) is not bool:
        raise ValueError('invalid controller input selection')
    token = call('/api/session')['token']
    return call('/api/collection', {'action': 'controller_input', 'enabled': enabled}, token)['controllers']
