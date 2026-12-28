from decimal import Decimal, InvalidOperation
from typing import Any

from backend.app.application.shared.import_framework import (
    BaseImportService, cell_text, common_errors, issue, row_name,
)
from backend.app.infrastructure.persistence.models.sales_models import ClientModel


class ClientImportService(BaseImportService):
    model = ClientModel
    entity_type = "customer"
    export_fields = {'Name*': 'name', 'Email': 'email', 'Phone': 'phone', 'Address': 'address', 'GST Number': 'gst_number', 'Credit Limit': 'credit_limit', 'Payment Terms (Days)': 'payment_terms_days'}
    preserve_on_blank = frozenset({"credit_limit"})

    def __init__(self, session, tenant_id, user_id):
        super().__init__(session, tenant_id, user_id)
        self.module_name = "CLIENTS"

    def get_template_columns(self) -> list[str]:
        return ["Name*", "Email", "Phone", "Address", "GST Number",
                "Credit Limit", "Payment Terms (Days)"]

    def get_instructions(self) -> list[tuple[str, str]]:
        return super().get_instructions() + [
            ("Name*", "Mandatory, max 255 characters."),
            ("Email", "Optional, valid email address, max 255 characters."),
            ("Phone", "Optional, max 20 characters. Use text to preserve leading zeros."),
            ("Address", "Optional, max 500 characters."),
            ("Credit Limit", "Optional, numeric, up to 14 integer and 4 decimal digits."),
            ("Payment Terms (Days)", "Optional, whole number from 0 to 365."),
        ]

    async def validate_row(self, row_data: dict[str, Any]) -> list[dict]:
        errors = common_errors(row_data, {"Email": 255, "Phone": 20, "Address": 500})
        credit = cell_text(row_data.get("Credit Limit"))
        if credit:
            try:
                number = Decimal(credit)
                if not number.is_finite() or abs(number) >= Decimal("99999999999999.99995"):
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                errors.append(issue("Credit Limit", credit, "Must be a finite number within the supported credit limit range"))
        terms = cell_text(row_data.get("Payment Terms (Days)"))
        if terms:
            try:
                number = Decimal(terms)
                if not number.is_finite() or number != number.to_integral_value() or not 0 <= number <= 365:
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                errors.append(issue("Payment Terms (Days)", terms, "Must be a whole number from 0 to 365"))
        return errors

    def make_values(self, row_data: dict, code: str) -> dict:
        credit = cell_text(row_data.get("Credit Limit"))
        terms = cell_text(row_data.get("Payment Terms (Days)"))
        return {
            "tenant_id": self.tenant_id, "code": code, "name": row_name(row_data),
            "email": cell_text(row_data.get("Email")) or None,
            "phone": cell_text(row_data.get("Phone")) or None,
            "address": cell_text(row_data.get("Address")) or None,
            "gst_number": cell_text(row_data.get("GST Number")).upper() or None,
            "credit_limit": Decimal(credit) if credit else None,
            "payment_terms_days": int(Decimal(terms)) if terms else 0,
        }
