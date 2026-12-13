from sop_pipeline.models import Passage
from sop_pipeline.retrieval import search

def test_keyword_ranking():
    first = Passage(id="a", source_id="s", locator="paragraph 1", excerpt="discharge planning")
    other = first.model_copy(update={"id": "b", "excerpt": "planning"})
    assert search("discharge planning", [other, first]) == [first, other]
    assert search("unrelated", [first]) == []


def test_exact_subsection_beats_a_keyword_rich_neighbor():
    exact = Passage(id="law-23-2b", source_id="s", locator="Section 23(2)(b)", excerpt="Exchange with receiving professionals.")
    neighbor = Passage(
        id="law-23-2a",
        source_id="s",
        locator="Section 23(2)(a)",
        excerpt="A disclosure provision with repeated confidentiality and release terminology.",
    )
    query = "Confidentiality release under sec. 23 (2) (b)"
    assert search(query, [neighbor, exact], limit=1) == [exact]
    assert search("look up LAW-23-2B", [neighbor, exact], limit=1) == [exact]


def test_ranking_prioritizes_rare_terms_and_resolves_ties_by_id():
    common = Passage(id="A", source_id="s", locator="Paragraph 1", excerpt="usual discharge discharge")
    exact = common.model_copy(update={"id": "B", "excerpt": "statutory discharge consultation"})
    equivalent = exact.model_copy(update={"id": "C"})
    assert search("discharge consultation", [common, equivalent, exact]) == [exact, equivalent, common]


def test_standalone_citation_lookups_respect_scope():
    target = Passage(id="MHCA-98-3", source_id="s", locator="Section 98(3)", excerpt="Discharge planning")
    sibling = target.model_copy(update={"id": "MHCA-98-2", "locator": "Section 98(2)"})
    unrelated = target.model_copy(update={"id": "MHCA-980-3", "locator": "Section 980(3)"})
    corpus = [sibling, unrelated, target]

    assert search("Section 98(9)", corpus) == []
    assert search("MHCA-98-9", corpus) == []
    assert search("mhca-98-3", corpus) == [target]
    assert search("§ 98 (3).", corpus) == [target]
    assert {item.id for item in search("Section 98", corpus)} == {target.id, sibling.id}
