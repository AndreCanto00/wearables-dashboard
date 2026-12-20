"""Fail closed before any wearables Terraform or GCP action.

This command reads identities and destinations only. It never prints credentials.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ACCOUNT = os.environ.get("WEARABLES_GCP_ACCOUNT")
PROJECT = os.environ.get("WEARABLES_GCP_PROJECT")
PROJECT_NUMBER = os.environ.get("WEARABLES_GCP_PROJECT_NUMBER")
CONFIG = Path(os.environ.get("WEARABLES_GCP_CONFIG_DIR", str(Path.home() / ".config/gcloud-wearables")))
ADC = CONFIG / "application_default_credentials.json"
BILLING_REFERENCE = CONFIG / "billing-account-id"


def fail(message):
    raise SystemExit(f"wearables guard: REFUSED: {message}")


def gcloud(*args):
    command = ["gcloud", "--quiet", *args, f"--account={ACCOUNT}", f"--project={PROJECT}"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    if result.returncode:
        fail("GCP read failed")
    return result.stdout.strip()


def main():
    if not all((ACCOUNT, PROJECT, PROJECT_NUMBER)):
        fail("set WEARABLES_GCP_ACCOUNT, WEARABLES_GCP_PROJECT and WEARABLES_GCP_PROJECT_NUMBER")
    if os.environ.get("CLOUDSDK_CONFIG") != str(CONFIG):
        fail("isolated CLOUDSDK_CONFIG is required")
    if os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") != str(ADC):
        fail("isolated GOOGLE_APPLICATION_CREDENTIALS is required")
    for name in (
        "CLOUDSDK_CORE_ACCOUNT", "CLOUDSDK_CORE_PROJECT", "GOOGLE_CREDENTIALS",
        "GOOGLE_OAUTH_ACCESS_TOKEN", "GOOGLE_IMPERSONATE_SERVICE_ACCOUNT",
        "CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT", "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE",
        "CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE", "GOOGLE_BACKEND_CREDENTIALS",
        "GOOGLE_BILLING_PROJECT",
        "GOOGLE_PROJECT", "GOOGLE_CLOUD_PROJECT", "GCLOUD_PROJECT",
        "TF_VAR_project_id", "TF_VAR_billing_account",
    ):
        if os.environ.get(name):
            fail(f"unexpected override: {name}")
    if not ADC.is_file() or not BILLING_REFERENCE.is_file():
        fail("isolated ADC or local billing reference missing")
    adc = json.loads(ADC.read_text())
    if adc.get("type") != "authorized_user" or adc.get("quota_project_id") != PROJECT:
        fail("ADC type or quota project mismatch")
    if gcloud("config", "get-value", "account") != ACCOUNT:
        fail("gcloud account mismatch")
    if gcloud("config", "get-value", "project") != PROJECT:
        fail("gcloud project mismatch")

    # The ADC JSON has no user email. Ask Google tokeninfo without exposing the token
    # in a URL, shell argument, log, or tool result.
    token = subprocess.run(
        ["gcloud", "auth", "application-default", "print-access-token"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    if token.returncode or not token.stdout.strip():
        fail("ADC token unavailable")
    request = Request(
        "https://oauth2.googleapis.com/tokeninfo",
        data=urlencode({"access_token": token.stdout.strip()}).encode(),
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            identity = json.load(response)
    except Exception:
        fail("ADC identity could not be verified")
    if identity.get("email") != ACCOUNT:
        fail("ADC account mismatch")
    if "https://www.googleapis.com/auth/cloud-platform" not in identity.get("scope", "").split():
        fail("ADC cloud-platform scope missing")

    if gcloud("projects", "describe", PROJECT, "--format=value(projectNumber)") != PROJECT_NUMBER:
        fail("project number mismatch")
    billing = gcloud("billing", "projects", "describe", PROJECT, "--format=value(billingAccountName)")
    expected_billing = "billingAccounts/" + BILLING_REFERENCE.read_text().strip()
    if billing != expected_billing:
        fail("billing account mismatch")
    print(f"wearables guard: OK account={ACCOUNT} project={PROJECT} number={PROJECT_NUMBER} billing=verified")


if __name__ == "__main__":
    main()
