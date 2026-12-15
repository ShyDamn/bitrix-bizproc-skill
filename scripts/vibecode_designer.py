"""Read-only access to the documented VibeCode workflow designer API."""

import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


ORIGIN = "https://vibecode.bitrix24.tech"
BASE = "/v1/workflow-designer"
READS = {"graph": "", "brief": "/brief", "blocks": "/blocks",
         "document-fields": "/document-fields"}
REASONS = frozenset({"DESIGNER_NOT_RELEASED", "DESIGNER_NOT_SUPPORTED",
                     "DESIGNER_UNAVAILABLE", "SCOPE_DENIED",
                     "DESIGNER_REQUIRES_WRITE_KEY", "DESIGNER_PROBE_FAILED"})
MAX_RESPONSE = 4 * 1024 * 1024


class DesignerError(Exception):
    """A failure safe to display without exposing response bodies or credentials."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def credentials():
    key = os.environ.get("VIBECODE_API_KEY", "")
    session = os.environ.get("VIBECODE_SESSION_TOKEN", "")
    if not key or any(c in key + session for c in "\r\n"):
        raise DesignerError("Set VIBECODE_API_KEY to a valid key.")
    if key.startswith("vibe_app_") and not session:
        raise DesignerError("An app key requires VIBECODE_SESSION_TOKEN.")
    headers = {"X-Api-Key": key, "Accept": "application/json"}
    if session:
        headers["Authorization"] = "Bearer " + session
    return headers


def get_json(path):
    request = Request(ORIGIN + path, headers=credentials(), method="GET")
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            body = response.read(MAX_RESPONSE + 1)
    except HTTPError as exc:
        raise DesignerError("HTTP request failed (status %s); no retry made." % exc.code) from None
    except (URLError, OSError, ValueError):
        raise DesignerError("Connection failed; no retry made.") from None
    if len(body) > MAX_RESPONSE:
        raise DesignerError("Response exceeds the local size limit.")
    try:
        result = json.loads(body)
    except (ValueError, UnicodeError):
        raise DesignerError("Response is not valid JSON.") from None
    if not isinstance(result, dict) or result.get("success") is not True:
        raise DesignerError("API returned an unsuccessful or unexpected response.")
    return result


def template_path(template_id, section):
    if type(template_id) is not int or template_id < 1 or section not in READS:
        raise ValueError("A positive template ID and a supported read section are required.")
    return f"{BASE}/templates/{template_id}{READS[section]}"


def capabilities():
    return get_json(BASE + "/capabilities")


def read_template(template_id, section):
    path = template_path(template_id, section)
    capability = capabilities()
    data = capability.get("data")
    if not isinstance(data, dict) or data.get("available") is not True:
        reason = data.get("reason") if isinstance(data, dict) else None
        if not isinstance(reason, str) or reason not in REASONS:
            reason = "UNKNOWN"
        raise DesignerError("Designer unavailable or unconfirmed: " + reason)
    return get_json(path)


def safe_json(value):
    output = json.dumps(value, ensure_ascii=False, indent=2)
    for name in ("VIBECODE_API_KEY", "VIBECODE_SESSION_TOKEN"):
        secret = os.environ.get(name, "")
        if secret:
            # Match the JSON-escaped representation as well as ordinary text.
            output = output.replace(json.dumps(secret, ensure_ascii=False)[1:-1], "[REDACTED]")
    return output


def positive_id(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Expected a positive integer.") from None
    if number < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer.")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("capabilities", help="Check availability for the current key and portal")
    for section in READS:
        command = commands.add_parser(section, help="Read template " + section)
        command.add_argument("template_id", type=positive_id)
    args = parser.parse_args(argv)
    try:
        result = (capabilities() if args.command == "capabilities" else
                  read_template(args.template_id, args.command))
        print(safe_json(result))
        if args.command == "capabilities":
            data = result.get("data")
            return 0 if isinstance(data, dict) and data.get("available") is True else 2
        return 0
    except DesignerError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
