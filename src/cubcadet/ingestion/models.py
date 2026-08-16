import hashlib
from datetime import datetime
from sqlalchemy import (
    BigInteger, Boolean, DateTime, Enum, ForeignKey,
    Index, String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _url_hash(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    model_number: Mapped[str | None] = mapped_column(String(100), index=True)
    category: Mapped[str | None] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(Text, nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    scraped_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    specs: Mapped[list["ProductSpec"]] = relationship(back_populates="product", cascade="all, delete-orphan")
    manuals: Mapped[list["Manual"]] = relationship(back_populates="product", cascade="all, delete-orphan")

    @classmethod
    def make_url_hash(cls, url: str) -> str:
        return _url_hash(url)


class ProductSpec(Base):
    __tablename__ = "product_specs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), nullable=False)
    spec_key: Mapped[str] = mapped_column(String(255), nullable=False)
    spec_value: Mapped[str | None] = mapped_column(Text)

    product: Mapped["Product"] = relationship(back_populates="specs")

    __table_args__ = (Index("ix_product_specs_product_key", "product_id", "spec_key"),)


class Manual(Base):
    __tablename__ = "manuals"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), nullable=False)
    pdf_url: Mapped[str] = mapped_column(Text, nullable=False)
    pdf_url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    local_path: Mapped[str | None] = mapped_column(Text)
    english_path: Mapped[str | None] = mapped_column(Text)
    form_code: Mapped[str | None] = mapped_column(String(50))
    downloaded: Mapped[bool] = mapped_column(Boolean, default=False)
    preprocessed: Mapped[bool] = mapped_column(Boolean, default=False)
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime)
    preprocessed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    product: Mapped["Product"] = relationship(back_populates="manuals")

    __table_args__ = (
        UniqueConstraint("pdf_url_hash", "product_id", name="uq_manual_url_product"),
    )

    @classmethod
    def make_url_hash(cls, url: str) -> str:
        return _url_hash(url)


class ScrapeLog(Base):
    __tablename__ = "scrape_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        Enum("pending", "success", "failed", "skipped"), default="pending"
    )
    http_status: Mapped[int | None] = mapped_column()
    error_message: Mapped[str | None] = mapped_column(Text)
    last_attempted_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_succeeded_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @classmethod
    def make_url_hash(cls, url: str) -> str:
        return _url_hash(url)


class Accessory(Base):
    __tablename__ = "accessories"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    product_url: Mapped[str] = mapped_column(Text, nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    image_url: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(100))
    scraped_at: Mapped[datetime | None] = mapped_column(DateTime)
    indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @classmethod
    def make_url_hash(cls, url: str) -> str:
        return _url_hash(url)
