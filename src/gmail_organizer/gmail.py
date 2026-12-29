"""Thin wrapper over the Gmail API that can only ever ask for message metadata.

Every ``messages.get`` goes through ``_get_metadata``, which hard-codes ``format="metadata"`` and an
explicit header allow-list. Nothing in this module can request bodies, raw messages or attachments.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parseaddr, parsedate_to_datetime

METADATA_HEADERS = (
    "From",
    "Subject",
    "Date",
    "Content-Type",
    "Authentication-Results",
    "List-Unsubscribe",
    "List-Unsubscribe-Post",
)

BATCH_SIZE = 50  # Gmail recommends at most 50 calls per batch request.


@dataclass(frozen=True)
class Message:
    id: str
    thread_id: str
    sender_name: str
    sender_email: str
    subject: str
    date: datetime | None
    label_ids: tuple[str, ...] = ()
    has_attachment: bool = False
    headers: dict[str, str] = field(default_factory=dict, compare=False, repr=False)

    @property
    def sender_domain(self) -> str:
        return self.sender_email.rpartition("@")[2].lower()


def parse_message(raw: dict) -> Message:
    """Build a ``Message`` from a ``format=metadata`` API response."""
    headers: dict[str, str] = {}
    for h in raw.get("payload", {}).get("headers", []):
        # Keep the first occurrence; Authentication-Results may repeat, the topmost is the
        # one added by Google's own receiving server.
        headers.setdefault(h["name"].lower(), h["value"])
    name, email = parseaddr(headers.get("from", ""))
    try:
        date = parsedate_to_datetime(headers["date"]) if "date" in headers else None
    except (TypeError, ValueError):
        date = None
    # Metadata responses carry no MIME parts, so this is a heuristic: multipart/mixed is how
    # mail with attachments is normally sent.
    has_attachment = headers.get("content-type", "").lower().startswith("multipart/mixed")
    return Message(
        id=raw["id"],
        thread_id=raw.get("threadId", ""),
        sender_name=name,
        sender_email=email.lower(),
        subject=headers.get("subject", ""),
        date=date,
        label_ids=tuple(raw.get("labelIds", ())),
        has_attachment=has_attachment,
        headers=headers,
    )


class GmailClient:
    def __init__(self, service) -> None:
        self._svc = service

    @classmethod
    def from_credentials(cls, creds) -> GmailClient:
        from googleapiclient.discovery import build

        return cls(build("gmail", "v1", credentials=creds, cache_discovery=False))

    def _get_metadata(self, message_id: str):
        return (
            self._svc.users()
            .messages()
            .get(
                userId="me",
                id=message_id,
                format="metadata",
                metadataHeaders=list(METADATA_HEADERS),
            )
        )

    def list_ids(self, limit: int, label_ids: Iterable[str] = ("INBOX",)) -> list[str]:
        """Newest-first message ids. ``q`` is deliberately unused: gmail.metadata forbids it."""
        ids: list[str] = []
        page_token = None
        while len(ids) < limit:
            resp = (
                self._svc.users()
                .messages()
                .list(
                    userId="me",
                    labelIds=list(label_ids),
                    maxResults=min(500, limit - len(ids)),
                    pageToken=page_token,
                )
                .execute()
            )
            ids.extend(m["id"] for m in resp.get("messages", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return ids[:limit]

    def get_messages(self, ids: list[str]) -> list[Message]:
        """Fetch metadata for ``ids`` in batches, preserving input order."""
        results: dict[str, Message] = {}
        errors: list[str] = []

        def _cb(request_id, response, exception):
            if exception is not None:
                errors.append(f"{request_id}: {exception}")
            else:
                results[request_id] = parse_message(response)

        for start in range(0, len(ids), BATCH_SIZE):
            batch = self._svc.new_batch_http_request(callback=_cb)
            for mid in ids[start : start + BATCH_SIZE]:
                batch.add(self._get_metadata(mid), request_id=mid)
            batch.execute()
        if errors:
            raise RuntimeError("Some messages could not be fetched:\n" + "\n".join(errors))
        return [results[i] for i in ids if i in results]

    def recent(self, limit: int = 20) -> list[Message]:
        return self.get_messages(self.list_ids(limit))
