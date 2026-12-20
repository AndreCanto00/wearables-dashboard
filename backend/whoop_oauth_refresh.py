"""WHOOP OAuth refresh request. Caller must serialize rotating token updates."""

import json
import urllib.error
import urllib.parse
import urllib.request

from .probe_whoop import USER_AGENT, oauth_error_summary

TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
SCOPES = frozenset({"offline", "read:cycles", "read:recovery", "read:sleep", "read:workout"})


def exchange_code(client_id, client_secret, code, redirect_uri, *, opener=urllib.request.urlopen):
    if not all(isinstance(value, str) and value for value in (client_id, client_secret, code, redirect_uri)):
        raise ValueError("Credenziali WHOOP incomplete")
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
        raise ValueError(oauth_error_summary(error)) from None
    except (OSError, ValueError, TypeError):
        raise ValueError("WHOOP OAuth authorization non valida") from None
    return _validated_bundle(body)


def _validated_bundle(body):
    if not isinstance(body, dict):
        raise ValueError("WHOOP OAuth risposta non valida")
    access = body.get("access_token")
    renewed = body.get("refresh_token")
    expires = body.get("expires_in")
    scopes = set(body.get("scope", "").split())
    if (not isinstance(access, str) or not access or not isinstance(renewed, str) or not renewed
            or type(expires) is not int or expires <= 0 or not SCOPES <= scopes):
        raise ValueError("WHOOP OAuth risposta incompleta")
    return {"access_token": access, "refresh_token": renewed, "expires_in": expires, "scope": scopes}


def refresh_tokens(client_id, client_secret, refresh_token, *, opener=urllib.request.urlopen):
    if not all(isinstance(value, str) and value for value in (client_id, client_secret, refresh_token)):
        raise ValueError("Credenziali WHOOP incomplete")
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
        raise ValueError(oauth_error_summary(error)) from None
    except (OSError, ValueError, TypeError):
        raise ValueError("WHOOP OAuth refresh non valido") from None
    try:
        return _validated_bundle(body)
    except ValueError:
        raise ValueError("WHOOP OAuth refresh incompleto") from None
