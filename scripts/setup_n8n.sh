#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

PROVISION_CREDENTIAL=false
E2E_MODE=false
OVERWRITE=false

usage() {
    echo "Usage: $0 [--provision-credential] [--e2e] --overwrite"
}

fail() {
    echo "ERROR: $1" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --provision-credential)
            PROVISION_CREDENTIAL=true
            ;;
        --e2e)
            E2E_MODE=true
            ;;
        --overwrite)
            OVERWRITE=true
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            echo "Unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac

    shift
done

if [[ "$OVERWRITE" != true ]]; then
    fail "Import may overwrite existing workflows. Use --overwrite to confirm."
fi

command -v docker >/dev/null 2>&1 ||
    fail "Docker is not installed."

docker compose version >/dev/null 2>&1 ||
    fail "Docker Compose is not available."

docker info >/dev/null 2>&1 ||
    fail "Docker is not running or is not accessible."

COMPOSE=(docker compose)
API_URL="http://localhost:8001"

if [[ "$E2E_MODE" == true ]]; then
    COMPOSE+=(
        -p retention-e2e-check
        -f compose.yaml
        -f compose.e2e.yaml
    )

    API_URL="http://localhost:8002"

    echo "Using isolated E2E environment."
else
    echo "Using standard demo environment."
fi

command -v python3 >/dev/null 2>&1 ||
    fail "Python 3 is required for setup validation."

if [[ ! -f .env ]]; then
    fail "Missing .env file. Copy .env.example and configure the API key."
fi

set -a
source .env
set +a

echo "Validating API key..."

python3 scripts/create_n8n_credential.py >/dev/null ||
    fail "Invalid API key configuration."

echo "Validating approval expiration configuration..."

python3 - <<'PY'
import os
import sys

raw_value = os.getenv(
    "RETENTION_APPROVAL_TTL_SECONDS",
    "259200",
)

try:
    value = int(raw_value)

    if value <= 0:
        raise ValueError

except ValueError:
    print(
        "RETENTION_APPROVAL_TTL_SECONDS "
        "must be a positive integer.",
        file=sys.stderr,
    )
    raise SystemExit(1)
PY

echo "Validating Docker Compose configuration..."
"${COMPOSE[@]}" config --quiet

echo "Checking running services..."

for service in api n8n; do
    container_id="$(
        "${COMPOSE[@]}" ps --status running -q "$service"
    )"

    if [[ -z "$container_id" ]]; then
        fail "Service '$service' is not running. Start the selected Compose environment first."
    fi
done

echo "Checking API connectivity and authentication..."

python3 - "$API_URL" <<'PY'
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

api_url = sys.argv[1]

request = Request(
    f"{api_url}/retention/churn-simulation/overview",
    headers={
        "X-API-Key": os.environ["RETENTION_API_KEY"],
    },
)

try:
    with urlopen(request, timeout=10) as response:
        if response.status != 200:
            raise RuntimeError(
                f"Unexpected HTTP status: {response.status}"
            )

except HTTPError as exc:
    if exc.code == 401:
        print(
            "Configured API key does not match the running API.",
            file=sys.stderr,
        )
    else:
        print(
            f"API returned HTTP {exc.code}.",
            file=sys.stderr,
        )

    raise SystemExit(1) from None

except (URLError, TimeoutError, RuntimeError) as exc:
    print(
        f"API connectivity check failed: {exc}",
        file=sys.stderr,
    )
    raise SystemExit(1) from None
PY

echo "WARNING: Existing workflows with matching IDs may be overwritten."

if [[ "$PROVISION_CREDENTIAL" == true ]]; then
    echo "Credential provisioning enabled."
    echo "WARNING: An existing credential with the same ID may be overwritten."
fi

echo "Stopping n8n before importing..."

restart_n8n() {
    echo "Starting n8n..."
    "${COMPOSE[@]}" start n8n
}

trap restart_n8n EXIT

"${COMPOSE[@]}" stop n8n

if [[ "$PROVISION_CREDENTIAL" == true ]]; then
    echo "Importing Retention API credential..."

    python3 scripts/create_n8n_credential.py |
        "${COMPOSE[@]}" --profile setup run \
            --rm \
            -T \
            --no-deps \
            --entrypoint sh \
            n8n-import \
            -c '
                set -eu
                umask 077

                credential_file="$(mktemp)"
                cleanup() {
                    rm -f "$credential_file"
                }
                trap cleanup EXIT

                cat > "$credential_file"

                n8n import:credentials \
                    --input="$credential_file"
            '
fi

echo "Importing n8n workflows..."

"${COMPOSE[@]}" --profile setup run \
    --rm \
    --no-deps \
    n8n-import

echo "Workflow import completed successfully."

restart_n8n
trap - EXIT

echo "Setup completed successfully."