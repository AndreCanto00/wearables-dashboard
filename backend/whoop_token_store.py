"""Rotating WHOOP refresh-token versions in the personal Secret Manager secret."""

import json
import os


class SecretManagerWhoopTokenStore:
    def __init__(self, client, *, project=None, secret="whoop-refresh-token"):
        self.client = client
        self.parent = f"projects/{project or os.environ['WEARABLES_GCP_PROJECT']}/secrets/{secret}"

    def read_latest(self):
        result = self.client.access_secret_version(request={"name": self.parent + "/versions/latest"})
        try:
            value = json.loads(result.payload.data)
            token = value["refresh_token"]
        except (ValueError, KeyError, TypeError):
            raise ValueError("Refresh token WHOOP non valido") from None
        if not isinstance(token, str) or not token:
            raise ValueError("Refresh token WHOOP non valido")
        return result.name, token

    def rotate(self, old_version, new_token):
        if not isinstance(new_token, str) or not new_token:
            raise ValueError("Nuovo refresh token WHOOP mancante")
        current_version, _ = self.read_latest()
        if current_version != old_version:
            raise RuntimeError("Refresh token WHOOP modificato da un altro run")
        payload = json.dumps({"refresh_token": new_token}).encode()
        result = self.client.add_secret_version(request={
            "parent": self.parent, "payload": {"data": payload},
        })
        # A failed cleanup leaves the new latest token usable. The caller must
        # report the cleanup failure without printing either token.
        self.client.destroy_secret_version(request={"name": old_version})
        return result.name


def destroy_secret_versions(client, *, project=None, secret):
    """Destroy every non-destroyed version of one WHOOP-only secret."""
    from google.cloud.secretmanager_v1.types import SecretVersion

    parent = f"projects/{project or os.environ['WEARABLES_GCP_PROJECT']}/secrets/{secret}"
    deleted = 0
    for version in client.list_secret_versions(request={"parent": parent}):
        if version.state != SecretVersion.State.DESTROYED:
            client.destroy_secret_version(request={"name": version.name})
            deleted += 1
    return deleted
