import uuid
from typing import Literal
from urllib.parse import urlsplit

import httpx
from django.conf import settings

ErrorKind = Literal["temporary", "message", "credential"]

TEMPORARY_CODES = frozenset({1, 2, 4, 80007, 130429, 131000})
CREDENTIAL_CODES = frozenset({190, 10}) | frozenset(range(200, 300))
TIMEOUT_SECONDS = 15.0
MAX_MEDIA_BYTES = 16 * 1024 * 1024
MEDIA_HOST_SUFFIXES = (".fbsbx.com", ".whatsapp.net", ".facebook.com")


class GraphError(Exception):
    def __init__(self, kind: ErrorKind, code: int | None = None, detail: str = ""):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.code = code
        self.detail = detail


def classify_error(http_status: int, code: int | None) -> str:
    """PROVISIONAL table: to be reviewed against the real Meta API.

    temporary: retry later (5xx, 429, codes 1, 2, 4, 80007, 130429, 131000).
    credential: token/permission problem (190, 10, 200-299, HTTP 401).
    message: everything else; when in doubt, the message fails, not the connection.
    """
    if http_status >= 500 or http_status == 429 or code in TEMPORARY_CODES:
        return "temporary"
    if http_status == 401 or code in CREDENTIAL_CODES:
        return "credential"
    return "message"


def _trusted_media_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    return parts.scheme == "https" and host.endswith(MEDIA_HOST_SUFFIXES)


class GraphClient:
    def __init__(self, token: str, phone_number_id: str, *, http: httpx.Client | None = None):
        self._token = token
        self.phone_number_id = phone_number_id
        self._http = http or httpx.Client(timeout=TIMEOUT_SECONDS)

    def close(self) -> None:
        self._http.close()

    def _url(self, path: str) -> str:
        base = settings.WHATSAPP_GRAPH_BASE.rstrip("/")
        return f"{base}/{settings.WHATSAPP_GRAPH_VERSION}/{path}"

    def _scrub(self, text: str) -> str:
        return text.replace(self._token, "[redacted]") if self._token else text

    def _request(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = self._http.request(
                method, self._url(path),
                headers={"Authorization": f"Bearer {self._token}"}, **kwargs,
            )
        except httpx.TransportError as exc:
            raise GraphError("temporary", None, self._scrub(type(exc).__name__)) from None
        if response.status_code >= 400:
            try:
                body = response.json()
                error = body.get("error", {}) if isinstance(body, dict) else {}
            except (ValueError, TypeError):
                error = {}
            code = error.get("code") if isinstance(error, dict) else None
            code = code if isinstance(code, int) else None
            message = error.get("message", "") if isinstance(error, dict) else ""
            detail = self._scrub(str(message) or f"HTTP {response.status_code}")[:300]
            raise GraphError(classify_error(response.status_code, code), code, detail)
        try:
            return response.json()
        except ValueError:
            raise GraphError("temporary", None, "Resposta inválida da Meta.") from None

    def get_phone_number(self) -> dict:
        return self._request("GET", self.phone_number_id)

    def send_text(self, to: str, body: str) -> str:
        data = self._request("POST", f"{self.phone_number_id}/messages", json={
            "messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": body},
        })
        try:
            return data["messages"][0]["id"]
        except (KeyError, IndexError, TypeError):
            raise GraphError("temporary", None, "Resposta inválida da Meta.") from None

    def download_media(self, media_id: str) -> bytes:
        """Two steps: GET /{media_id} gives the temporary URL, then GET that URL (same token)."""
        if not (isinstance(media_id, str) and media_id.isascii() and media_id.isdigit()):
            raise GraphError("message", None, "Identificador de mídia inválido.")
        data = self._request("GET", media_id)
        url = data.get("url") if isinstance(data, dict) else None
        if not isinstance(url, str) or not _trusted_media_url(url):
            raise GraphError("message", None, "Mídia sem endereço válido.")
        try:
            with self._http.stream("GET", url, headers={
                    "Authorization": f"Bearer {self._token}"}) as response:
                if response.status_code >= 400:
                    raise GraphError(classify_error(response.status_code, None), None,
                                     f"HTTP {response.status_code}")
                length = response.headers.get("content-length", "")
                if length.isdigit() and int(length) > MAX_MEDIA_BYTES:
                    raise GraphError("message", None, "Mídia acima do limite.")
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_MEDIA_BYTES:
                        raise GraphError("message", None, "Mídia acima do limite.")
        except httpx.HTTPError as exc:
            raise GraphError("temporary", None, self._scrub(type(exc).__name__)) from None
        return bytes(content)


class FakeGraphClient:
    sent: list[tuple[str, str]] = []

    def __init__(self, token: str, phone_number_id: str, **kwargs):
        self.phone_number_id = phone_number_id

    def close(self) -> None:
        pass

    def get_phone_number(self) -> dict:
        return {"id": self.phone_number_id}

    def send_text(self, to: str, body: str) -> str:
        FakeGraphClient.sent.append((to, body))
        return f"wamid.fake-{uuid.uuid4()}"

    def download_media(self, media_id: str) -> bytes:
        return b"fake-audio"


def get_graph_client(connection) -> GraphClient | FakeGraphClient:
    cls = FakeGraphClient if settings.WHATSAPP_FAKE_GRAPH else GraphClient
    return cls(connection.get_token(), connection.phone_number_id)
