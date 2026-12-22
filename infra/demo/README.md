# Hosted demo

**Live:** <https://wearables-demo-pajm64kjjq-ew.a.run.app>

A public, read-only copy of the dashboard with generated data. It runs in its own Google Cloud project and has no access to personal records.

- **Daily job (10:00 Europe/Rome):** rebuilds about six months of generated history, including trips to another time zone, adds last night, and issues the next HRV forecast. Issued forecasts are carried over unchanged. A missed day stays missing.
- **Storage:** one private bucket object. A write fails if another run changed the object first.
- **Website:** checks for a new database at most once a minute and keeps the last good copy if storage fails. It scales to zero and never runs more than one instance.

The first run replays 60 past nights in order, so its error figures exist from day one. They describe generated data only.

On the first day, two runs overlapped. One write was refused, its retry succeeded, and the issued forecast stayed unchanged.

## Spending limits

Terraform creates a €5 monthly alert for the whole project. An alert does not stop spending. Create a second budget in the Cloud Billing console as a **spend cap**, limited to this project and the Cloud Run service. This provider version cannot create it. The cap is not instant, and its documentation does not mention Cloud Run jobs.

## Deploy

1. Create the project, link billing, and enable `serviceusage.googleapis.com` and `cloudresourcemanager.googleapis.com`.
2. Apply `terraform/` without `image`. This creates the registry, bucket, identities, and alert.
3. Create the spend cap in the console.
4. Run `python infra/demo/build.py`, push the image to the `demo` registry as `web`, and apply again with its digest.
5. Run the job once. The website returns 503 until the first database exists.

Keep `terraform.tfvars`, plans, and state out of the repository.
