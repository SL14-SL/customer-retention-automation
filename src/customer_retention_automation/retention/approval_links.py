"""Validation of signed n8n approval form URLs."""

from urllib.parse import parse_qs, urlsplit

ALLOWED_APPROVAL_HOSTS = frozenset({"localhost", "127.0.0.1"})
ALLOWED_APPROVAL_PORTS = frozenset({5679, 5680})


def validate_form_url(url: str) -> None:
    """Validate the destination and structure of a local n8n approval URL."""
    if not isinstance(url, str) or not url:
        raise ValueError("Invalid n8n approval URL")

    if any(character.isspace() or ord(character) < 32 for character in url):
        raise ValueError("Invalid n8n approval URL")

    if "\\" in url:
        raise ValueError("Invalid n8n approval URL")

    try:
        parsed = urlsplit(url)
        port = parsed.port
        query = parse_qs(parsed.query, keep_blank_values=True)
    except ValueError as exc:
        raise ValueError("Invalid n8n approval URL") from exc

    signatures = query.get("signature", [])

    if (
        parsed.scheme != "http"
        or parsed.hostname not in ALLOWED_APPROVAL_HOSTS
        or port not in ALLOWED_APPROVAL_PORTS
        or parsed.username is not None
        or parsed.password is not None
        or not parsed.path.startswith("/form-waiting/")
        or not parsed.path.removeprefix("/form-waiting/").strip("/")
        or any(part in {".", ".."} for part in parsed.path.split("/"))
        or parsed.fragment
        or len(signatures) != 1
        or not signatures[0].strip()
    ):
        raise ValueError("Unexpected n8n approval URL")
