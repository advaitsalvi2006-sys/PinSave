"""PinSave: a permission-first Pinterest link validator and authorized media downloader.

The application deliberately does not scrape Pinterest, bypass access controls, or
extract Pinterest-hosted media. It validates Pinterest links and offers downloads
only from explicitly allow-listed HTTPS media hosts.
"""

from __future__ import annotations

import atexit
import http.client
import ipaddress
import os
import re
import secrets
import shutil
import socket
import ssl
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import HTTPException
from werkzeug.http import parse_options_header

PINTEREST_HOSTS = {"pinterest.com", "www.pinterest.com", "pin.it", "www.pin.it"}
PIN_PATH_PATTERN = re.compile(r"^/pin/[A-Za-z0-9_-]{4,64}/?$")
SHORT_LINK_PATTERN = re.compile(r"^/[A-Za-z0-9_-]{4,64}/?$")
DOWNLOAD_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
FILENAME_ILLEGAL_PATTERN = re.compile(r'[<>:"/\\|?*]')
EXTENSION_PATTERN = re.compile(r"^\.[A-Za-z0-9]{1,8}$")

MAX_URL_LENGTH = 2048
MAX_FILENAME_LENGTH = 120
DOWNLOAD_CHUNK_SIZE = 64 * 1024

DEFAULT_ALLOWED_MEDIA_DOMAINS = ("media.w3.org",)

MIME_EXTENSION_MAP = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/ogg": ".ogv",
    "video/quicktime": ".mov",
    "video/x-m4v": ".m4v",
    "audio/mpeg": ".mp3",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "application/mp4": ".mp4",
    "application/ogg": ".ogg",
}

BROWSER_VIDEO_TYPES = {"video/mp4", "video/webm", "video/ogg", "video/x-m4v"}
GENERIC_MEDIA_TYPES = {
    "application/octet-stream",
    "application/mp4",
    "application/ogg",
    "application/x-matroska",
    "binary/octet-stream",
}


class ApiError(Exception):
    """An expected error that can safely be shown to the client."""

    def __init__(self, message: str, status_code: int = 400, code: str = "bad_request") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _env_int(name: str, default: int, minimum: int) -> int:
    raw_value = os.environ.get(name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return default
    return max(minimum, value)


def _env_domains(name: str, defaults: tuple[str, ...]) -> tuple[str, ...]:
    raw_value = os.environ.get(name)
    if raw_value is None:
        return defaults
    domains = []
    for item in raw_value.split(","):
        domain = item.strip().lower().rstrip(".")
        if not domain or "/" in domain or ":" in domain or " " in domain:
            continue
        try:
            ipaddress.ip_address(domain)
        except ValueError:
            domains.append(domain)
    return tuple(dict.fromkeys(domains))


app = Flask(__name__)
app.config.update(
    MAX_CONTENT_LENGTH=64 * 1024,
    PINSAVE_ALLOWED_MEDIA_DOMAINS=_env_domains(
        "PINSAVE_ALLOWED_MEDIA_DOMAINS", DEFAULT_ALLOWED_MEDIA_DOMAINS
    ),
    PINSAVE_MAX_DOWNLOAD_BYTES=_env_int("PINSAVE_MAX_DOWNLOAD_MB", 100, 1) * 1024 * 1024,
    PINSAVE_CONNECT_TIMEOUT=_env_int("PINSAVE_CONNECT_TIMEOUT", 10, 1),
    PINSAVE_READ_TIMEOUT=_env_int("PINSAVE_READ_TIMEOUT", 30, 1),
    PINSAVE_TOTAL_TIMEOUT=_env_int("PINSAVE_TOTAL_TIMEOUT", 120, 1),
    PINSAVE_MAX_REDIRECTS=_env_int("PINSAVE_MAX_REDIRECTS", 3, 0),
    PINSAVE_DOWNLOAD_TTL_SECONDS=_env_int("PINSAVE_DOWNLOAD_TTL_SECONDS", 3600, 60),
)

DOWNLOAD_TEMP_DIR = tempfile.mkdtemp(prefix="pinsave-downloads-")
_download_registry: Dict[str, Dict[str, Any]] = {}
_download_lock = threading.Lock()
atexit.register(shutil.rmtree, DOWNLOAD_TEMP_DIR, ignore_errors=True)


def _host_is_allowed(hostname: str, allowed_domains: tuple[str, ...]) -> bool:
    for domain in allowed_domains:
        if hostname == domain or hostname.endswith("." + domain):
            return True
    return False


def validate_pinterest_url(raw_url: Any) -> Dict[str, str]:
    """Validate a Pinterest Pin URL or pin.it short link without fetching it."""
    if not isinstance(raw_url, str):
        raise ApiError("Enter a Pinterest Pin URL to validate.", 400, "empty_url")

    candidate = raw_url.strip()
    if not candidate:
        raise ApiError("Enter a Pinterest Pin URL to validate.", 400, "empty_url")
    if len(candidate) > MAX_URL_LENGTH:
        raise ApiError("That URL is too long to validate.", 400, "malformed_url")
    if any(character.isspace() for character in candidate):
        raise ApiError("That URL is malformed. Remove any spaces and try again.", 400, "malformed_url")
    if candidate.startswith("//"):
        candidate = "https:" + candidate

    try:
        parsed = urlsplit(candidate)
        port = parsed.port
    except ValueError:
        raise ApiError("That URL is malformed.", 400, "malformed_url")

    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ApiError(
            "Only http and https Pinterest links are supported.", 400, "unsupported_scheme"
        )
    if parsed.username or parsed.password:
        raise ApiError("That URL is malformed.", 400, "malformed_url")
    if port not in (None, 80, 443):
        raise ApiError("That Pinterest link uses an unsupported port.", 400, "malformed_url")

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if hostname not in PINTEREST_HOSTS:
        raise ApiError(
            "Only Pinterest Pin links and pin.it short links are supported.",
            400,
            "unsupported_domain",
        )

    if hostname in {"pinterest.com", "www.pinterest.com"}:
        if not PIN_PATH_PATTERN.fullmatch(parsed.path):
            raise ApiError(
                "That Pinterest link does not look like a Pin URL (pinterest.com/pin/...).",
                400,
                "malformed_pin_url",
            )
        pin_id = parsed.path.strip("/").split("/")[1]
        normalized_path = f"/pin/{pin_id}"
        url_type = "pin"
        message = "This is a valid Pinterest Pin URL."
    else:
        if not SHORT_LINK_PATTERN.fullmatch(parsed.path):
            raise ApiError(
                "That pin.it link does not look like a valid short link.", 400, "malformed_short_link"
            )
        short_code = parsed.path.strip("/").split("/")[0]
        normalized_path = f"/{short_code}"
        url_type = "short_link"
        message = "This is a valid pin.it short link."

    normalized_url = urlunsplit(("https", hostname, normalized_path, parsed.query, ""))
    return {
        "url": normalized_url,
        "type": url_type,
        "host": hostname,
        "message": message,
    }


def _normalize_media_url(raw_url: Any) -> str:
    """Validate a direct media URL against syntax, scheme, host and allow-list rules."""
    if not isinstance(raw_url, str):
        raise ApiError("Enter a direct media URL.", 400, "empty_url")

    candidate = raw_url.strip()
    if not candidate:
        raise ApiError("Enter a direct media URL.", 400, "empty_url")
    if len(candidate) > MAX_URL_LENGTH:
        raise ApiError("That URL is too long.", 400, "malformed_url")
    if any(character.isspace() for character in candidate) or "\\" in candidate:
        raise ApiError("That media URL is malformed.", 400, "malformed_url")

    try:
        parsed = urlsplit(candidate)
        port = parsed.port
    except ValueError:
        raise ApiError("That media URL is malformed.", 400, "malformed_url")

    if parsed.scheme.lower() != "https":
        raise ApiError("Only HTTPS media URLs are supported.", 400, "insecure_scheme")
    if parsed.username or parsed.password:
        raise ApiError("That media URL is malformed.", 400, "malformed_url")
    if port not in (None, 443):
        raise ApiError("Only the standard HTTPS port is supported.", 400, "malformed_url")

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        raise ApiError("That media URL is missing a hostname.", 400, "malformed_url")

    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise ApiError("IP address URLs are not allowed.", 400, "blocked_address")

    try:
        ascii_hostname = hostname.encode("idna").decode("ascii")
    except UnicodeError:
        raise ApiError("That hostname is invalid.", 400, "invalid_hostname")

    allowed_domains = app.config["PINSAVE_ALLOWED_MEDIA_DOMAINS"]
    if not allowed_domains:
        raise ApiError(
            "No authorized media domains are configured on this server.",
            503,
            "no_authorized_sources",
        )
    if not _host_is_allowed(ascii_hostname, allowed_domains):
        raise ApiError(
            "That domain is not on the authorized media allow-list.",
            403,
            "domain_not_allowed",
        )

    path = parsed.path or "/"
    if any(segment == ".." for segment in unquote(path).split("/")):
        raise ApiError("That URL path is not allowed.", 400, "invalid_path")

    safe_path = quote(path, safe="/%:@!$&'()*+,;=~-._")
    safe_query = quote(parsed.query, safe="/?%:@!$&'()*+,;=~-._")
    return urlunsplit(("https", ascii_hostname, safe_path, safe_query, ""))


def _resolve_public_addresses(hostname: str, port: int = 443) -> List[str]:
    """Resolve a hostname and refuse any private, loopback or reserved address."""
    try:
        address_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ApiError("The media host could not be resolved.", 502, "dns_error")

    addresses: List[str] = []
    for info in address_info:
        raw_address = info[4][0]
        candidate = raw_address.split("%")[0]
        try:
            parsed_address = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if not parsed_address.is_global:
            raise ApiError(
                "The media host resolves to a private or restricted network address, so it was blocked.",
                403,
                "blocked_address",
            )
        addresses.append(candidate)

    if not addresses:
        raise ApiError("The media host could not be resolved.", 502, "dns_error")
    return list(dict.fromkeys(addresses))


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection that connects to an already validated IP address."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        resolved_ip: str,
        timeout: float,
        context: ssl.SSLContext,
    ) -> None:
        super().__init__(host=host, port=port, timeout=timeout, context=context)
        self._resolved_ip = resolved_ip

    def connect(self) -> None:
        raw_socket = socket.create_connection((self._resolved_ip, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)
        except Exception:
            raw_socket.close()
            raise


def _open_connection(url: str, method: str, headers: Optional[Dict[str, str]] = None):
    parsed = urlsplit(url)
    hostname = parsed.hostname or ""
    addresses = _resolve_public_addresses(hostname)

    request_target = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
    request_headers = {
        "User-Agent": "PinSave/1.0 (permission-first media downloader)",
        "Accept": "*/*",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if headers:
        request_headers.update(headers)

    ssl_context = ssl.create_default_context()
    last_error: Optional[Exception] = None

    for address in addresses:
        connection = _PinnedHTTPSConnection(
            hostname,
            443,
            resolved_ip=address,
            timeout=app.config["PINSAVE_CONNECT_TIMEOUT"],
            context=ssl_context,
        )
        try:
            connection.request(method, request_target, headers=request_headers)
            response = connection.getresponse()
            if connection.sock is not None:
                connection.sock.settimeout(app.config["PINSAVE_READ_TIMEOUT"])
            return connection, response
        except (OSError, http.client.HTTPException, ssl.SSLError, UnicodeError) as error:
            last_error = error
            try:
                connection.close()
            except Exception:
                pass

    app.logger.warning(
        "Authorized media connection failed (%s).", type(last_error).__name__ if last_error else "unknown"
    )
    raise ApiError("Could not connect to the authorized media source.", 502, "connection_failed")


def _request_media(
    url: str, method: str = "GET", headers: Optional[Dict[str, str]] = None
):
    """Send a request while re-validating every redirect target."""
    current_url = url
    max_redirects = app.config["PINSAVE_MAX_REDIRECTS"]

    for redirect_count in range(max_redirects + 1):
        connection, response = _open_connection(current_url, method, headers)

        if response.status in {301, 302, 303, 307, 308}:
            location = response.getheader("Location")
            try:
                response.read(2048)
            except Exception:
                pass
            response.close()
            connection.close()

            if not location:
                raise ApiError("The media source returned an invalid redirect.", 502, "invalid_redirect")
            if redirect_count >= max_redirects:
                raise ApiError("The media source redirected too many times.", 502, "too_many_redirects")

            try:
                next_url = _normalize_media_url(urljoin(current_url, location))
            except ApiError:
                raise ApiError(
                    "The media source redirected to a URL that is not authorized.",
                    502,
                    "unsafe_redirect",
                )
            current_url = next_url
            continue

        return connection, response

    raise ApiError("The media source redirected too many times.", 502, "too_many_redirects")


def _response_content_type(response) -> str:
    raw_content_type = response.getheader("Content-Type") or ""
    return raw_content_type.split(";", 1)[0].strip().lower()


def _content_size(response) -> Optional[int]:
    content_range = response.getheader("Content-Range")
    if content_range and "/" in content_range:
        total = content_range.rsplit("/", 1)[-1].strip()
        if total.isdigit():
            return int(total)

    raw_length = response.getheader("Content-Length")
    if raw_length and raw_length.strip().isdigit():
        return int(raw_length.strip())
    return None


def _is_supported_media_type(content_type: str) -> bool:
    return content_type.startswith("video/") or content_type.startswith("audio/") or (
        content_type in GENERIC_MEDIA_TYPES
    )


def _sanitize_filename(raw_name: Optional[str], fallback: str = "pinsave-download") -> str:
    if not raw_name:
        return fallback

    candidate = unquote(str(raw_name)).replace("\\", "/").split("/")[-1]
    candidate = re.sub(r"[\x00-\x1f\x7f]", "", candidate)
    candidate = FILENAME_ILLEGAL_PATTERN.sub("_", candidate).strip(" .")
    if not candidate or candidate.lower() in {".", ".."}:
        candidate = fallback

    if len(candidate) > MAX_FILENAME_LENGTH:
        stem, extension = os.path.splitext(candidate)
        candidate = stem[: MAX_FILENAME_LENGTH - len(extension)] + extension
    return candidate


def _extension_for(content_type: str, url: str) -> str:
    path = unquote(urlsplit(url).path)
    _, extension = os.path.splitext(path)
    if extension and EXTENSION_PATTERN.fullmatch(extension):
        return extension.lower()
    return MIME_EXTENSION_MAP.get(content_type, "")


def _filename_from_response(response, url: str, content_type: str) -> str:
    disposition = response.getheader("Content-Disposition")
    if disposition:
        try:
            _, options = parse_options_header(disposition)
        except Exception:
            options = {}
        raw_filename = options.get("filename*") or options.get("filename")
        if raw_filename:
            filename = _sanitize_filename(raw_filename)
            if filename:
                return filename

    path_name = _sanitize_filename(os.path.basename(unquote(urlsplit(url).path)))
    if path_name and path_name != "pinsave-download":
        return path_name
    return "pinsave-download" + _extension_for(content_type, url)


def _http_status_error(status_code: int) -> ApiError:
    if status_code == 404:
        return ApiError("The media file could not be found.", 404, "not_found")
    if status_code in {401, 403}:
        return ApiError("The media source refused access to that file.", 403, "access_denied")
    if status_code == 429:
        return ApiError("The media source is rate limiting requests. Try again later.", 429, "rate_limited")
    if status_code >= 500:
        return ApiError("The media source is temporarily unavailable.", 502, "upstream_error")
    return ApiError("The media source could not provide that file.", 502, "upstream_error")


def _inspect_media_url(url: str) -> Dict[str, Any]:
    connection, response = _request_media(url, method="HEAD")
    content_type = _response_content_type(response)

    if response.status >= 400:
        response.close()
        connection.close()
        raise _http_status_error(response.status)

    if not content_type:
        response.close()
        connection.close()
        connection, response = _request_media(url, method="GET", headers={"Range": "bytes=0-0"})
        content_type = _response_content_type(response)
        if response.status >= 400:
            response.close()
            connection.close()
            raise _http_status_error(response.status)

    if not _is_supported_media_type(content_type):
        response.close()
        connection.close()
        raise ApiError(
            "That URL does not point to a supported media file.", 415, "unsupported_media_type"
        )

    size_bytes = _content_size(response)
    filename = _filename_from_response(response, url, content_type)
    response.close()
    connection.close()

    return {
        "url": url,
        "domain": urlsplit(url).hostname or "",
        "filename": filename,
        "content_type": content_type,
        "size_bytes": size_bytes,
        "preview_supported": content_type in BROWSER_VIDEO_TYPES,
    }


def _download_media_to_temp(url: str) -> Dict[str, Any]:
    connection, response = _request_media(url, method="GET")

    try:
        if response.status >= 400:
            raise _http_status_error(response.status)
        if response.status not in {200, 206}:
            raise ApiError("The media source returned an unexpected response.", 502, "upstream_error")

        content_type = _response_content_type(response)
        if not content_type:
            raise ApiError("The media source did not report a file type.", 415, "missing_content_type")
        if not _is_supported_media_type(content_type):
            raise ApiError(
                "That URL does not point to a supported media file.", 415, "unsupported_media_type"
            )

        max_bytes = app.config["PINSAVE_MAX_DOWNLOAD_BYTES"]
        declared_size = _content_size(response)
        if declared_size is not None and declared_size > max_bytes:
            raise ApiError(
                "That file is larger than the configured download limit.", 413, "file_too_large"
            )

        filename = _filename_from_response(response, url, content_type)
        extension = _extension_for(content_type, url)

        file_descriptor, file_path = tempfile.mkstemp(dir=DOWNLOAD_TEMP_DIR, suffix=extension)
        downloaded_bytes = 0
        deadline = time.monotonic() + app.config["PINSAVE_TOTAL_TIMEOUT"]

        try:
            with os.fdopen(file_descriptor, "wb") as file_handle:
                while True:
                    if time.monotonic() > deadline:
                        raise ApiError("The media download timed out.", 504, "download_timeout")
                    try:
                        chunk = response.read(DOWNLOAD_CHUNK_SIZE)
                    except socket.timeout:
                        raise ApiError("The media download timed out.", 504, "download_timeout")
                    except (OSError, http.client.HTTPException):
                        raise ApiError("The media connection was interrupted.", 502, "download_failed")
                    if not chunk:
                        break
                    downloaded_bytes += len(chunk)
                    if downloaded_bytes > max_bytes:
                        raise ApiError(
                            "That file is larger than the configured download limit.",
                            413,
                            "file_too_large",
                        )
                    file_handle.write(chunk)
        except Exception:
            try:
                os.unlink(file_path)
            except OSError:
                pass
            raise

        return {
            "path": file_path,
            "filename": filename,
            "content_type": content_type,
            "size_bytes": downloaded_bytes,
        }
    finally:
        try:
            response.close()
        except Exception:
            pass
        try:
            connection.close()
        except Exception:
            pass


def _cleanup_expired_downloads() -> None:
    cutoff = time.time() - app.config["PINSAVE_DOWNLOAD_TTL_SECONDS"]
    expired: List[Dict[str, Any]] = []

    with _download_lock:
        for download_id, entry in list(_download_registry.items()):
            if entry["created_at"] < cutoff:
                expired.append(_download_registry.pop(download_id))

    for entry in expired:
        try:
            os.unlink(entry["path"])
        except OSError:
            pass


def _remove_temp_file(file_path: str) -> None:
    try:
        os.unlink(file_path)
    except OSError:
        pass


def _temporary_file_stream(file_path: str):
    """Stream a prepared file and delete it as soon as the response is finished."""
    try:
        with open(file_path, "rb") as file_handle:
            while True:
                chunk = file_handle.read(DOWNLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                yield chunk
    finally:
        _remove_temp_file(file_path)


def _json_payload() -> Dict[str, Any]:
    if not request.is_json:
        raise ApiError("Send a JSON request body.", 415, "invalid_request")
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError("The request body must be a JSON object.", 400, "invalid_json")
    return payload


@app.get("/")
def index():
    _cleanup_expired_downloads()
    return render_template("index.html")


@app.post("/api/validate-pin")
def validate_pin():
    payload = _json_payload()
    result = validate_pinterest_url(payload.get("url"))
    return jsonify({"ok": True, **result})


@app.post("/api/media/metadata")
def media_metadata():
    payload = _json_payload()
    normalized_url = _normalize_media_url(payload.get("url"))
    media = _inspect_media_url(normalized_url)
    return jsonify({"ok": True, "media": media})


@app.post("/api/media/download")
def media_download():
    payload = _json_payload()
    normalized_url = _normalize_media_url(payload.get("url"))
    _cleanup_expired_downloads()

    downloaded = _download_media_to_temp(normalized_url)
    download_id = secrets.token_urlsafe(32)

    with _download_lock:
        _download_registry[download_id] = {
            "path": downloaded["path"],
            "filename": downloaded["filename"],
            "content_type": downloaded["content_type"],
            "size_bytes": downloaded["size_bytes"],
            "created_at": time.time(),
        }

    return jsonify(
        {
            "ok": True,
            "download_id": download_id,
            "filename": downloaded["filename"],
            "content_type": downloaded["content_type"],
            "size_bytes": downloaded["size_bytes"],
        }
    )


@app.get("/api/media/files/<download_id>")
def media_file(download_id: str):
    if not DOWNLOAD_ID_PATTERN.fullmatch(download_id):
        raise ApiError("That download was not found.", 404, "not_found")

    with _download_lock:
        entry = _download_registry.pop(download_id, None)

    if entry is None:
        raise ApiError("That download has expired. Please start the download again.", 404, "download_expired")

    try:
        response = send_file(
            entry["path"],
            as_attachment=True,
            download_name=entry["filename"],
            mimetype=entry["content_type"],
            conditional=False,
        )
    except Exception:
        _remove_temp_file(entry["path"])
        raise ApiError("That download is no longer available.", 404, "download_expired")

    response.response = _temporary_file_stream(entry["path"])
    response.direct_passthrough = False
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    response.call_on_close(lambda: _remove_temp_file(entry["path"]))
    return response


@app.errorhandler(ApiError)
def handle_api_error(error: ApiError):
    return jsonify({"ok": False, "error": error.message, "code": error.code}), error.status_code


@app.errorhandler(HTTPException)
def handle_http_error(error: HTTPException):
    if request.path.startswith("/api/"):
        code = (error.name or "http_error").lower().replace(" ", "_")
        return jsonify({"ok": False, "error": error.description, "code": code}), error.code or 500
    return error


@app.errorhandler(Exception)
def handle_unexpected_error(error: Exception):
    app.logger.exception("Unhandled error while processing a request: %s", type(error).__name__)
    if request.path.startswith("/api/"):
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "Something went wrong on the server. Please try again.",
                    "code": "server_error",
                }
            ),
            500,
        )
    return "Something went wrong on the server. Please try again.", 500


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG", "0") == "1",
    )
