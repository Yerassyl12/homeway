from sqlalchemy import BigInteger, Float, Identity, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Address(Base):
    """Адрес Алматы из OpenStreetMap (scripts/import_addresses.py). Без номера — сама улица."""

    __tablename__ = "addresses"
    __table_args__ = (
        Index(
            "ix_addresses_street_key_trgm",
            "street_key",
            postgresql_using="gin",
            postgresql_ops={"street_key": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    street: Mapped[str] = mapped_column(String(200))
    housenumber: Mapped[str | None] = mapped_column(String(40))
    street_key: Mapped[str] = mapped_column(String(200))
    number_key: Mapped[str | None] = mapped_column(String(40), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
