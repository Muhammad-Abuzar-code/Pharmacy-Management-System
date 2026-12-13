from frontend.components.suggestions import ranked_indices


def test_rank_exact_start_word_and_substring_before_typo():
    labels = ["Superpain", "Joint Pain", "Paint", "PAIN", "Pian relief", "Other"]
    assert ranked_indices(labels, " pain ") == [3, 2, 1, 0, 4]


def test_typo_tolerance_for_words_only():
    for text in ("antibotic", "antibiootic", "antibiotoc", "antibioitc"):
        assert ranked_indices(["Antibiotic"], text) == [0]
    assert ranked_indices(["2025", "INV-4321"], "2026") == []
    assert ranked_indices(["INV-4321"], "INV-4312") == []


def test_duplicate_labels_keep_original_positions():
    assert ranked_indices(["Other", "Tablet", "Tablet"], "tab") == [1, 2]
    assert ranked_indices(["Other", "Tablet", "Tablet"], "") == [0, 1, 2]
