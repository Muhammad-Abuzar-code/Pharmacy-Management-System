def to_base(boxes: int, strips: int, units: int, units_per_strip: int, strips_per_box: int) -> int:
    """Convert boxes + strips + units into base units."""
    units_per_box = units_per_strip * strips_per_box
    from_boxes = boxes * units_per_box
    from_strips = strips * units_per_strip
    return from_boxes + from_strips + units


def split_base(base: int, units_per_strip: int, strips_per_box: int) -> tuple[int, int, int]:
    """Convert base units into (boxes, strips, units)."""
    units_per_box = units_per_strip * strips_per_box
    boxes = base // units_per_box
    left = base % units_per_box
    strips = left // units_per_strip
    units = left % units_per_strip
    return boxes, strips, units
