"""One-time local WHOOP offline authorization; never uploads the token."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from .probe_whoop import PRIVATE_DIR, REDIRECT_URI, credentials, oauth_code
from .whoop_oauth_refresh import SCOPES, exchange_code

TOKEN_PATH = PRIVATE_DIR / "whoop-sync-refresh.json"


def authorize(*, path=TOKEN_PATH, get_code=oauth_code, exchange=exchange_code):
    config = credentials()
    path = Path(path).expanduser().resolve()
    if path.exists():
        raise ValueError("Token WHOOP sync locale già presente; non sovrascritto")
    if not path.parent.is_dir() or path.parent.stat().st_mode & 0o077:
        raise ValueError("Directory credenziali WHOOP non privata")
    with tempfile.TemporaryDirectory(prefix="whoop-oauth-") as temp:
        cert, key = Path(temp) / "cert.pem", Path(temp) / "key.pem"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
            "-keyout", str(key), "-out", str(cert),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        key.chmod(0o600)
        code = get_code(config["client_id"], cert, key, scopes=" ".join(sorted(SCOPES)))
    bundle = exchange(config["client_id"], config["client_secret"], code, REDIRECT_URI)
    payload = json.dumps({"refresh_token": bundle["refresh_token"]}).encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(payload)
    return path


def main():
    try:
        path = authorize()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Autorizzazione WHOOP sync non completata: {error}") from None
    print(f"Refresh token WHOOP salvato solo nel file privato {path}; nessun upload cloud.")


if __name__ == "__main__":
    main()
