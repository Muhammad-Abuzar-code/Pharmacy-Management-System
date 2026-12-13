from decimal import Decimal

import pytest

from backend.models.category import Category
from backend.models.medicine import Medicine
from backend.services.category_service import CategoryService
from backend.services.medicine_service import MedicineService
from fakes import FakeConnection


# ---- categories (the category repository commits by itself, so the service has no commit to count)

class FakeCategoryRepo:
    def __init__(self):
        self.created = []
        self.updated = []
        self.deleted = []

    def get_all(self):
        return ["all"]

    def create(self, category):
        self.created.append(category)
        return 5

    def update(self, category):
        self.updated.append(category)

    def delete(self, category_id):
        self.deleted.append(category_id)


def make_category_service():
    repo = FakeCategoryRepo()
    return CategoryService(FakeConnection(), repo), repo


def test_add_category_trims_and_saves():
    service, repo = make_category_service()
    category = Category("  Pain Relief  ", description="   ")
    assert service.add_category(category) == 5
    assert repo.created[0].name == "Pain Relief"
    assert repo.created[0].description is None


@pytest.mark.parametrize("name", ["", "   "])
def test_add_category_needs_a_name(name):
    service, repo = make_category_service()
    with pytest.raises(ValueError):
        service.add_category(Category(name))
    assert repo.created == []


def test_add_category_name_cannot_exceed_100_characters():
    service, repo = make_category_service()
    with pytest.raises(ValueError):
        service.add_category(Category("x" * 101))


@pytest.mark.parametrize("category_id", [None, 0, -1])
def test_update_category_needs_a_valid_id(category_id):
    service, repo = make_category_service()
    with pytest.raises(ValueError):
        service.update_category(Category("Name", category_id=category_id))
    assert repo.updated == []


def test_update_category_saves():
    service, repo = make_category_service()
    service.update_category(Category(" Name ", description="d", category_id=2))
    assert repo.updated[0].name == "Name"


def test_delete_category_checks_id():
    service, repo = make_category_service()
    with pytest.raises(ValueError):
        service.delete_category(0)
    service.delete_category(3)
    assert repo.deleted == [3]


# ---- medicines

class FakeMedicineRepo:
    def __init__(self, fail=False):
        self.fail = fail
        self.created = []
        self.updated = []
        self.deleted = []

    def get_all(self):
        return ["all"]

    def search_by_name(self, text):
        return ["found " + text]

    def get_by_id(self, medicine_id):
        return medicine_id

    def create(self, medicine):
        if self.fail:
            raise RuntimeError("database error")
        self.created.append(medicine)
        return 9

    def update(self, medicine):
        self.updated.append(medicine)

    def delete(self, medicine_id):
        self.deleted.append(medicine_id)


def make_medicine(**changes):
    values = dict(name="Panadol", units_per_strip=10, strips_per_box=10,
                  selling_price_per_unit=Decimal("1"), selling_price_per_strip=Decimal("10"),
                  selling_price_per_box=Decimal("100"))
    values.update(changes)
    return Medicine(**values)


def make_medicine_service(fail=False):
    connection = FakeConnection()
    repo = FakeMedicineRepo(fail)
    return MedicineService(connection, repo), connection, repo


def test_add_medicine_saves_commits_and_sets_id():
    service, connection, repo = make_medicine_service()
    medicine = make_medicine(name="  Panadol ")
    assert service.add_medicine(medicine) == 9
    assert medicine.medicine_id == 9
    assert repo.created[0].name == "Panadol"
    assert connection.commits == 1
    assert connection.rollbacks == 0


@pytest.mark.parametrize("changes", [
    {"name": ""},
    {"name": "   "},
    {"units_per_strip": 0},
    {"strips_per_box": 0},
    {"selling_price_per_unit": Decimal("-1")},
    {"selling_price_per_strip": Decimal("-1")},
    {"selling_price_per_box": Decimal("-1")},
    {"tax_percent": Decimal("-1")},
    {"tax_percent": Decimal("101")},
    {"minimum_stock": -1},
])
def test_add_medicine_rejects_bad_fields_without_touching_the_database(changes):
    service, connection, repo = make_medicine_service()
    with pytest.raises(ValueError):
        service.add_medicine(make_medicine(**changes))
    assert repo.created == []
    assert connection.commits == 0
    assert connection.rollbacks == 0


def test_database_error_rolls_back_and_does_not_commit():
    service, connection, repo = make_medicine_service(fail=True)
    with pytest.raises(RuntimeError):
        service.add_medicine(make_medicine())
    assert connection.rollbacks == 1
    assert connection.commits == 0


def test_update_needs_an_id():
    service, connection, repo = make_medicine_service()
    with pytest.raises(ValueError):
        service.update_medicine(make_medicine())
    assert repo.updated == []


def test_update_saves_and_commits():
    service, connection, repo = make_medicine_service()
    service.update_medicine(make_medicine(medicine_id=4))
    assert len(repo.updated) == 1
    assert connection.commits == 1


def test_delete_commits():
    service, connection, repo = make_medicine_service()
    service.delete_medicine(4)
    assert repo.deleted == [4]
    assert connection.commits == 1


def test_blank_search_lists_everything():
    service, connection, repo = make_medicine_service()
    assert service.search("   ") == ["all"]
    assert service.search(" pan ") == ["found pan"]
