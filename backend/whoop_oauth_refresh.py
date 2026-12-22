"""WHOOP OAuth refresh request. Caller must serialize rotating token updates."""

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

from .whoop_client import USER_AGENT, WhoopError, oauth_error

TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
SCOPES = frozenset({"offline", "read:cycles", "read:recovery", "read:sleep", "read:workout"})


def exchange_code(client_id, client_secret, code, redirect_uri, *, opener=urllib.request.urlopen):
    if not all(isinstance(value, str) and value for value in (client_id, client_secret, code, redirect_uri)):
        raise ValueError("Incomplete WHOOP credentials")
    payload = urllib.parse.urlencode({
        "grant_type": "authorization_code", "client_id": client_id,
        "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri,
    }).encode()
    request = urllib.request.Request(
        TOKEN_URL, data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json",
                 "User-Agent": USER_AGENT},
        method="POST",
    )
    try:
        with opener(request, timeout=20) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        raise oauth_error(error) from None
    except (OSError, http.client.HTTPException):
        raise WhoopError("WHOOP connection failed during OAuth authorization", "unavailable") from None
    except (ValueError, TypeError):
        raise WhoopError("Invalid WHOOP OAuth authorization", "invalid_response") from None
    return _validated_bundle(body)


def _validated_bundle(body):
    if not isinstance(body, dict):
        raise WhoopError("Invalid WHOOP OAuth response", "invalid_response")
    access = body.get("access_token")
    renewed = body.get("refresh_token")
    expires = body.get("expires_in")
    scopes = set(body.get("scope", "").split())
    if (not isinstance(access, str) or not access or not isinstance(renewed, str) or not renewed
            or type(expires) is not int or expires <= 0 or not SCOPES <= scopes):
        raise WhoopError("Incomplete WHOOP OAuth response", "invalid_response")
    return {"access_token": access, "refresh_token": renewed, "expires_in": expires, "scope": scopes}


def refresh_tokens(client_id, client_secret, refresh_token, *, opener=urllib.request.urlopen):
    if not all(isinstance(value, str) and value for value in (client_id, client_secret, refresh_token)):
        raise ValueError("Incomplete WHOOP credentials")
    payload = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "scope": " ".join(sorted(SCOPES)),
    }).encode()
    request = urllib.request.Request(
        TOKEN_URL,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json",
                 "User-Agent": USER_AGENT},
        method="POST",
    )
    try:
        with opener(request, timeout=20) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        raise oauth_error(error) from None
    except (OSError, http.client.HTTPException):
        raise WhoopError("WHOOP connection failed during OAuth refresh", "unavailable") from None
    except (ValueError, TypeError):
        raise WhoopError("Invalid WHOOP OAuth refresh", "invalid_response") from None
    try:
        return _validated_bundle(body)
    except ValueError:
        raise WhoopError("Incomplete WHOOP OAuth refresh", "invalid_response") from None
