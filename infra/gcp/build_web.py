"""Build the private web image from locked frontend and Python dependencies."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TAG = "wearables-web:local"
WEB_MODULES = {
    "api.py", "cloud_web.py", "devices.py", "forecast.py", "forecast_range.py", "forecast_store.py", "garmin.py", "models/hrv_ridge.json", "read_model.py",
    "snapshot_garmin.py", "storage.py", "weekly.py", "whoop_api_identity.py",
    "whoop_api_projection.py", "whoop_api_snapshot.py",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wearables-web-build-") as temporary:
        build = Path(temporary)
        frontend = build / "frontend"
        frontend.mkdir()
        for name in ("package.json", "package-lock.json", "index.html", "vite.config.js"):
            shutil.copyfile(ROOT / "frontend" / name, frontend / name)
        shutil.copytree(ROOT / "frontend/src", frontend / "src")
        if options.dry_run:
            print("web_build=locked npm and pip; private_data_files=0")
            return
        environment = os.environ.copy()
        environment["VITE_CLOUD"] = "1"
        subprocess.run(["npm", "ci"], cwd=frontend, env=environment, check=True)
        subprocess.run(["npm", "run", "build"], cwd=frontend, env=environment, check=True)

        context = build / "context"
        (context / "backend/models").mkdir(parents=True)
        for name in sorted(WEB_MODULES):
            shutil.copyfile(ROOT / "backend" / name, context / "backend" / name)
        shutil.copytree(frontend / "dist", context / "frontend/dist")
        shutil.copyfile(HERE / "requirements-cloud.txt", context / "requirements-cloud.txt")
        shutil.copyfile(HERE / "Dockerfile.web", context / "Dockerfile")
        docker_config = build / "docker-config"
        docker_config.mkdir(mode=0o700)
        environment["DOCKER_CONFIG"] = str(docker_config)
        subprocess.run(["docker", "build", "--platform=linux/amd64", "--tag", TAG, str(context)],
                       env=environment, check=True)
        size = subprocess.check_output(["docker", "image", "inspect", "--format={{.Size}}", TAG],
                                       env=environment, text=True).strip()
        print(f"local_image={TAG} bytes={size}")


if __name__ == "__main__":
    main()
