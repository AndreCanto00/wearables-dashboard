"""Read and replace one Cloud Storage object, refusing lost updates."""

from urllib.parse import quote

ROOT = "https://storage.googleapis.com"
SCOPE = "https://www.googleapis.com/auth/devstorage.read_write"
TIMEOUT = 20


class BucketObject:
    def __init__(self, bucket, name="dashboard.duckdb", session=None):
        self.bucket, self.name = bucket, name
        self.url = f"{ROOT}/storage/v1/b/{quote(bucket, safe='')}/o/{quote(name, safe='')}"
        if session is None:
            import google.auth
            from google.auth.transport.requests import AuthorizedSession
            session = AuthorizedSession(google.auth.default(scopes=[SCOPE])[0])
        self.session = session

    def generation(self):
        """Return the current version number, or None when the object is absent."""
        response = self.session.get(self.url, params={"fields": "generation"}, timeout=TIMEOUT)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()["generation"]

    def read(self, generation):
        response = self.session.get(self.url, params={"alt": "media", "generation": generation}, timeout=TIMEOUT)
        response.raise_for_status()
        return response.content

    def write(self, content, *, replaces):
        """Fail if another run changed the object since `replaces` was read."""
        response = self.session.post(
            f"{ROOT}/upload/storage/v1/b/{quote(self.bucket, safe='')}/o",
            params={"uploadType": "media", "name": self.name, "ifGenerationMatch": replaces or "0"},
            data=content, headers={"Content-Type": "application/octet-stream"}, timeout=TIMEOUT,
        )
        response.raise_for_status()
        return response.json()["generation"]
