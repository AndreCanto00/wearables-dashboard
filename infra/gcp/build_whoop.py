"""Build an isolated WHOOP job image with code and locked packages only."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TAG = "wearables-whoop:local"
JOB_MODULES = {
    "cloud_sync_whoop.py", "cloud_whoop.py", "cloud_whoop_api.py",
    "import_whoop.py", "probe_whoop.py", "storage.py", "sync_whoop_candidate.py",
    "whoop_api_identity.py", "whoop_api_normalize.py", "whoop_api_snapshot.py",
    "whoop_api_window.py", "whoop_oauth_refresh.py", "whoop_sync_lease.py",
    "whoop_token_store.py",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wearables-whoop-build-") as temporary:
        context = Path(temporary)
        (context / "backend").mkdir()
        for name in sorted(JOB_MODULES):
            shutil.copyfile(ROOT / "backend" / name, context / "backend" / name)
        shutil.copyfile(HERE / "requirements-cloud.txt", context / "requirements-cloud.txt")
        shutil.copyfile(HERE / "Dockerfile.whoop", context / "Dockerfile")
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
        environment["DOCKER_CONFIG"] = str(docker_config)
        subprocess.run(["docker", "build", "--platform=linux/amd64", "--tag", TAG, str(context)],
                       env=environment, check=True)
        size = subprocess.check_output(["docker", "image", "inspect", "--format={{.Size}}", TAG],
                                       env=environment, text=True).strip()
        print(f"local_image={TAG} bytes={size}")


if __name__ == "__main__":
    main()
