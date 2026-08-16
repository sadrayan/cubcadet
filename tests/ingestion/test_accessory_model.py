import pytest
from sqlalchemy import create_engine, inspect

from cubcadet.ingestion.models import Accessory, Base


@pytest.fixture
def engine():
    eng = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


def test_accessories_table_created(engine):
    inspector = inspect(engine)
    assert "accessories" in inspector.get_table_names()


def test_accessories_columns(engine):
    inspector = inspect(engine)
    cols = {c["name"] for c in inspector.get_columns("accessories")}
    expected = {
        "id", "name", "sku", "description", "product_url", "url_hash",
        "image_url", "category", "scraped_at", "indexed", "indexed_at", "created_at",
    }
    assert expected == cols


def test_make_url_hash():
    h = Accessory.make_url_hash("https://www.cubcadet.ca/en/product/123")
    assert len(h) == 64
    assert h == Accessory.make_url_hash("https://www.cubcadet.ca/en/product/123")
