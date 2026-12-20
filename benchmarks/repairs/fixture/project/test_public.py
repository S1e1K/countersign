import unittest
from datetime import date

from booking import open_days
from rates import hire_cents
from rebates import due_cents


START = date(2025, 3, 3)
STOP = date(2025, 3, 10)
CLOSED = [date(2025, 3, d) for d in (4, 4, 8)]


class RentalInvoice(unittest.TestCase):
    def test_calendar(self):
        self.assertEqual(open_days(START, STOP, CLOSED.copy()), 4)

    def test_hire(self):
        self.assertEqual(hire_cents(4, 2), 9000)

    def test_rebate(self):
        self.assertEqual(due_cents(9000, 25), 8977)

    def test_invoice(self):
        days = open_days(START, STOP, CLOSED.copy())
        self.assertEqual(due_cents(hire_cents(days, 2), 25), 8977)
