import json
from pathlib import Path

from evals.resolve_pages import find_pages

EVALS = Path(__file__).parents[1] / "evals"


def test_find_pages_ignores_line_breaks_dashes_and_case():
    pages = {1: "Cover", 2: "the airplane's left\nwing separated near the wing root", 3: "Model PA–28R–201 inspec-\ntion"}
    assert find_pages(pages, "left wing separated near the wing root") == [2]
    assert find_pages(pages, "PA-28R-201 inspection") == [3]
    assert find_pages(pages, "not present") == []


def test_find_pages_across_page_break():
    assert find_pages({4: "no later than 1,600", 5: "cycles since the last inspection"}, "1,600 cycles since") == [4]


def test_draft_dataset_is_well_formed():
    corpus = {e["key"] for e in json.loads((EVALS / "corpus.json").read_text())}
    titles = [e["title"].lower() for e in json.loads((EVALS / "corpus.json").read_text())]
    for key in corpus:
        assert sum(key.lower() in t for t in titles) == 1, f"{key} must match exactly one title"
    items = [json.loads(line) for line in (EVALS / "dataset.draft.jsonl").read_text().splitlines()]
    assert len({i["id"] for i in items}) == len(items)
    types = {i["type"] for i in items}
    assert types == {"single_doc", "multi_doc", "terminology", "regulatory_ref", "insufficient", "misleading"}
    for i in items:
        assert i["answerable"] == bool(i["expected"])
        assert all(e["document"] in corpus and e["evidence"] for e in i["expected"])


def test_fetch_corpus_upload_skips_existing_and_retries_rate_limits(tmp_path, monkeypatch, capsys):
    from evals import fetch_corpus as fc

    class R:
        def __init__(self, status, body=None):
            self.status_code, self._body, self.text = status, body, ""

        def json(self):
            return self._body

        def raise_for_status(self):
            pass

    upload_codes = iter([429, 202])
    posts = []

    def post(url, **kw):
        posts.append(url)
        return R(200, {"access_token": "t"}) if url.endswith("/token") else R(next(upload_codes))

    monkeypatch.setattr(fc.requests, "post", post)
    monkeypatch.setattr(fc.requests, "get", lambda url, **kw: R(200, [{"title": "Already here"}]))
    monkeypatch.setattr(fc.time, "sleep", lambda s: None)
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    entries = [{"key": "A", "title": "Already here", "category": "other", "url": "https://x"},
               {"key": "B", "title": "New one", "category": "other", "url": "https://y"}]
    fc.upload([(entries[0], pdf), (entries[1], pdf)], "http://api", "e", "p")
    out = capsys.readouterr().out
    assert "already uploaded  A" in out and "rate limited" in out and "queued            B" in out
    assert sum(u.endswith("/api/documents") for u in posts) == 2  # one 429, one success; A never re-sent


def test_summary_markdown_reports_numbers_as_given():
    from evals.run_eval import summary_markdown

    md = summary_markdown({"n": 2, "k": 5, "search_ms_p50": 41.0, "answer_ms_p50": None,
                           "overall": {"recall": 0.5, "mrr": 0.25, "citation_page_accuracy": None, "abstention_correct": 1.0},
                           "by_type": {"single_doc": {"recall": 1.0, "mrr": 0.5, "citation_page_accuracy": None,
                                                      "abstention_correct": None}}})
    assert "| **overall** | 0.500 | 0.250 | – | 1.000 |" in md
    assert "| single_doc | 1.000 | 0.500 | – | – |" in md
