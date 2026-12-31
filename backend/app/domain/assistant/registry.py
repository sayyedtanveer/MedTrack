from dataclasses import dataclass
import re
from typing import Literal

from backend.app.domain.assistant.intent import normalize


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    kind: Literal["search", "navigate", "guide", "report"]
    examples: tuple[str, ...]
    subjects: tuple[str, ...] = ()
    create_action: str | None = None


class ActionRegistry:
    def __init__(self, actions: tuple[Action, ...]) -> None:
        self.actions: dict[str, Action] = {}
        self.examples: dict[str, str] = {}
        for action in actions:
            self.register(action)

    def register(self, action: Action) -> None:
        if action.id in self.actions:
            raise ValueError("Duplicate assistant action ID")
        examples = dict.fromkeys(normalize(phrase) for phrase in (*action.examples, action.label))
        if not all(examples) or self.examples.keys() & examples.keys():
            raise ValueError("Assistant action phrases must be distinct and non-empty")
        self.actions[action.id] = action
        self.examples.update(dict.fromkeys(examples, action.id))

    def samples(self) -> list[tuple[str, str]]:
        return list(self.examples.items())


REGISTRY = ActionRegistry((
    Action("count_bom", "Count BOM versions", "report", ("how many boms", "kitne bom hain")),
    Action("count_manufacturing", "Count work orders", "report", ("how many work orders", "kitne work orders hain")),
    Action("count_inventory", "Count materials", "report", ("how many materials", "kitne materials hain")),
    Action("count_sales", "Count sales orders", "report", ("how many sales orders", "kitne sales orders hain")),
    Action("count_procurement", "Count purchase orders", "report", ("how many purchase orders", "kitne purchase orders hain")),
    Action("production_summary", "Production summary", "report", ("production report", "work order summary", "production report dikhao")),
    Action("inventory_summary", "Inventory summary", "report", ("inventory report", "stock report", "inventory report dikhao")),
    Action("inventory_low_stock", "Show low-stock items", "report", ("low stock count", "low stock names", "stock kam hai", "कम स्टॉक")),
    Action("pending_sales_orders", "Pending sales orders", "report", ("orders awaiting approval", "pending orders", "approval pending sales orders")),
    Action("overdue_invoices", "Overdue customer invoices", "report", ("overdue invoices", "past due invoices", "late customer invoices")),
    Action("procurement_summary", "Procurement summary", "report", ("procurement report", "purchase order summary", "purchase report dikhao")),
    Action("quality_summary", "Quality summary", "report", ("quality report", "qc report", "quality report dikhao")),
    Action("finance_summary", "Finance summary", "report", ("finance report", "financial summary", "finance report dikhao")),
    Action("report_manufacturing_kpis", "Manufacturing KPIs", "report", ("production kpis", "manufacturing kpi report", "oee and yield", "उत्पादन प्रदर्शन")),
    Action("report_output", "Production output", "report", ("planned vs actual production", "production output report", "production output dikhao")),
    Action("report_top_clients", "Top customers by order value", "report", ("top customers", "top clients", "top customers by sales")),
    Action("report_finance_profit_loss", "Profit and loss", "report", ("profit and loss report", "net profit", "profit loss dikhao", "लाभ हानि")),
    Action("report_finance_cash_flow", "Cash flow", "report", ("cash flow report", "cash flow dikhao", "नकदी प्रवाह")),
    Action("search", "Search ERP", "search", ("search", "find", "look up", "dhundo", "khojo", "खोजो", "ढूंढो", "ढूँढो")),
    Action("sales", "Find sales orders", "search", ("sales orders", "show sales orders", "sales order dikhao", "बिक्री आदेश दिखाओ"),
           ("sales order", "customer order", "sales", "so", "बिक्री आदेश", "बिक्री ऑर्डर", "bikri order"), "create_sales"),
    Action("sales_summary", "Summarize booked sales", "report",
           ("total sales", "sales summary", "bikri kitni hai", "कुल बिक्री")),
    Action("clients", "Find customers", "search", ("clients", "customers", "customer dikhao", "ग्राहक खोजो"),
           ("client", "customer", "buyer", "ग्राहक", "grahak")),
    Action("inventory", "Find materials", "search", ("materials", "check stock", "inventory stock", "stock dikhao", "सामग्री खोजो"),
           ("material", "raw material", "stock", "stock level", "inventory", "samaan", "saman", "maal", "स्टॉक", "सामग्री", "माल", "भंडार")),
    Action("manufacturing", "Find work orders", "search", ("work orders", "show work orders", "work order dikhao", "कार्य आदेश दिखाओ"),
           ("work order", "workorder", "production order", "manufacturing order", "job order", "wo", "कार्य आदेश", "उत्पादन आदेश", "वर्क ऑर्डर"), "create_work"),
    Action("work_progress", "Show work order progress", "report",
           ("work order progress", "work order status", "work order next step", "वर्क ऑर्डर की प्रगति")),
    Action("procurement", "Find purchase orders", "search", ("purchase orders", "supplier orders", "po dikhao", "खरीद आदेश दिखाओ"),
           ("purchase order", "supplier order", "procurement order", "po", "खरीद आदेश", "खरीद ऑर्डर", "क्रय आदेश", "kharid order"), "create_purchase"),
    Action("quality", "Find inspections", "search", ("quality inspections", "qc inspection", "inspection dikhao", "गुणवत्ता जांच दिखाओ"),
           ("quality inspection", "quality check", "inspection", "qc", "गुणवत्ता जांच", "जाँच", "जांच")),
    Action("finance", "Find invoices", "search", ("invoices", "show invoices", "invoice dikhao", "चालान दिखाओ"),
           ("invoice", "customer invoice", "sales invoice", "चालान", "बिल", "chalan")),
    Action("bom", "Find bills of materials", "search", ("boms", "bill of materials", "bom dikhao", "सामग्री सूची दिखाओ"),
           ("bom", "bill of material", "सामग्री सूची", "बीओएम", "बी ओ एम")),
    Action("bom_details", "Show BOM details", "report",
           ("bom details", "bom version", "bom costing", "bom materials", "सामग्री सूची की लागत")),
    Action("bom_versions", "List BOM versions", "report", ("bom versions", "bom history", "सामग्री सूची के संस्करण")),
    Action("products", "Find products", "search", ("products", "product catalog", "product dikhao", "उत्पाद दिखाओ"),
           ("product", "product catalog", "finished good", "उत्पाद", "product catalogue")),
    Action("deliveries", "Find deliveries", "search", ("deliveries", "track shipments", "delivery dikhao", "डिलीवरी दिखाओ"),
           ("delivery", "shipment", "dispatch", "डिलीवरी", "शिपमेंट")),
    Action("suppliers", "Find suppliers", "search", ("suppliers", "find supplier", "supplier dikhao", "आपूर्तिकर्ता खोजो"),
           ("supplier", "vendor", "आपूर्तिकर्ता", "विक्रेता")),
    Action("receipts", "Find goods receipts", "search", ("goods receipts", "grn", "grn dikhao", "माल रसीद दिखाओ"),
           ("goods receipt", "receipt", "grn", "माल रसीद")),
    Action("rfqs", "Find requests for quotation", "search", ("rfq", "rfqs", "quotations", "rfq dikhao", "कोटेशन दिखाओ"),
           ("rfq", "quotation", "quote", "request for quotation", "कोटेशन")),
    Action("material_requests", "Find material requests", "search", ("material requests", "mr requests", "material request dikhao", "सामग्री अनुरोध दिखाओ"),
           ("material request", "mr request", "material requisition", "सामग्री अनुरोध")),
    Action("supplier_invoices", "Find supplier invoices", "search", ("supplier invoices", "ap invoices", "supplier invoice dikhao", "आपूर्तिकर्ता चालान दिखाओ"),
           ("supplier invoice", "vendor bill", "vendor invoice", "ap invoice", "आपूर्तिकर्ता चालान")),
    Action("design_documents", "Find design documents", "search", ("design documents", "technical documents", "drawing dikhao", "डिज़ाइन दस्तावेज़ दिखाओ"),
           ("design document", "technical document", "drawing", "design library", "डिज़ाइन दस्तावेज़", "ड्रॉइंग")),
    Action("dies", "Find dies", "search", ("dies", "die master", "die dikhao", "डाई दिखाओ"),
           ("die", "die master", "डाई")),
    Action("reports", "Open reports", "navigate", ("reports", "show reports", "reports dikhao", "रिपोर्ट दिखाओ"),
           ("report", "sales report", "inventory report", "production report", "finance report", "analytics", "रिपोर्ट")),
    Action("planning", "Open material planning", "navigate", ("mrp", "material requirements planning", "planning dikhao", "योजना दिखाओ"),
           ("mrp", "material requirements planning", "material planning", "planning", "योजना")),
    Action("create_sales", "Create sales order", "guide", ("new sales order", "sales order banao", "बिक्री आदेश बनाओ")),
    Action("create_purchase", "Create purchase order", "guide", ("new purchase order", "purchase order banao", "खरीद आदेश बनाओ")),
    Action("create_work", "Create work order", "guide", ("new work order", "work order banao", "कार्य आदेश बनाओ")),
    Action("workflow_help", "MedTrack workflow help", "navigate",
           ("medtrack help", "what can medtrack do", "help with medtrack", "software kaise use karu", "सॉफ्टवेयर की मदद")),
))


def match_example(phrase: str) -> tuple[str, str] | None:
    action = REGISTRY.examples.get(phrase)
    if action:
        return action, ""
    searchable = sorted(
        ((example, action) for example, action in REGISTRY.examples.items() if REGISTRY.actions[action].kind in {"search", "guide"}),
        key=lambda entry: len(entry[0]), reverse=True,
    )
    for example, action in searchable:
        if phrase.startswith(f"{example} "):
            return action, phrase[len(example):].strip()
    for example, action in searchable:
        if phrase.endswith(f" {example}") and (action != "search" or example not in {"search", "find", "look up"}):
            return action, phrase[:-len(example)].strip()
    return None


def search_term(raw: str, fallback: str) -> str:
    quoted = re.search(r'["\u201c]([^"\u201d]+)["\u201d]', raw)
    if quoted:
        return quoted.group(1).strip()
    if not fallback:
        return ""
    connectors = r"ke liye|for|of|named|with|ka|ki|\u0915\u0947 \u0932\u093f\u090f|\u0915\u093e|\u0915\u0940"
    fallback = re.sub(rf"^(?:{connectors})\s+|\s+(?:{connectors})$", "", fallback)
    # Match the normalized term to the raw span so document codes keep punctuation.
    words = list(re.finditer(r"\S+", raw))
    count = len(fallback.split())
    for start in range(len(words)):
        for end in range(start, min(start + count, len(words))):
            candidate = raw[words[start].start():words[end].end()]
            if normalize(candidate) == fallback:
                return candidate.strip(" ?!.,:;")
    return fallback
