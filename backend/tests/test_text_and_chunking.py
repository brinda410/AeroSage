from app.ingestion.chunking import chunk_page
from app.retrieval.text import expand_abbreviations, extract_identifiers, normalize_for_match


def test_identifier_extraction():
    ids = extract_identifiers("Comply with AD 2023-12-05 R1 and 14 CFR 91.409; see § 43.13, ERA22LA123, N123AB, ATA 32, AC 43.13-1B")
    assert {"AD:2023-12-05", "AD:2023-12-05R1", "CFR:91.409", "CFR:43.13", "NTSB:ERA22LA123", "REG:N123AB", "ATA:32",
            "AC:43.13-1B"} <= set(ids)


def test_ad_numbers_are_not_confused():
    assert extract_identifiers("AD 2023-12-05") != extract_identifiers("AD 2023-12-06")


def test_abbreviation_expansion():
    assert "minimum equipment list" in expand_abbreviations("Is this item on the MEL?")


def test_chunks_stay_on_page_with_exact_offsets():
    text = "Required Actions\n" + " ".join(f"Sentence number {i} about the trunnion fitting." for i in range(60))
    spans = chunk_page(3, text, max_words=40, overlap_words=8)
    assert len(spans) > 3
    for s in spans:
        assert s.page_number == 3
        assert text[s.start:s.end].strip()
        assert s.end <= len(text)
    assert spans[1].start < spans[0].end  # overlap


def test_quote_normalization():
    assert normalize_for_match("Both  fuel\ntanks were “empty”") == 'both fuel tanks were "empty"'
