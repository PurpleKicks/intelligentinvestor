"""Extraction unit tests.

Every parser is database-free so a bad table layout or sentence shape is caught
before any HTTP or Postgres round-trip. The cases below are copied from real USGS
and openFDA documents.
"""

from __future__ import annotations

import json

import pytest

from ii.extract import llm, openfda, sec_text, usgs
from ii.extract.engine import _upstream_neighbors
from ii.extract.models import ExtractedEdge, ExtractionResult
from ii.extract.util import node_id, slugify

# ---------------------------------------------------------------- util


def test_slugify_and_node_id_are_stable() -> None:
    assert slugify("Congo (Kinshasa)") == "congo_kinshasa"
    assert slugify("Platinum-group metals") == "platinum_group_metals"
    assert node_id("geography", "United States") == "geography:united_states"


# ---------------------------------------------------------------- USGS


def test_parse_commodity_index_discovers_pdfs() -> None:
    html = (
        '<a href="mcs2026-niobium.pdf">niobium</a> '
        '<a href="mcs2026-rare-earths.pdf">rare earths</a>'
    )
    index = usgs.parse_commodity_index(html, 2026)
    assert index["niobium"].endswith("/mcs2026-niobium.pdf")
    assert index["rare-earths"].endswith("/mcs2026-rare-earths.pdf")


def test_resolve_commodity_prefers_explicit_then_slug_then_unique_prefix() -> None:
    available = {"niobium": "u", "platinum-group": "v", "rare-earths": "w"}
    assert usgs.resolve_commodity("material:x", {"usgs_commodity": "rare earths"}, available) == "rare-earths"
    assert usgs.resolve_commodity("material:niobium", {}, available) == "niobium"
    assert usgs.resolve_commodity("material:platinum", {}, available) == "platinum-group"
    assert usgs.resolve_commodity("material:unknown", {}, available) is None


NIOBIUM_TABLE = """
World Mine Production and Reserves: Reserves for Brazil were revised.
Mine production Reserves8
2024 2025e
United States — — 210,000
Brazil 104,000 104,000 14,000,000
Canada e6,900 6,000 640,000
China e44 40 6,500,000
Other countries e160 120 NA
World total (rounded) 112,000 112,000 >21,000,000
World Resources: resources are adequate.
Substitutes: The following materials can be substituted for niobium, but a
performance loss may ensue: ceramic matrix composites, molybdenum, tantalum,
and tungsten in high-temperature applications; and vanadium.
"""


def test_parse_world_production_reads_two_year_table_and_shares() -> None:
    parsed = usgs.parse_world_production(NIOBIUM_TABLE)
    assert parsed["years"] == [2024, 2025]
    rows = {row["country"]: row for row in parsed["rows"]}
    assert rows["Brazil"]["production"] == 104000
    assert rows["Brazil"]["reserves"] == 14000000
    assert rows["Canada"]["production"] == 6000
    assert rows["China"]["production"] == 40
    assert "Other countries" not in rows
    assert rows["Brazil"]["share"] == pytest.approx(104000 / 110040)


TITANIUM_TABLE = """
World Sponge Metal Production and Sponge and Pigment Capacity: Significant revisions were made.
Sponge productione       Capacity, 2025e, 7
2024 2025 Sponge Pigment
United States W — — 1,360,000
Australia — — — 260,000
China 256,000 260,000 320,000 6,000,000
Japan 57,000 53,000 65,200 322,000
Kazakhstan 19,000 16,000 26,000 —
World total (rounded) 8380,000 370,000 470,000 9,900,000
World Resources:9 Resources of titanium minerals are discussed elsewhere.
Substitutes: Titanium competes with aluminum, composites, intermetallics, steel, and superalloys.
"""


def test_parse_world_production_ignores_capacity_columns() -> None:
    """The titanium page prints sponge production first, then sponge/pigment capacity."""
    parsed = usgs.parse_world_production(TITANIUM_TABLE, "titanium")
    rows = {row["country"]: row for row in parsed["rows"]}
    assert parsed["years"] == [2024, 2025]
    assert rows["United States"]["production"] is None  # W = withheld
    assert rows["China"]["production"] == 260000
    assert rows["China"]["reserves"] is None
    assert rows["Japan"]["production"] == 53000
    assert rows["Kazakhstan"]["production"] == 16000
    assert parsed["world_production"] == 329000
    assert rows["China"]["share"] == pytest.approx(260000 / 329000)


def test_parse_substitutes_reads_colon_list() -> None:
    subs = usgs.parse_substitutes(NIOBIUM_TABLE, "niobium")
    assert "molybdenum" in subs
    assert "tantalum" in subs
    assert "tungsten" in subs
    assert "vanadium" in subs


def test_parse_substitutes_reads_prose_and_filters_incumbent() -> None:
    text = (
        "Substitutes: Titanium competes with aluminum, composites, intermetallics, "
        "steel, and superalloys. Aluminum, nickel, specialty steels, and zirconium "
        "alloys may be substituted for titanium.\n"
    )
    subs = usgs.parse_substitutes(text, "titanium")
    assert "aluminum" in subs
    assert "superalloys" in subs
    assert "zirconium alloys" in subs
    assert "titanium" not in subs


def test_parse_substitutes_returns_empty_when_nothing_substitutes() -> None:
    text = "Substitutes: Nothing substitutes for helium in cryogenic applications.\n"
    assert usgs.parse_substitutes(text, "helium") == []


def test_parse_import_sources_prefers_total_imports() -> None:
    text = (
        "Import Sources (2021-24): Niobium oxide: Brazil, 89%; Estonia, 4%. "
        "Total imports: Brazil, 67%; Canada, 28%; and other, 5%. "
        "Of U.S. niobium material imports, 68% was ferroniobium.\n"
        "Tariff: Free.\n"
    )
    rows = usgs.parse_import_sources(text, "niobium")
    assert [(r["country"], r["share"]) for r in rows] == [("Brazil", 0.67), ("Canada", 0.28)]


def test_parse_import_sources_handles_labelless_and_footnotes() -> None:
    labelless = "Import Sources (2021-24): Chile, 54%; Argentina, 43%; and other, 3%.\nTariff: x\n"
    assert [(r["country"], r["share"]) for r in usgs.parse_import_sources(labelless, "lithium")] == [
        ("Chile", 0.54),
        ("Argentina", 0.43),
    ]

    footnote = "Import Sources (2021-24): Metals: China,8 71%; Malaysia, 13%.\nTariff: x\n"
    assert [(r["country"], r["share"]) for r in usgs.parse_import_sources(footnote, "rare-earths")] == [
        ("China", 0.71),
        ("Malaysia", 0.13),
    ]


def test_compute_concentration_is_zero_without_evidence() -> None:
    assert usgs.compute_concentration([]) == {"top_share": 0.0, "hhi": 0.0, "top3_share": 0.0}
    conc = usgs.compute_concentration([{"share": 0.8}, {"share": 0.2}])
    assert conc["top_share"] == 0.8
    assert conc["hhi"] == pytest.approx(0.68)


# ---------------------------------------------------------------- openFDA


def test_parse_label_extracts_ingredients_and_manufacturer() -> None:
    label = {
        "active_ingredient": ["SEMAGLUTIDE 0.5 mg in 0.5 mL"],
        "openfda": {
            "manufacturer_name": ["Novo Nordisk Pharmaceutical Industries, LP"],
            "brand_name": ["OZEMPIC"],
            "generic_name": ["ORAL SEMAGLUTIDE"],
        },
    }
    parsed = openfda.parse_label(label)
    assert parsed["ingredients"] == ["SEMAGLUTIDE"]
    assert parsed["manufacturers"] == ["Novo Nordisk Pharmaceutical Industries, LP"]
    assert parsed["brand_names"] == ["OZEMPIC"]


def test_parse_label_falls_back_to_substance_name() -> None:
    label = {"openfda": {"substance_name": ["METFORMIN HYDROCHLORIDE"]}}
    assert openfda.parse_label(label)["ingredients"] == ["METFORMIN HYDROCHLORIDE"]


def test_select_label_prefers_the_declared_manufacturer_over_a_repackager() -> None:
    repackager = {
        "openfda": {
            "manufacturer_name": ["A-S Medication Solutions"],
            "generic_name": ["TIRZEPATIDE"],
        }
    }
    innovator = {
        "openfda": {
            "manufacturer_name": ["Eli Lilly and Company"],
            "generic_name": ["TIRZEPATIDE"],
        }
    }
    node = {
        "node_id": "product:tirzepatide",
        "node_type": "product",
        "properties": {"manufacturer": "Eli Lilly"},
    }
    assert openfda._select_label([repackager, innovator], node) is innovator


def test_preferred_manufacturers_splits_combined_names() -> None:
    node = {
        "node_id": "product:semaglutide",
        "node_type": "product",
        "properties": {"manufacturer": "Novo Nordisk / Eli Lilly"},
    }
    assert openfda._preferred_manufacturers(node) == ["Novo Nordisk", "Eli Lilly"]


def test_search_target_queries_substance_for_component_nodes() -> None:
    field, query = openfda._search_target(
        {"node_id": "component:semaglutide", "node_type": "component", "properties": {}}
    )
    assert field == "openfda.substance_name"
    assert query == "semaglutide"

    field, query = openfda._search_target(
        {"node_id": "product:ozempic", "node_type": "product", "properties": {}}
    )
    assert field == "openfda.generic_name"
    assert query == "ozempic"

    # A boolean marker from an earlier extraction is not a search term.
    field, query = openfda._search_target(
        {
            "node_id": "component:semaglutide",
            "node_type": "component",
            "properties": {"active_ingredient": True},
        }
    )
    assert field == "openfda.substance_name"
    assert query == "semaglutide"


# ---------------------------------------------------------------- SEC 10-K


def test_html_to_text_strips_markup_and_scripts() -> None:
    html = "<html><style>x</style><body><h1>Item 1. Business</h1><p>We buy cobalt.</p></body></html>"
    text = sec_text.html_to_text(html)
    assert "Item 1. Business" in text
    assert "We buy cobalt." in text
    assert "x" not in text.replace("Item", "")


def test_select_sections_prefers_item_1_through_item_2() -> None:
    text = (
        "Item 1. Business We make magnets from rare earths. "
        "Item 1A. Risk Factors We depend on one supplier. "
        "Item 2. Properties We lease offices."
    )
    section = sec_text.select_sections(text)
    assert "rare earths" in section
    assert "one supplier" in section
    assert "lease offices" not in section


def test_select_sections_supports_20f_headings() -> None:
    text = (
        "Item 3.D. Risk Factors We depend on a sole source supplier for cobalt. "
        "Item 4. Information on the Company We manufacture batteries. "
        "Item 5. Operating and Financial Review Revenue increased."
    )
    section = sec_text.select_sections(text, form="20-F")
    assert "sole source supplier for cobalt" in section
    assert "manufacture batteries" in section
    assert "Revenue increased" not in section


def test_dependency_sentences_reports_20f_locator() -> None:
    risk = "Item 3.D. Risk Factors We depend on a sole source supplier for high-purity quartz."
    sentences = sec_text.dependency_sentences(risk, form="20-F")
    assert sentences
    assert sentences[0][0] == "20-F Item 3.D"

    business = (
        "Item 3.D. Risk Factors We face competition. "
        "Item 4. Information on the Company We depend on one supplier for cobalt."
    )
    sentences = sec_text.dependency_sentences(business, form="20-F")
    assert sentences
    assert sentences[-1][0] == "20-F Item 4"


def test_extract_input_phrases_finds_sole_source_language() -> None:
    sentence = "We depend on a sole source supplier for cobalt and nickel."
    phrases = dict(sec_text.extract_input_phrases(sentence))
    assert "cobalt" in phrases
    assert phrases["cobalt"] is True


def test_extract_input_phrases_ignores_business_capabilities_and_verbs() -> None:
    sentence = (
        "Our long-term success depends on our ability to continually discover or "
        "acquire, develop, and commercialize innovative medicines."
    )
    assert sec_text.extract_input_phrases(sentence) == []

    tariffs = (
        "The precise impact of tariffs depends on their ultimate scope, timing, "
        "and other factors."
    )
    assert sec_text.extract_input_phrases(tariffs) == []


def test_extract_input_phrases_keeps_physical_inputs_from_a_supplier_list() -> None:
    sentence = (
        "We depend on China-based suppliers for portions of our supply chain, "
        "including integral chemical synthesis, reagents, starting materials, "
        "and ingredients."
    )
    phrases = {phrase for phrase, _ in sec_text.extract_input_phrases(sentence)}
    assert {"reagents", "starting materials", "ingredients"} <= phrases
    assert "portions of our supply chain" not in phrases


def test_select_sections_supports_10q_mda_and_part_ii() -> None:
    text = (
        "Part I Item 1. Financial Statements Revenue was $10 million. "
        "Item 2. Management's Discussion and Analysis We depend on a sole source supplier "
        "for high-purity quartz. "
        "Item 3. Quantitative and Qualitative Disclosures About Market Risk Rates moved. "
        "Part II Item 1A. Risk Factors We rely on one supplier for cobalt. "
        "Item 6. Exhibits Exhibit 10.1"
    )
    section = sec_text.select_sections(text, form="10-Q")
    assert "sole source supplier for high-purity quartz" in section
    assert "rely on one supplier for cobalt" in section
    assert "Exhibit 10.1" not in section


def test_dependency_sentences_reports_10q_locator() -> None:
    risk = "Part II Item 1A. Risk Factors We depend on a sole source supplier for cobalt."
    sentences = sec_text.dependency_sentences(risk, form="10-Q")
    assert sentences
    assert sentences[0][0] == "10-Q Part II Item 1A"

    mda = (
        "Item 2. Management's Discussion and Analysis "
        "We depend on one supplier for high-purity quartz."
    )
    sentences = sec_text.dependency_sentences(mda, form="10-Q")
    assert sentences
    assert sentences[0][0] == "10-Q Item 2"


def test_match_component_promotes_only_usgs_commodities() -> None:
    available = {"titanium": "mcs2026-titanium.pdf", "cobalt": "mcs2026-cobalt.pdf"}
    assert (
        usgs.match_component({"node_type": "component", "node_id": "component:cobalt"}, available)
        == "cobalt"
    )
    assert (
        usgs.match_component({"node_type": "material", "node_id": "material:cobalt"}, available)
        is None
    )
    assert (
        usgs.match_component(
            {"node_type": "component", "node_id": "component:unobtainium"}, available
        )
        is None
    )


def test_dependency_sentences_keeps_only_supply_language() -> None:
    text = (
        "Item 1. Business We sell software subscriptions. "
        "We depend on a sole source supplier for high-purity quartz."
    )
    sentences = sec_text.dependency_sentences(text)
    joined = " ".join(sentence for _, sentence in sentences)
    assert "high-purity quartz" in joined
    assert "software subscriptions" not in joined


# ---------------------------------------------------------------- LLM (offline)

LLM_TEXT = "We depend on a sole source supplier for high-purity quartz."


def test_llm_parse_candidates_forces_hypothesis_and_creates_nodes() -> None:
    raw = "```json\n" + json.dumps(
        [
            {
                "src": "company:test",
                "dst": "component:high_purity_quartz",
                "relation": "depends_on",
                "criticality": 0.9,
                "confidence": 0.7,
                "quote": LLM_TEXT,
                "locator": "10-K Item 1A",
                "dst_node_type": "component",
                "dst_label": "High-purity quartz",
            }
        ]
    ) + "\n```"
    nodes, edges, rejected = llm.parse_candidates(
        raw, node_id="company:test", text=LLM_TEXT, source_url="https://sec.gov/x"
    )
    assert rejected == []
    assert len(edges) == 1
    assert edges[0].status == "hypothesis"  # never published directly
    assert edges[0].quote == LLM_TEXT
    assert {node.node_id for node in nodes} == {"company:test", "component:high_purity_quartz"}


def test_llm_parse_candidates_accepts_single_object_from_local_models() -> None:
    # Ollama format=json returns one edge object, not an array.
    raw = json.dumps(
        {
            "src": "company:test",
            "dst": "component:high_purity_quartz",
            "relation": "depends_on",
            "criticality": 0.9,
            "confidence": 0.7,
            "quote": LLM_TEXT,
            "locator": "10-K Item 1A",
            "dst_node_type": "component",
            "dst_label": "High-purity quartz",
        }
    )
    _nodes, edges, rejected = llm.parse_candidates(
        raw, node_id="company:test", text=LLM_TEXT, source_url="https://sec.gov/x"
    )
    assert rejected == []
    assert len(edges) == 1


def test_llm_rejects_non_verbatim_quote_and_unknown_relation() -> None:
    base = {
        "src": "company:test",
        "dst": "component:cobalt",
        "relation": "depends_on",
        "criticality": 0.9,
        "confidence": 0.7,
        "quote": "We depend on cobalt.",
        "locator": "10-K Item 1A",
    }
    bad_quote, bad_relation = dict(base), dict(base)
    bad_relation["relation"] = "invented_relation"
    raw = json.dumps([bad_quote, bad_relation])
    _, edges, rejected = llm.parse_candidates(
        raw, node_id="company:test", text=LLM_TEXT, source_url="u"
    )
    assert edges == []
    assert len(rejected) == 2


# ---------------------------------------------------------------- engine


def test_upstream_neighbors_follows_relation_semantics() -> None:
    result = ExtractionResult(
        extractor="test",
        node_id="material:niobium",
        edges=[
            ExtractedEdge(
                src="geography:brazil",
                dst="material:niobium",
                relation="supplies",
                criticality=1.0,
                confidence=0.95,
                source_type="test",
                source_url="u",
                quote="q",
                locator="l",
            ),
            ExtractedEdge(
                src="material:niobium",
                dst="material:steel",
                relation="substitutes",
                criticality=0.3,
                confidence=0.8,
                source_type="test",
                source_url="u",
                quote="q",
                locator="l",
            ),
        ],
    )
    assert _upstream_neighbors(result) == [("geography:brazil", 0.95)]
