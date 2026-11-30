"""The live document index: documents uploaded in the app and new files in the library become searchable without a
manual sync; withdrawn or deleted ones leave the search. Also the file types added for it (CSV, Excel, PowerPoint,
e-mail)."""
import dataclasses
import io
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from ferrero.assistant.agent import Assistant
from ferrero.casemodel import CaseModel
from ferrero.records import CaseRecords
from ferrero.security import Principal, role_for_group
from ferrero.sync.extract import ExtractionError, extract
from ferrero.sync.index import DocumentIndex
from ferrero.sync.live import LiveIndexer
from ferrero.web.app import create_app

from conftest import DEMO_TODAY, PACK, sign_in

ADMIN = Principal("U-00", "Platform Administrator", "Platform administrator", "Platform-Admin",
                  role_for_group("Platform-Admin"))
REPORT = (b"Shelf audit, Deira City Centre\n\nThe auditor found forty counterfeit jars on the confectionery aisle, "
          b"priced at half the genuine product.\n\nThe store manager refused to give the supplier's name.")


@pytest.fixture
def case_model():
    return CaseModel(PACK / "csv", DEMO_TODAY)


@pytest.fixture
def records(settings, case_model):
    return CaseRecords(settings, case_model)


@pytest.fixture
def live(settings, case_model, records, tmp_path):
    library = tmp_path / "library"
    library.mkdir()
    s = dataclasses.replace(settings, documents_path=library, live_index=True, sync_minutes=5)
    return LiveIndexer(s, case_model, records, tmp_path / "index.sqlite")


def add(records, who, name, data, case_id="TM-2026-417", category="Other evidence"):
    return records.add_evidence(who, case_id, io.BytesIO(data), name, {"category": category})


def found(live, who, query):
    return [h.doc_id for h in live.index.search(who, query)]


# ---------- documents uploaded in the app ----------
def test_an_uploaded_document_is_searchable_with_its_cases_access(live, records, case_model):
    youssef, ops, omar = case_model.principal("U-07"), case_model.principal("U-08"), case_model.principal("U-05")
    item = add(records, youssef, "Deira shelf audit.txt", REPORT, category="Correspondence with authorities")
    assert live._wanted == {"uploads"}  # the change woke the indexer (its thread does the work in the app)
    result = live.sync_now("uploads")
    assert result.indexed == ["Deira shelf audit.txt"]
    assert found(live, ops, "counterfeit jars confectionery aisle") == [item["evidence_id"]]
    assert found(live, omar, "counterfeit jars confectionery aisle") == []  # KSA counsel can't open a UAE case
    assert found(live, case_model.principal("U-10"), "counterfeit jars") == []  # no documents for Procurement
    meta = live.index.document_meta(ops, item["evidence_id"])
    assert meta["case_id"] == "TM-2026-417" and meta["doc_type"] == "Correspondence with authorities"
    assert live.sync_now("uploads").unchanged == 1  # nothing new: nothing read again


def test_withdrawn_or_deleted_documents_leave_the_search_and_come_back_when_restored(live, records, case_model):
    youssef, ops = case_model.principal("U-07"), case_model.principal("U-08")
    first = add(records, youssef, "audit.txt", REPORT)
    live.sync_now("uploads")
    records.withdraw_evidence(youssef, first["evidence_id"], "Belongs to another case")
    assert live.sync_now("uploads").deleted == 1 and found(live, ops, "counterfeit jars") == []
    second = add(records, youssef, "audit-again.txt", REPORT + b"\n\nSecond visit.")
    live.sync_now("uploads")
    assert found(live, ops, "second visit") == [second["evidence_id"]]
    records.delete_evidence(youssef, second["evidence_id"], "Duplicate")
    live.sync_now("uploads")
    assert found(live, ops, "second visit") == []
    records.restore(ADMIN, "evidence", second["evidence_id"])
    live.sync_now("uploads")
    assert found(live, ops, "second visit") == [second["evidence_id"]]


def test_a_document_already_in_the_library_is_not_indexed_twice(live, records, case_model):
    youssef = case_model.principal("U-07")
    names = case_model.case_names("TM-2026-417")
    text = f"Inspection report TM-2026-417. {names[0]} lookalike jars found at {names[2]}.".encode()
    (live.library.root / "TM-2026-417 inspection.txt").write_bytes(text)
    assert live.sync_now("library").indexed == ["TM-2026-417 inspection.txt"]
    item = add(records, youssef, "inspection copy.txt", text)
    result = live.sync_now("uploads")
    assert result.skipped and result.skipped[0][1].startswith("Duplicate of TM-2026-417 inspection.txt")
    assert live.index.statuses([item["evidence_id"]])[item["evidence_id"]]["index_status"] == "Skipped"


def test_photos_and_unreadable_files_are_kept_but_not_indexed(live, records, case_model):
    youssef = case_model.principal("U-07")
    add(records, youssef, "shelf.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF" + bytes(range(256)) * 8, category="Product photo")
    result = live.sync_now("uploads")
    assert result.indexed == [] and result.skipped == []  # a photo is not a document to search


# ---------- the document library ----------
def test_a_new_file_in_the_library_is_picked_up_changed_and_removed(live, case_model):
    ops = case_model.principal("U-08")
    names = case_model.case_names("TM-2026-417")
    path = live.library.root / "UAE" / "TM-2026-417 - Investigation report.txt"
    path.parent.mkdir()
    path.write_text(f"Investigation report\n\n{names[0]} copies sold by {names[2]} at two branches.", encoding="utf-8")
    assert live.sync_now("library").indexed == ["TM-2026-417 - Investigation report.txt"]
    assert len(found(live, ops, "copies sold two branches")) == 1
    assert live.sync_now("library").unchanged == 1  # listed again, not read again
    time.sleep(0.01)
    path.write_text(f"Investigation report\n\n{names[0]} copies sold by {names[2]} at three branches.", encoding="utf-8")
    assert live.sync_now("library").indexed == ["TM-2026-417 - Investigation report.txt"]
    assert len(found(live, ops, "three branches")) == 1
    path.unlink()
    assert live.sync_now("library").deleted == 1 and found(live, ops, "three branches") == []
    state = live.state()["library"]
    assert state["source"].startswith("Document folder") and state["last_run"] and state["last_error"] is None


def test_a_check_that_finds_nothing_new_writes_nothing(live, monkeypatch):
    blank = PdfWriter()  # image-only: waits for text recognition, and is looked at again on every check
    blank.add_blank_page(595, 842)
    with open(live.library.root / "TM-2026-417 judgment scan.pdf", "wb") as f:
        blank.write(f)
    assert live.sync_now("library").awaiting_ocr == ["TM-2026-417 judgment scan.pdf"]
    before = live.index.catalogue()
    monkeypatch.setattr("ferrero.sync.index._now", lambda: "2099-01-01T00:00:00+00:00")
    assert live.sync_now("library").awaiting_ocr == ["TM-2026-417 judgment scan.pdf"]  # still reported as waiting ...
    assert live.index.catalogue() == before  # ... but its row is not written again


def test_without_a_library_only_uploads_are_indexed(settings, case_model, records, tmp_path):
    s = dataclasses.replace(settings, documents_path=tmp_path / "no-such-folder", live_index=True)
    live = LiveIndexer(s, case_model, records, tmp_path / "index.sqlite")
    assert live.library is None and live.state()["library"]["source"] is None
    assert live.sync_now("library") is None


# ---------- file types ----------
def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


def test_excel_powerpoint_email_and_csv_are_read():
    s = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    xlsx = _zip({
        "xl/workbook.xml": f'<workbook {s} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                           '<sheets><sheet name="Seizures" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                      '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/sharedStrings.xml": f'<sst {s}><si><t>Store</t></si><si><t>Jars</t></si><si><t>Deira</t></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet {s}><sheetData><row><c t="s"><v>0</v></c><c t="s"><v>1</v></c></row>'
                                    '<row><c t="s"><v>2</v></c><c><v>40</v></c></row></sheetData></worksheet>',
    })
    sheet = extract("seizures.xlsx", xlsx)
    assert sheet.sections[0].heading == "Seizures" and "Store: Deira · Jars: 40" in sheet.sections[0].blocks

    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    pptx = _zip({"ppt/slides/slide1.xml": f'<p:sld xmlns:p="x" {a}><a:p><a:r><a:t>Enforcement plan</a:t></a:r></a:p>'
                                         '<a:p><a:r><a:t>Raid the warehouse in </a:t></a:r><a:r><a:t>March</a:t></a:r></a:p></p:sld>'})
    slides = extract("plan.pptx", pptx)
    assert slides.sections[0].heading == "Slide 1: Enforcement plan"
    assert slides.sections[0].blocks == ["Raid the warehouse in March"]

    eml = (b"From: Counsel <counsel@example.com>\r\nTo: legal@example.com\r\nSubject: Settlement offer\r\n"
           b"Date: Mon, 02 Nov 2026 10:00:00 +0400\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n"
           b"The distributor offers AED 50,000 to settle.\r\n")
    mail = extract("offer.eml", eml)
    assert mail.sections[0].heading == "Settlement offer" and "From: Counsel <counsel@example.com>" in mail.sections[0].blocks
    assert "The distributor offers AED 50,000 to settle." in mail.text

    table = extract("stores.csv", "Store,City\nCity Mart,Dubai\nSouq Al Hala,Sharjah\n".encode())
    assert table.sections[0].blocks == ["Store: City Mart · City: Dubai", "Store: Souq Al Hala · City: Sharjah"]

    with pytest.raises(ExtractionError, match="save the e-mail as .eml"):
        extract("message.msg", b"\xd0\xcf\x11\xe0")
    with pytest.raises(ExtractionError, match="Unreadable Excel"):
        extract("broken.xlsx", b"not a zip")


# ---------- over HTTP ----------
def test_upload_then_ask_over_http(settings, fake_claude, tmp_path):
    index_path = tmp_path / "index.sqlite"
    DocumentIndex(index_path)  # an empty index, as on a fresh server
    s = dataclasses.replace(settings, documents_path=tmp_path / "library", live_index=True, sync_minutes=0)
    model = CaseModel(PACK / "csv", DEMO_TODAY)
    app = create_app(s, Assistant(s, model, DocumentIndex(index_path, readonly=True), client=fake_claude.client()))
    with TestClient(app) as c:
        sign_in(c, "U-07")
        r = c.post("/api/cases/TM-2026-417/evidence", params={"file_name": "audit.txt", "category": "Other evidence"},
                   content=REPORT, headers={"Content-Type": "text/plain"})
        assert r.status_code == 200, r.text
        assert r.json()["search"]["status"] in ("Indexing", "Indexed")
        for _ in range(100):  # the background thread indexes it within moments
            items = c.get("/api/cases/TM-2026-417/evidence").json()
            if items[0]["search"]["status"] == "Indexed":
                break
            time.sleep(0.1)
        assert items[0]["search"]["status"] == "Indexed" and items[0]["search"]["passages"] >= 1
        ops = model.principal("U-08")
        assert [h.doc_id for h in app.state.assistant.index.search(ops, "counterfeit jars")] == [items[0]["evidence_id"]]
        live = c.get("/api/sync").json()["live"]
        assert live["uploads"]["last_added"] == 1 and live["library"]["source"] is None
        assert c.post("/api/sync/run").json()["requested"] is True
        sign_in(c, "U-10")
        assert c.post("/api/sync/run").status_code == 403  # Procurement sees no documents
