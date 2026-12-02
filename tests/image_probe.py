"""Run a regression probe with the Python inside the built Hermes image."""
import os
import subprocess


def run_probe(probe: str, image_env: str, failure: str, success: str) -> None:
    # Same image name the build produces; the env vars match config/compose.env.
    image = os.environ.get(image_env) or (
        f"{os.environ.get('HERMES_IMAGE', 'kakalin/hermes-agent')}:{os.environ.get('HERMES_VERSION', 'v0.23.1')}"
    )
    result = subprocess.run(
        [
            "docker", "run", "--rm",
            "--entrypoint", "/opt/hermes/.venv/bin/python",
            "-w", "/opt/hermes",
            image, "-c", probe,
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"{failure}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    print(f"OK: {image} {success}")
