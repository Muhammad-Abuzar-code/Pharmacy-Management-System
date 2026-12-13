from dataclasses import dataclass


@dataclass
class SaleLine:
    """One medicine the cashier wants to sell. Not a table row.

    SaleService turns each line into one or more sale_items rows (one per batch used).
    """

    medicine_id: int
    quantity_boxes: int = 0
    quantity_strips: int = 0
    quantity_units: int = 0
