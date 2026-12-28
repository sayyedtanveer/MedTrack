from decimal import Decimal, InvalidOperation

from backend.app.application.shared.import_framework import (
    BaseImportService, cell_text, common_errors, issue, row_name,
)
from backend.app.infrastructure.persistence.models.supplier_model import SupplierModel


class SupplierImportService(BaseImportService):
    model = SupplierModel
    entity_type = "supplier"
    export_fields = {'Name*': 'name', 'Contact Person': 'contact_person', 'Email': 'email', 'Phone': 'phone', 'Address': 'address', 'GST Number': 'gst', 'Payment Terms': 'payment_terms', 'Performance Rating': 'performance_rating'}
    preserve_on_blank = frozenset({"performance_rating"})

    def __init__(self, session, tenant_id, user_id):
        super().__init__(session, tenant_id, user_id)
        self.module_name = "SUPPLIERS"

    def get_template_columns(self) -> list[str]:
        return ["Name*", "Contact Person", "Email", "Phone", "Address",
                "GST Number", "Payment Terms", "Performance Rating"]

    def get_instructions(self) -> list[tuple[str, str]]:
        return super().get_instructions() + [
            ("Name*", "Mandatory, max 255 characters."),
            ("Email", "Optional, valid email address."),
            ("Performance Rating", "Optional, decimal between 0.00 and 5.00."),
        ]

    async def validate_row(self, row_data: dict) -> list[dict]:
        errors = common_errors(row_data, {"Email": 255, "Contact Person": 255, "Phone": 50, "Payment Terms": 100})
        rating = cell_text(row_data.get("Performance Rating"))
        if rating:
            try:
                value = Decimal(rating)
                if not value.is_finite() or not 0 <= value <= 5:
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                errors.append(issue("Performance Rating", rating, "Must be a finite number between 0 and 5"))
        return errors

    def make_values(self, row_data: dict, code: str) -> dict:
        rating = cell_text(row_data.get("Performance Rating"))
        return {
            "tenant_id": self.tenant_id, "code": code, "name": row_name(row_data),
            "contact_person": cell_text(row_data.get("Contact Person")) or None,
            "email": cell_text(row_data.get("Email")) or None,
            "phone": cell_text(row_data.get("Phone")) or None,
            "address": cell_text(row_data.get("Address")) or None,
            "gst": cell_text(row_data.get("GST Number")).upper() or None,
            "payment_terms": cell_text(row_data.get("Payment Terms")) or None,
            "performance_rating": Decimal(rating) if rating else None,
            "created_by": self.user_id, "updated_by": self.user_id,
        }
