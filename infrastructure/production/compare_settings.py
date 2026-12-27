#!/usr/bin/env python3
"""Is there a setting in docker-compose.yml that docker-compose.production.yml forgot? Runs on GitHub.

    python3 infrastructure/production/compare_settings.py .env .env.production
"""

import json
import subprocess
import sys

STORAGE = {"S3_ENDPOINT_URL", "S3_ACCESS_KEY", "S3_SECRET_KEY", "S3_BUCKET"}
# Left out on purpose. The region has the same default everywhere.
LEFT_OUT = {
    "api": {"S3_REGION"},
    "worker": {"S3_REGION"},
    "migrate": {"S3_REGION"},
    "workflow-worker": {"S3_REGION"} | STORAGE,  # never opens a file
    "email-worker": {"S3_REGION"} | STORAGE,
}


def settings(file: str, env_file: str) -> dict[str, set[str]]:
    command = ["docker", "compose", "--env-file", env_file, "-f", file, "config", "--format", "json"]
    services = json.loads(subprocess.run(command, check=True, capture_output=True).stdout)["services"]
    return {name: set(services[name].get("environment", {})) for name in LEFT_OUT}


development = settings("docker-compose.yml", sys.argv[1])
production = settings("docker-compose.production.yml", sys.argv[2])
problems = [
    f"{service}: {', '.join(sorted(missing))}"
    for service, left_out in LEFT_OUT.items()
    if (missing := development[service] - production[service] - left_out)
]
print("\n".join(["docker-compose.production.yml does not know:", *problems]) if problems else "No setting is missing.")
sys.exit(bool(problems))
