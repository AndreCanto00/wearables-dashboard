"""Build a local job image from Python code and locked dependencies only."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TAG = "wearables-garmin:local"
JOB_MODULES = {
    "cloud_sync_garmin.py", "cloud_garmin.py", "garmin.py", "import_garmin.py",
    "probe_garmin.py", "snapshot_garmin.py", "storage.py", "sync_garmin.py", "weekly.py",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Inspect the isolated build context without Docker")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wearables-build-") as temporary:
        context = Path(temporary)
        (context / "backend").mkdir()
        for name in sorted(JOB_MODULES):
            shutil.copyfile(ROOT / "backend" / name, context / "backend" / name)
        shutil.copyfile(HERE / "requirements-cloud.txt", context / "requirements-cloud.txt")
        shutil.copyfile(HERE / "Dockerfile.garmin", context / "Dockerfile")
        if options.dry_run:
            files = sorted(path.relative_to(context).as_posix() for path in context.rglob("*") if path.is_file())
            if any(not (name.startswith("backend/") and name.endswith(".py"))
                   and name not in ("Dockerfile", "requirements-cloud.txt") for name in files):
                raise RuntimeError("Unexpected file in Docker build context")
            print(f"build_context_files={len(files)} python_modules={len(files) - 2} private_data_files=0")
            return
        docker_config = context / "docker-config"
        docker_config.mkdir(mode=0o700)
        environment = os.environ.copy()
        environment["DOCKER_CONFIG"] = str(docker_config)  # anonymous public base image only
        subprocess.run(["docker", "build", "--platform=linux/amd64", "--tag", TAG, str(context)],
                       env=environment, check=True)
        size = subprocess.check_output(["docker", "image", "inspect", "--format={{.Size}}", TAG],
                                       env=environment, text=True).strip()
        print(f"local_image={TAG} bytes={size}")


if __name__ == "__main__":
    main()
