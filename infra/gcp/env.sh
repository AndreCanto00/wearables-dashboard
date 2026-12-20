#!/usr/bin/env bash
# Source before wearables gcloud or Terraform commands. No credentials in this repo.
export CLOUDSDK_CONFIG="${WEARABLES_GCP_CONFIG_DIR:-$HOME/.config/gcloud-wearables}"
export GOOGLE_APPLICATION_CREDENTIALS="$CLOUDSDK_CONFIG/application_default_credentials.json"

# These would override the selected ADC identity in Terraform.
if [[ -n "${GOOGLE_CREDENTIALS:-}" || -n "${GOOGLE_OAUTH_ACCESS_TOKEN:-}" || -n "${GOOGLE_IMPERSONATE_SERVICE_ACCOUNT:-}" ]]; then
  echo "wearables: unexpected Terraform credential override" >&2
  return 1 2>/dev/null || exit 1
fi
