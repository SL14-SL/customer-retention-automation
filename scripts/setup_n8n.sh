#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

PROVISION_CREDENTIAL=false
E2E_MODE=false

usage() {
    echo "Usage: $0 [--provision-credential] [--e2e]"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --provision-credential)
            PROVISION_CREDENTIAL=true
            ;;
        --e2e)
            E2E_MODE=true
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

COMPOSE=(docker compose)

if [[ "$E2E_MODE" == true ]]; then
    COMPOSE+=(
        -p retention-e2e-check
        -f compose.yaml
        -f compose.e2e.yaml
    )

    echo "Using isolated E2E environment."
else
    echo "Using standard demo environment."
fi

if [[ "$PROVISION_CREDENTIAL" == true ]]; then
    if [[ ! -f .env ]]; then
        echo "Missing .env file." >&2
        exit 1
    fi

    set -a
    source .env
    set +a

    if [[ -z "${RETENTION_API_KEY:-}" ]]; then
        echo "RETENTION_API_KEY is not configured." >&2
        exit 1
    fi

    echo "Credential provisioning enabled."
    echo "WARNING: An existing credential with the same ID may be overwritten."
fi

echo "Validating Docker Compose configuration..."
"${COMPOSE[@]}" config --quiet

echo "Stopping n8n before importing..."
"${COMPOSE[@]}" stop n8n

restart_n8n() {
    echo "Starting n8n..."
    "${COMPOSE[@]}" start n8n
}

trap restart_n8n EXIT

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
                trap '"'"'rm -f "$credential_file"'"'"' EXIT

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