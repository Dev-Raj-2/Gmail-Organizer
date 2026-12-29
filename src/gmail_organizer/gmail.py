"""Thin wrapper over the Gmail API that can only ever ask for message metadata.

Every ``messages.get`` goes through ``_get_metadata``, which hard-codes ``format="metadata"`` and an
explicit header allow-list. Nothing in this module can request bodies, raw messages or attachments.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterable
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

# Gmail allows 50 calls per batch, but each counts against a per-user concurrency limit, so a full
# batch of metadata gets is often refused with 429. Smaller batches plus retries stay under it.
BATCH_SIZE = 20
MAX_ATTEMPTS = 6
RETRY_STATUSES = {429, 500, 502, 503}


class GmailError(RuntimeError):
    """A Gmail call failed for good (after retries, or with a non-retryable error)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class HistoryExpired(GmailError):
    """The stored historyId is too old for Gmail to answer; a full sync is needed."""


# Pause between metadata batches. Each get costs 5 of the 250 quota units a user may spend per
# second, so 20 gets every half second stays well inside it.
BATCH_PAUSE = 0.5


def _status(exc: Exception) -> int | None:
    resp = getattr(exc, "resp", None)
    status = getattr(resp, "status", None)
    return int(status) if status is not None else None


def _retryable(exc: Exception) -> bool:
    """429/5xx, and 403s that are really rate limits (Gmail reports both ways)."""
    status = _status(exc)
    if status in RETRY_STATUSES:
        return True
    return status == 403 and "ratelimitexceeded" in str(exc).lower()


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
    internal_ms: int = 0  # when Gmail received it, for newest-first ordering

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
        internal_ms=int(raw.get("internalDate") or 0),
    )


class GmailClient:
    def __init__(self, service, sleep: Callable[[float], None] = time.sleep) -> None:
        self._svc = service
        self._sleep = sleep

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

    def list_ids(
        self, limit: int | None = None, label_ids: Iterable[str] = ("INBOX",)
    ) -> list[str]:
        """Newest-first message ids; all of them when ``limit`` is None.

        ``q`` is deliberately unused: the gmail.metadata scope forbids it.
        """
        ids: list[str] = []
        page_token = None
        while limit is None or len(ids) < limit:
            resp = self._execute(
                self._svc.users()
                .messages()
                .list(
                    userId="me",
                    labelIds=list(label_ids),
                    maxResults=500 if limit is None else min(500, limit - len(ids)),
                    pageToken=page_token,
                )
            )
            ids.extend(m["id"] for m in resp.get("messages", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return ids if limit is None else ids[:limit]

    def get_messages(
        self,
        ids: list[str],
        progress: Callable[[int, int], None] | None = None,
        missing_ok: bool = False,
    ) -> list[Message]:
        """Fetch metadata for ``ids`` in batches, retrying rate-limited ones; keeps input order.

        With ``missing_ok``, messages deleted since (404) are skipped instead of failing.
        """
        results: dict[str, Message] = {}
        pending = list(ids)
        for attempt in range(MAX_ATTEMPTS):
            retry: list[str] = []
            fatal: list[str] = []

            def _cb(request_id, response, exception, retry=retry, fatal=fatal):
                if exception is None:
                    results[request_id] = parse_message(response)
                elif _retryable(exception):
                    retry.append(request_id)
                elif missing_ok and _status(exception) == 404:
                    pass
                else:
                    fatal.append(f"{request_id}: {exception}")

            for start in range(0, len(pending), BATCH_SIZE):
                if start:
                    self._sleep(BATCH_PAUSE)
                batch = self._svc.new_batch_http_request(callback=_cb)
                for mid in pending[start : start + BATCH_SIZE]:
                    batch.add(self._get_metadata(mid), request_id=mid)
                batch.execute()
                if progress and attempt == 0:
                    progress(min(start + BATCH_SIZE, len(pending)), len(pending))
            if fatal:
                raise GmailError("Some messages could not be fetched:\n" + "\n".join(fatal))
            if not retry:
                break
            pending = retry
            if attempt + 1 < MAX_ATTEMPTS:
                self._sleep(min(32.0, 2.0**attempt) + random.uniform(0, 1))  # noqa: S311
        else:
            raise GmailError(
                f"Gmail kept rate-limiting {len(pending)} messages; try again in a minute."
            )
        return [results[i] for i in ids if i in results]

    def recent(
        self, limit: int | None = 20, progress: Callable[[int, int], None] | None = None
    ) -> list[Message]:
        return self.get_messages(self.list_ids(limit), progress)

    def get_profile(self) -> dict:
        """{"emailAddress", "historyId", ...} for the signed-in account."""
        return self._execute(self._svc.users().getProfile(userId="me"))

    def history_changes(self, start_history_id: str) -> tuple[list[tuple], str]:
        """Changes since ``start_history_id``, oldest first, and the newest historyId.

        Each change is ("added" | "deleted", id, ()) or ("labels", id, (added, removed)).
        Raises ``HistoryExpired`` when Gmail no longer keeps history that far back.
        """
        changes: list[tuple] = []
        page_token = None
        newest = start_history_id
        while True:
            try:
                resp = self._execute(
                    self._svc.users()
                    .history()
                    .list(
                        userId="me",
                        startHistoryId=start_history_id,
                        maxResults=500,
                        pageToken=page_token,
                    )
                )
            except GmailError as exc:
                if exc.status == 404:
                    raise HistoryExpired(str(exc), 404) from exc
                raise
            for record in resp.get("history", []):
                for item in record.get("messagesAdded", []):
                    changes.append(("added", item["message"]["id"], ()))
                for item in record.get("messagesDeleted", []):
                    changes.append(("deleted", item["message"]["id"], ()))
                for item in record.get("labelsAdded", []):
                    changes.append(("labels", item["message"]["id"], (item["labelIds"], [])))
                for item in record.get("labelsRemoved", []):
                    changes.append(("labels", item["message"]["id"], ([], item["labelIds"])))
            newest = resp.get("historyId", newest)
            page_token = resp.get("nextPageToken")
            if not page_token:
                return changes, str(newest)

    # --- changes (need the gmail.modify scope) -------------------------------------------------
    # Only labels are ever changed. There is no delete, and trash arrives with confirmation in
    # step 7. INBOX is never removed here, so nothing is archived either.

    def _execute(self, request):
        """Execute one request, retrying rate limits and server errors with backoff."""
        for attempt in range(MAX_ATTEMPTS):
            try:
                return request.execute()
            except Exception as exc:
                if not _retryable(exc) or attempt + 1 == MAX_ATTEMPTS:
                    raise GmailError(f"Gmail request failed: {exc}", _status(exc)) from exc
                self._sleep(min(32.0, 2.0**attempt) + random.uniform(0, 1))  # noqa: S311
        raise AssertionError("unreachable")

    def list_labels(self) -> dict[str, str]:
        """Return {label name: label id} for every label in the mailbox."""
        resp = self._execute(self._svc.users().labels().list(userId="me"))
        return {lab["name"]: lab["id"] for lab in resp.get("labels", [])}

    def ensure_labels(self, names: Iterable[str]) -> dict[str, str]:
        """Create any missing labels (parents first) and return {name: id} for ``names``."""
        existing = self.list_labels()
        wanted: list[str] = []
        for name in names:
            parts = name.split("/")
            for i in range(1, len(parts) + 1):
                prefix = "/".join(parts[:i])
                if prefix not in wanted:
                    wanted.append(prefix)
        for name in wanted:
            if name not in existing:
                body = {
                    "name": name,
                    "labelListVisibility": "labelShow",
                    "messageListVisibility": "show",
                }
                created = self._execute(self._svc.users().labels().create(userId="me", body=body))
                existing[name] = created["id"]
        return {n: existing[n] for n in names}

    def batch_modify(
        self, ids: list[str], add: Iterable[str] = (), remove: Iterable[str] = ()
    ) -> None:
        """Add and/or remove label ids on up to any number of messages (1000 per call)."""
        add, remove = list(add), list(remove)
        if "INBOX" in remove:
            raise ValueError("refusing to remove INBOX: archiving is not supported")
        if not ids or not (add or remove):
            return
        for start in range(0, len(ids), 1000):
            body = {"ids": ids[start : start + 1000], "addLabelIds": add, "removeLabelIds": remove}
            self._execute(self._svc.users().messages().batchModify(userId="me", body=body))
