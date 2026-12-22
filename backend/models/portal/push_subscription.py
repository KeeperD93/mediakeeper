"""Push subscription model — one row per account and per device."""
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)

from models.base import Base


class PushSubscription(Base):
    """A device's push box, as the browser handed it over.

    CASCADE on ``user_id``: strictly personal data, it leaves with the account.
    ``endpoint`` is unique so a browser that subscribes again updates its own
    row instead of piling duplicates that would each get the same message.
    """

    __tablename__ = "push_subscriptions"
    __table_args__ = (UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # The push service's address for this device. 500 leaves room for the
    # longest form seen in the wild, around 200 characters.
    endpoint = Column(String(500), nullable=False)
    # The device's public key (65 bytes) and shared secret (16 bytes), both
    # base64url, used to encrypt every message we send it.
    p256dh = Column(String(140), nullable=False)
    auth = Column(String(40), nullable=False)
    # What the person reads in their device list ("Chrome on Windows").
    device_label = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_seen_at = Column(DateTime(timezone=True), server_default=func.now())
    last_error_at = Column(DateTime(timezone=True), nullable=True)
    # Sends in a row its service never finished answering, and until when that
    # leaves it alone.
    timeouts = Column(Integer, nullable=False, default=0, server_default="0")
    aside_until = Column(DateTime(timezone=True), nullable=True)
