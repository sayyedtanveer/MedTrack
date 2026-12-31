import pytest

from backend.app.domain.assistant.language import parse_command
from backend.app.domain.assistant.registry import REGISTRY


@pytest.mark.unit
@pytest.mark.parametrize(("phrase", "action_id", "query"), [
    ("Could you show me the available stock for Brass Rod, please?", "inventory", "Brass Rod"),
    ("Brass Rod ka stock kitna bacha hai?", "inventory", "Brass Rod"),
    ("मुझे Brass Rod का स्टॉक बताइए", "inventory", "Brass Rod"),
    ("Please draft a purcase order for Aurora Metals", "create_purchase", "Aurora Metals"),
    ("Please draft a purchase order for Open Systems", "create_purchase", "Open Systems"),
    ("Purchase orders for New Age Parts", "procurement", "New Age Parts"),
    ("Please get the purchase order for Open Systems", "procurement", "Open Systems"),
    ("Aurora Metals ke liye PO bana do", "create_purchase", "Aurora Metals"),
    ("कृपया Northwind Components के लिए नया बिक्री ऑर्डर बनाइए", "create_sales", "Northwind Components"),
    ("कृपया खरीद का ऑर्डर बनाओ", "create_purchase", ""),
    ("Could you check the status of PO 204?", "procurement", "PO-204"),
    ("Please look up WO-204 for me", "manufacturing", "WO-204"),
    ("Find the material ACME and Sons", "inventory", "ACME and Sons"),
    ('Search for "Stock Connect Ltd" please', "search", "Stock Connect Ltd"),
    ("Where are my sales orders for ACME?", "sales", "ACME"),
    ("Invoice for the supplier Northwind Components", "supplier_invoices", "Northwind Components"),
    ("Could you find the supplier for Northwind Components?", "suppliers", "Northwind Components"),
    ("suppliers Assistant Supplier 348d17f7", "suppliers", "Assistant Supplier 348d17f7"),
    ("Could you check inventory stock for Brass Rod?", "inventory", "Brass Rod"),
    ("Check stock for Spring Sale Shirts", "inventory", "Spring Sale Shirts"),
    ("Can you open sales reports?", "reports", ""),
    ("samaan AB-001", "inventory", "AB-001"),
])
def test_composes_a_new_command(phrase: str, action_id: str, query: str) -> None:
    result = parse_command(phrase)
    assert result is not None
    assert (result.action_id, result.query) == (action_id, query)


@pytest.mark.unit
@pytest.mark.parametrize(("phrase", "has_open_order", "action_id", "query"), [
    ("workorder kaha se banau", False, "create_work", ""),
    ("Where do I create a work order?", False, "create_work", ""),
    ("abhi work order bana diya ab next stey kya hai", False, "work_progress", ""),
    ("ab kya karu", True, "work_progress", ""),
    ("show my ye wala work order progress", True, "work_progress", ""),
    ("वर्क ऑर्डर की प्रगति", False, "work_progress", ""),
    ("show progress for WO 204", True, "work_progress", "WO-204"),
    ("Show the status of PO-204", True, "procurement", "PO-204"),
])
def test_work_order_help_uses_the_reference_or_page_context(
    phrase: str, has_open_order: bool, action_id: str, query: str,
) -> None:
    result = parse_command(phrase, work_order_context=has_open_order)
    assert result is not None
    assert (result.action_id, result.query) == (action_id, query)


@pytest.mark.unit
def test_ambiguous_and_negative_commands_do_not_choose_an_action() -> None:
    ambiguous = parse_command("Show sales orders and work orders")
    assert ambiguous is not None
    assert ambiguous.action_id is None
    assert ambiguous.choices == ("sales", "manufacturing")
    negative = parse_command("Don't create a new purchase order for Aurora Metals")
    assert negative is not None
    assert negative.unsupported and negative.action_id is None
    unfamiliar = parse_command("prepare amber paperwork")
    assert unfamiliar is not None
    assert unfamiliar.action_id is None


@pytest.mark.unit
@pytest.mark.parametrize(("phrase", "query", "period"), [
    ("what is my footware sale", "footware", "all"),
    ("What were sales for ACME and Sons last month?", "ACME and Sons", "last_month"),
    ("How much footwear did we sell last month?", "footwear", "last_month"),
    ("मुझे इस महीने जूते की बिक्री बताइए", "जूते", "this_month"),
    ("Ceramics ki sales kitni hui aaj?", "Ceramics", "today"),
])
def test_recognizes_sales_questions_without_industry_vocabulary(phrase: str, query: str, period: str) -> None:
    result = parse_command(phrase)
    assert result is not None
    assert (result.action_id, result.query, result.period) == ("sales_summary", query, period)


@pytest.mark.unit
def test_existing_examples_keep_their_registered_meaning() -> None:
    for phrase, action_id in REGISTRY.examples.items():
        result = parse_command(phrase)
        # Exact example matching still covers any remaining legacy phrases.
        if result is not None:
            assert result.action_id == action_id, phrase


@pytest.mark.parametrize(("text", "action_id"), [
    ("कितने बीओएम हैं?", "count_bom"),
    ("work orders kitne hain?", "count_manufacturing"),
    ("how many sales orders do we have?", "count_sales"),
    ("mujhe production report dikhao", "production_summary"),
    ("गुणवत्ता रिपोर्ट दिखाओ", "quality_summary"),
    ("low stock name low stock count", "inventory_low_stock"),
    ("pending orders from 2026-01-01 to 2026-02-28", "pending_sales_orders"),
    ("overdue invoices from 2026-01-01 to 2026-02-28", "overdue_invoices"),
    ("which items are below the reorder point?", "inventory_low_stock"),
    ("low stock mein kitne materials hain?", "inventory_low_stock"),
    ("कम स्टॉक वाली सामग्री के नाम बताओ", "inventory_low_stock"),
])
def test_recognizes_counts_and_reports(text: str, action_id: str) -> None:
    result = parse_command(text)
    assert result is not None and result.action_id == action_id


@pytest.mark.unit
@pytest.mark.parametrize(("phrase", "context", "action", "query", "version"), [
    ("is product ka kaunsa BOM version hai", True, "bom_details", "", None),
    ("kaunsa materail ye bom me use hua", True, "bom_details", "", None),
    ("uska costing", True, "bom_details", "", None),
    ("BOM costing for VALVE-DEMO-024", False, "bom_details", "VALVE-DEMO-024", None),
    ("BOM version v1.2 for Brass Valve", False, "bom_details", "Brass Valve", "v1.2"),
    ("Show all BOM versions for Brass Valve", False, "bom_versions", "Brass Valve", None),
    ("BOM v1.2 ki costing dikhao", False, "bom_details", "", "v1.2"),
    ("How do I activate a BOM?", False, "workflow_help", "bom", None),
    ("What is a bill of materials?", False, "workflow_help", "bom", None),
    ("How do I receive goods?", False, "workflow_help", "receipts", None),
    ("MedTrack software kaise use karu?", False, "workflow_help", "", None),
    ("How do I create a sales order?", False, "create_sales", "", None),
    ("Where are my sales orders for ACME?", True, "sales", "ACME", None),
])
def test_bom_details_and_workflow_help(
    phrase: str, context: bool, action: str, query: str, version: str | None,
) -> None:
    parsed = parse_command(phrase, catalog_context=context)
    assert parsed is not None
    assert (parsed.action_id, parsed.query, parsed.bom_version) == (action, query, version)
