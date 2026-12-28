from decimal import Decimal
import unittest

from app.documents import totals
from app.document_models import QuoteCreate
from pydantic import ValidationError


class DocumentTest(unittest.TestCase):
    def test_rounding(self):
        result = totals([{"quantity": "3", "unit_price": "10.05", "discount": "10", "vat": "19",
                          "unit_cost": "4"}])
        self.assertEqual(result["net"], "27.14")
        self.assertEqual(result["vat"], "5.16")
        self.assertEqual(result["total"], "32.30")
        self.assertEqual(result["cost"], "12.00")

    def test_external_quote_rejects_cost(self):
        with self.assertRaises(ValidationError):
            QuoteCreate(job_id="00000000-0000-0000-0000-000000000001", kind="estimate",
                        lines=[{"description": "Test", "quantity": 1, "unit_price": 10,
                                "vat": 19, "unit_cost": 5}])


if __name__ == "__main__":
    unittest.main()
