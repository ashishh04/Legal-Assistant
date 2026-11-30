"""Keep the document index current while the app runs, so a new document can be searched and quoted at once.

Two feeds, both through the same pipeline as ``python -m ferrero.sync`` (read the file, tie it to its case, check it,
index it with the case's access group):

* **uploads** - documents added in Ferrero (a case's evidence: letters, invoices, counsel documents, e-mails,
  spreadsheets ...). Indexed seconds after they are added, indexed again when their details change, and dropped when
  withdrawn or deleted. The case they were added to decides who may read them.
* **library** - the document library: SharePoint through Microsoft Graph when ``FERRERO_SP_*`` are set, otherwise the
  documents folder. Checked every ``FERRERO_SYNC_MINUTES`` for new, changed and removed files, and whenever someone
  asks ("Check for new documents" on the Documents page).

One background thread runs the feeds, one run at a time. Scanned PDFs take their text from the text-recognition cache,
and from the OCR server when ``FERRERO_OCR_URL`` is set; the in-process OCR model is never run here (it takes minutes
per page on a CPU), so a new scan waits for ``python -m ferrero.ocr`` or the server and is indexed on a later check.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..casemodel import CaseModel
from ..config import Settings
from .index import DocumentIndex
from .runner import SyncResult, run_sync, write_status
from .sources import Changes, LocalFolderSource, SharePointSource, SourceFile, _supported, load_manifest, manifest_next_to

if TYPE_CHECKING:
    from ..ocr.reader import OcrReader
    from ..records import CaseRecords

log = logging.getLogger(__name__)
UPLOADS = "ferrero"  # the `source` of documents uploaded in the app, in the index's documents table
SP_SETTINGS = ("FERRERO_SP_TENANT_ID", "FERRERO_SP_CLIENT_ID", "FERRERO_SP_CLIENT_SECRET", "FERRERO_SP_HOSTNAME")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class UploadedDocuments:
    """Documents uploaded to cases in Ferrero, as a document source (the records say which case each belongs to)."""
    name = UPLOADS

    def __init__(self, records: CaseRecords):
        self.records = records

    def changes(self, cursor: str | None = None) -> Changes:
        files = []
        for e in self.records.indexable_evidence():
            if not _supported(e["file_name"]):
                continue  # photos, Outlook .msg files ...: kept as evidence, not indexed
            # the file itself never changes (it is stored under its fingerprint); its category and title can
            version = hashlib.sha1(f"{e['sha256']}|{e['category']}|{e['title']}".encode()).hexdigest()[:20]
            folder = f"/sites/Legal/Cases/{e['country'] or 'Other'}/{e['case_id']}/Evidence"
            files.append(SourceFile(
                key=e["evidence_id"], name=e["file_name"], library_path=f"{folder}/{e['file_name']}", version=version,
                modified_at=e["uploaded_at"], read=partial(self.records.evidence_bytes, e["sha256"]),
                hints={"case_id": e["case_id"], "doc_id": e["evidence_id"], "doc_type": e["category"]},
            ))
        return Changes(files, [], complete=True, cursor=None)


def library_source(settings: Settings, model: CaseModel) -> tuple[Any | None, str | None]:
    """(source, description): SharePoint when it is configured, else the documents folder; (None, None) when neither."""
    env = os.environ
    if all(env.get(k) for k in SP_SETTINGS):
        site, library = env.get("FERRERO_SP_SITE_PATH", "Legal"), env.get("FERRERO_SP_LIBRARY", "Cases")
        return (SharePointSource(env["FERRERO_SP_TENANT_ID"], env["FERRERO_SP_CLIENT_ID"], env["FERRERO_SP_CLIENT_SECRET"],
                                 env["FERRERO_SP_HOSTNAME"], site_path=site, library=library),
                f"SharePoint · {site} / {library}")
    folder = settings.documents_dir
    if not folder.is_dir():
        return None, None
    manifest_path = manifest_next_to(folder)
    manifest = load_manifest(manifest_path) if manifest_path else None
    return (LocalFolderSource(folder, library_path_for=lambda name: (model.catalogue_entry(name) or {}).get("library_path"),
                              manifest=manifest),
            f"Document folder · {folder.name}")


def live_reader(settings: Settings) -> OcrReader | None:
    """Recognised text for scans: the OCR cache, plus the OCR server when one is configured (never the local model)."""
    if settings.ocr_engine == "off":
        return None
    from ..ocr.reader import OcrReader
    from ..ocr.results import OcrCache

    engine = None
    if settings.ocr_url and settings.ocr_engine in ("auto", "server"):
        from ..ocr.engines import make_engine

        engine = make_engine(settings, "server")
    return OcrReader(OcrCache(settings.ocr_dir), engine, min_confidence=settings.ocr_min_confidence,
                     review_confidence=settings.ocr_review_confidence)


@dataclass
class Feed:
    """What the Documents page shows about one feed."""
    name: str                       # uploads | library
    source: str | None              # where it reads from, in words; None: not connected
    interval_minutes: int = 0       # how often it is checked on its own (0: only when asked or on changes)
    running: bool = False
    last_run: str | None = None     # UTC, ISO 8601
    last_added: int = 0             # indexed (new or changed) in the last run
    last_waiting: int = 0           # scans waiting for text recognition, or files to retry
    last_skipped: int = 0
    last_removed: int = 0
    last_error: str | None = None
    next_run: str | None = None


class LiveIndexer:
    """The background thread that keeps the index current (see the module docstring)."""

    def __init__(self, settings: Settings, model: CaseModel, records: CaseRecords, index_path: Path):
        self.settings, self.model, self.records = settings, model, records
        self.index = DocumentIndex(index_path)  # writable: the same file the assistant reads
        self.uploads = UploadedDocuments(records)
        try:
            self.library, described = library_source(settings, model)
        except Exception as e:  # a misconfigured library must not stop the app
            log.warning("Document library not available for live indexing: %s", e)
            self.library, described = None, None
        try:
            self.ocr = live_reader(settings)
        except BaseException as e:  # make_engine reports a bad OCR set-up with SystemExit
            log.warning("Text recognition not available for live indexing: %s", e)
            self.ocr = None
        self.interval = max(0, settings.sync_minutes) * 60
        self.feeds = {"uploads": Feed("uploads", "Uploaded in Ferrero"),
                      "library": Feed("library", described, settings.sync_minutes if described else 0)}
        self._wanted: set[str] = set()
        self._guard = threading.Lock()   # _wanted and the feeds' state
        self._running = threading.Lock()  # one run at a time (the thread, or a run asked for directly)
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        records.listeners.append(lambda: self.request("uploads"))  # every change to the records: evidence may be new

    # ---------- asking ----------
    def request(self, *feeds: str) -> None:
        """Run these feeds soon, on the background thread (returns at once)."""
        with self._guard:
            self._wanted.update(f for f in feeds if f in self.feeds)
        self._wake.set()

    def sync_now(self, feed: str) -> SyncResult | None:
        """Run one feed in the caller's thread (tests, the command line); None when it has no source."""
        return self._run(feed)

    def state(self) -> dict[str, Any]:
        with self._guard:
            return {name: asdict(f) for name, f in self.feeds.items()} | {"background": self._thread is not None}

    # ---------- the thread ----------
    def start(self, stop: threading.Event) -> None:
        self._thread = threading.Thread(target=self._loop, args=(stop,), name="ferrero-live-index", daemon=True)
        self._thread.start()

    def _loop(self, stop: threading.Event) -> None:
        self.request("uploads", "library")  # catch up with what changed while the app was stopped
        next_library = time.monotonic()
        while not stop.is_set():
            periodic = self.library is not None and self.interval > 0
            if periodic and time.monotonic() >= next_library:
                self.request("library")
            timeout = max(0.5, next_library - time.monotonic()) if periodic else 3600.0
            self._wake.wait(timeout)
            if stop.is_set():
                return
            with self._guard:
                wanted, self._wanted = self._wanted, set()
                self._wake.clear()
            if "uploads" in wanted:
                self._run("uploads")
            if "library" in wanted and self.library is not None:
                self._run("library")
                next_library = time.monotonic() + (self.interval or 3600)
                if periodic:
                    with self._guard:
                        self.feeds["library"].next_run = datetime.fromtimestamp(
                            time.time() + self.interval, timezone.utc).isoformat(timespec="seconds")

    def _run(self, name: str) -> SyncResult | None:
        source = self.uploads if name == "uploads" else self.library
        if source is None:
            return None
        feed = self.feeds[name]
        with self._running:
            with self._guard:
                feed.running = True
            result, error = None, None
            try:
                result = run_sync(source, self.index, self.model, ocr=self.ocr, corroborate=(name == "library"))
            except Exception as e:  # unreachable SharePoint, a folder gone: reported, retried at the next check
                log.exception("Live indexing (%s) failed", name)
                error = "The document library can't be reached right now." if name == "library" else \
                    "Uploaded documents couldn't be indexed just now; they will be retried."
            with self._guard:
                feed.running, feed.last_run, feed.last_error = False, _now(), error
                if result is not None:
                    feed.last_added = len(result.indexed) + len(result.flagged)
                    feed.last_waiting = len(result.pending) + len(result.awaiting_ocr)
                    feed.last_skipped, feed.last_removed = len(result.skipped), result.deleted
        if result is not None and (result.indexed or result.flagged or result.skipped or result.deleted):
            log.info("Live indexing (%s): %s", name, result.summary().splitlines()[1].strip())
            if name == "library":  # the per-document status the lakehouse loads, as the command-line sync writes it
                try:
                    write_status(self.index, self.settings.data_dir / "sync_status.csv")
                except OSError as e:
                    log.warning("Could not write the sync status file: %s", e)
        return result
