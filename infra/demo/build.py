"""Build the public demo image. It holds generated data code only, no sync code."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TAG = "wearables-demo:local"
BACKEND = {
    "api.py", "devices.py", "forecast.py", "forecast_job.py", "forecast_range.py", "forecast_store.py", "garmin.py", "read_model.py",
    "storage.py", "weekly.py", "whoop_api_identity.py", "whoop_api_normalize.py", "whoop_api_projection.py",
    "whoop_api_window.py", "models/hrv_range.json", "models/hrv_ridge.json",
}
DEMO = {"bucket.py", "hosted_data.py", "hosted_job.py", "hosted_web.py"}


def copy(names, source, target):
    for name in sorted(names):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target / name)


def main():
    with tempfile.TemporaryDirectory(prefix="wearables-demo-build-") as temporary:
        build, context = Path(temporary) / "frontend", Path(temporary) / "context"
        copy({"package.json", "package-lock.json", "index.html", "vite.config.js"}, ROOT / "frontend", build)
        shutil.copytree(ROOT / "frontend/src", build / "src")
        environment = {**os.environ, "VITE_DEMO": "1"}
        environment.pop("VITE_CLOUD", None)
        subprocess.run(["npm", "ci"], cwd=build, env=environment, check=True)
        subprocess.run(["npm", "run", "build"], cwd=build, env=environment, check=True)
        copy(BACKEND, ROOT / "backend", context / "backend")
        copy(DEMO, ROOT / "portfolio_demo", context / "portfolio_demo")
        shutil.copytree(build / "dist", context / "frontend/dist")
        shutil.copyfile(ROOT / "infra/gcp/requirements-cloud.txt", context / "requirements-cloud.txt")
        shutil.copyfile(HERE / "Dockerfile", context / "Dockerfile")
        subprocess.run(["docker", "build", "--platform=linux/amd64", "--tag", TAG, str(context)], check=True)


if __name__ == "__main__":
    main()
