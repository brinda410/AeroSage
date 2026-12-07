"""Interrupted ingestion jobs must never stay stuck: they are reclaimed, failed, retried or deleted."""
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.db.models import DocumentVersion, VersionStatus
from app.db.session import get_sessionmaker
from app.ingestion import worker
from tests.pdfs import AD_PAGES, make_pdf
from tests.test_ingestion import upload


def _set(version_id, **values):
    with get_sessionmaker()() as db:
        db.execute(update(DocumentVersion).where(DocumentVersion.id == version_id).values(**values))
        db.commit()


def _version(client, auth):
    doc = client.get("/api/documents", headers=auth).json()[0]
    return doc, doc["versions"][0]


def _interrupted(attempts):
    return dict(status=VersionStatus.processing, attempts=attempts,
                locked_at=datetime.now(UTC) - timedelta(hours=2))


def test_interrupted_job_with_attempts_left_is_reclaimed(client, auth, drain_worker):
    vid = upload(client, auth, make_pdf(AD_PAGES)).json()["id"]
    _set(vid, **_interrupted(1))
    drain_worker()
    assert _version(client, auth)[1]["status"] == "ready"


def test_interrupted_job_out_of_attempts_is_failed_not_stuck(client, auth):
    vid = upload(client, auth, make_pdf(AD_PAGES)).json()["id"]
    _set(vid, **_interrupted(3))
    with get_sessionmaker()() as db:
        assert worker.reap_stalled(db) == 1
        assert worker.run_once(db) is False
    v = _version(client, auth)[1]
    assert v["status"] == "failed" and "interrupted" in v["error"]


def test_live_job_is_left_alone(client, auth):
    vid = upload(client, auth, make_pdf(AD_PAGES)).json()["id"]
    _set(vid, status=VersionStatus.processing, attempts=3, locked_at=datetime.now(UTC))
    with get_sessionmaker()() as db:
        assert worker.reap_stalled(db) == 0
    v = _version(client, auth)[1]
    assert v["status"] == "processing" and v["stalled"] is False


def test_stalled_job_is_flagged_and_can_be_retried(client, auth, drain_worker):
    vid = upload(client, auth, make_pdf(AD_PAGES)).json()["id"]
    _set(vid, **_interrupted(3))
    doc, v = _version(client, auth)
    assert v["status"] == "processing" and v["stalled"] is True
    r = client.post(f"/api/documents/{doc['id']}/versions/{vid}/retry", headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "queued" and r.json()["attempts"] == 0
    drain_worker()
    assert _version(client, auth)[1]["status"] == "ready"


def test_live_or_ready_jobs_cannot_be_retried(client, auth, drain_worker):
    vid = upload(client, auth, make_pdf(AD_PAGES)).json()["id"]
    _set(vid, status=VersionStatus.processing, locked_at=datetime.now(UTC))
    doc, _ = _version(client, auth)
    r = client.post(f"/api/documents/{doc['id']}/versions/{vid}/retry", headers=auth)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_retryable"


def test_stuck_document_can_be_deleted_and_reuploaded(client, auth):
    data = make_pdf(AD_PAGES)
    vid = upload(client, auth, data).json()["id"]
    _set(vid, **_interrupted(3))
    doc, _ = _version(client, auth)
    assert upload(client, auth, data).status_code == 409
    assert client.delete(f"/api/documents/{doc['id']}", headers=auth).status_code == 204
    assert upload(client, auth, data).status_code == 202


def test_job_deleted_mid_processing_does_not_crash_worker(client, auth, monkeypatch):
    upload(client, auth, make_pdf(AD_PAGES))
    doc_id = client.get("/api/documents", headers=auth).json()[0]["id"]

    def delete_then_fail(db, version):
        client.delete(f"/api/documents/{doc_id}", headers=auth)
        raise RuntimeError("boom")

    monkeypatch.setattr(worker, "process_version", delete_then_fail)
    with get_sessionmaker()() as db:
        assert worker.run_once(db) is True
    assert client.get("/api/documents", headers=auth).json() == []


def test_heartbeat_refreshes_the_lease_during_long_jobs(client, auth, monkeypatch):
    vid = upload(client, auth, make_pdf(AD_PAGES)).json()["id"]
    old = datetime.now(UTC) - timedelta(hours=2)
    _set(vid, status=VersionStatus.processing, locked_at=old)
    monkeypatch.setattr(worker, "lease", lambda: timedelta(seconds=0.6))

    with worker.heartbeat(vid):
        time.sleep(0.8)
    with get_sessionmaker()() as db:
        locked_at = db.get(DocumentVersion, vid).locked_at
    assert locked_at > old + timedelta(hours=1)


def test_restart_requeues_jobs_left_processing(client, auth):
    vid = upload(client, auth, make_pdf(AD_PAGES)).json()["id"]
    _set(vid, status=VersionStatus.processing, attempts=1, locked_at=datetime.now(UTC) - timedelta(seconds=30))
    with get_sessionmaker()() as db:
        assert worker.reclaim_orphans(db, datetime.now(UTC)) == 1
    v = _version(client, auth)[1]
    assert v["status"] == "queued" and v["attempts"] == 1


def test_restart_fails_orphans_that_are_out_of_attempts(client, auth):
    vid = upload(client, auth, make_pdf(AD_PAGES)).json()["id"]
    _set(vid, status=VersionStatus.processing, attempts=3, locked_at=datetime.now(UTC) - timedelta(seconds=30))
    with get_sessionmaker()() as db:
        assert worker.reclaim_orphans(db, datetime.now(UTC)) == 0
    assert _version(client, auth)[1]["status"] == "failed"
