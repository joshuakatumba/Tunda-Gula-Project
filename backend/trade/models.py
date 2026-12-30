"""
B2B trade on the marketplace: quotations, buyer requests, inquiries,
supplier relationships, a server-side cart and buyer–seller messaging.
"""

from django.conf import settings
from django.db import models

from regions.models import HasRegion

User = settings.AUTH_USER_MODEL


class Conversation(models.Model):
    subject = models.CharField(max_length=200)
    listing = models.ForeignKey("listings.Listing", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "tg_conversations"
        ordering = ["-last_message_at"]


class ConversationParticipant(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="participants")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="conversation_links")
    last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tg_conversation_participants"
        unique_together = [("conversation", "user")]


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="+")
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "tg_messages"
        ordering = ["created_at"]


class QuotationRequest(models.Model):
    """A buyer asks a seller for a price on a listing (Request Quotation)."""

    class Status(models.TextChoices):
        OPEN = "open", "Awaiting quotation"
        QUOTED = "quoted", "Quoted"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        CANCELLED = "cancelled", "Cancelled"

    listing = models.ForeignKey("listings.Listing", on_delete=models.SET_NULL, null=True, related_name="quotation_requests")
    product_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    unit = models.CharField(max_length=10)
    comment = models.TextField(blank=True, default="")
    buyer = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_quotation_requests")
    buyer_org = models.ForeignKey("organizations.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="sent_quotation_requests")
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_quotation_requests")
    seller_org = models.ForeignKey("organizations.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="received_quotation_requests")
    conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_quotation_requests"
        ordering = ["-created_at"]


class BuyerRequest(HasRegion, models.Model):
    """A public request to buy (Post a request); sellers respond with quotations."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    buyer = models.ForeignKey(User, on_delete=models.CASCADE, related_name="buyer_requests")
    buyer_org = models.ForeignKey("organizations.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="buyer_requests")
    product_name = models.CharField(max_length=200)
    category = models.CharField(max_length=20)
    quantity = models.PositiveIntegerField()
    unit = models.CharField(max_length=10)
    district = models.CharField(max_length=100, blank=True, default="", help_text="Delivery district")
    target_price = models.PositiveIntegerField(null=True, blank=True, help_text="UGX per unit")
    deadline = models.DateField()
    notes = models.TextField(blank=True, default="")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_buyer_requests"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "category"])]


class Quotation(models.Model):
    """A seller's priced offer, answering a quotation request or a buyer request."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"

    request = models.ForeignKey(QuotationRequest, on_delete=models.CASCADE, null=True, blank=True, related_name="quotations")
    buyer_request = models.ForeignKey(BuyerRequest, on_delete=models.CASCADE, null=True, blank=True, related_name="quotations")
    listing = models.ForeignKey("listings.Listing", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    product_name = models.CharField(max_length=200)
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_quotations")
    seller_org = models.ForeignKey("organizations.Organization", on_delete=models.SET_NULL, null=True, blank=True, related_name="sent_quotations")
    buyer = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_quotations")
    quantity = models.PositiveIntegerField()
    unit = models.CharField(max_length=10)
    unit_price = models.PositiveIntegerField(help_text="UGX per unit")
    incoterm = models.CharField(max_length=3, default="EXW")
    valid_until = models.DateField()
    notes = models.TextField(blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    order = models.ForeignKey("orders.Order", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_quotations"
        ordering = ["-created_at"]

    @property
    def total(self):
        return self.quantity * self.unit_price


class Inquiry(models.Model):
    class Kind(models.TextChoices):
        INTERESTED = "interested", "I'm interested"
        SAMPLE = "sample", "Request sample"
        QUESTION = "question", "Question"
        MEETING = "meeting", "Request meeting"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    listing = models.ForeignKey("listings.Listing", on_delete=models.CASCADE, related_name="inquiries")
    buyer = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_inquiries")
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_inquiries")
    message = models.TextField(blank=True, default="")
    preferred_date = models.DateField(null=True, blank=True)
    conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_inquiries"
        ordering = ["-created_at"]


class SupplierRelation(models.Model):
    class Kind(models.TextChoices):
        FOLLOW = "follow", "Following"
        SAVED = "saved", "Saved supplier"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="supplier_relations")
    supplier = models.ForeignKey(User, on_delete=models.CASCADE, related_name="supplier_followers")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_supplier_relations"
        unique_together = [("user", "supplier", "kind")]


class ListingLike(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="listing_likes")
    listing = models.ForeignKey("listings.Listing", on_delete=models.CASCADE, related_name="likes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_listing_likes"
        unique_together = [("user", "listing")]


class CartItem(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="cart_items")
    listing = models.ForeignKey("listings.Listing", on_delete=models.CASCADE, related_name="+")
    quantity = models.PositiveIntegerField()
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tg_cart_items"
        unique_together = [("user", "listing")]
        ordering = ["added_at"]
