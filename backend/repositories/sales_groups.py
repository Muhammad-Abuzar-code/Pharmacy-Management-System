# How to group sales report rows. These are fixed SQL pieces, never user input.
# Needs the aliases: s = sales, ib = inventory_batches, m = medicines.
GROUPS = {
    "medicine": ("m.name", ""),
    "category": (
        "COALESCE(c.name, 'Uncategorized')",
        "LEFT JOIN categories AS c ON c.category_id = m.category_id",
    ),
    "cashier": (
        "COALESCE(u.full_name, u.username)",
        "INNER JOIN users AS u ON u.user_id = s.user_id",
    ),
}


def get_group(group: str) -> tuple[str, str]:
    if group not in GROUPS:
        raise ValueError("Group must be medicine, category or cashier.")
    return GROUPS[group]
