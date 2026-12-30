from django.utils import timezone
from rest_framework import serializers

from listings.models import Listing, ListingSpec
from orders.ratings import buyer_summary, seller_summary
from .models import BuyerRequest, CartItem, Conversation, Inquiry, Message, Quotation, QuotationRequest

MONTHS = range(1, 13)


class ListingCardSerializer(serializers.ModelSerializer):
    """Compact product card used on rails, search and related products."""

    seller_name = serializers.SerializerMethodField()
    seller_verified = serializers.BooleanField(source="seller.is_verified", read_only=True)
    thumbnail = serializers.SerializerMethodField()

    class Meta:
        model = Listing
        fields = ["id", "slug", "name", "category", "quantity", "unit", "price", "price_on_request", "incoterm",
                  "min_order_qty", "seasonality_months", "source_country", "district", "region", "certifications",
                  "grade", "is_featured", "seller_name", "seller_verified", "thumbnail", "batch", "created_at"]

    def get_seller_name(self, obj):
        return obj.organization.name if obj.organization_id else obj.seller.name

    def get_thumbnail(self, obj):
        request = self.context.get("request")
        image = obj.thumbnail or next((p.image for p in obj.photos.all()), None)
        if not image:
            return None
        return request.build_absolute_uri(image.url) if request else image.url


class ListingSpecSerializer(serializers.ModelSerializer):
    class Meta:
        model = ListingSpec
        fields = ["label", "value", "position"]


class OrgProductSerializer(serializers.ModelSerializer):
    """Create and edit an organization's marketplace products."""

    specs = ListingSpecSerializer(many=True, required=False)
    batch_code = serializers.CharField(source="batch.batch_code", read_only=True, default="")
    likes = serializers.IntegerField(source="likes.count", read_only=True)

    class Meta:
        model = Listing
        fields = ["id", "slug", "name", "category", "quantity", "unit", "price", "price_on_request", "description",
                  "district", "region", "grade", "thumbnail", "min_order_qty", "incoterm", "seasonality_months",
                  "source_country", "certifications", "is_featured", "featured_until", "is_active",
                  "views_count", "likes", "batch_code", "specs", "created_at"]
        read_only_fields = ["slug", "views_count", "is_featured", "featured_until", "created_at"]
        extra_kwargs = {"district": {"required": False}}

    def validate_seasonality_months(self, value):
        if any(m not in MONTHS for m in value):
            raise serializers.ValidationError("Months must be numbers from 1 to 12.")
        return sorted(set(value))

    def validate_certifications(self, value):
        return [str(c).strip()[:40] for c in value if str(c).strip()][:10]

    def validate_source_country(self, value):
        value = value.upper()
        if len(value) != 2 or not value.isalpha():
            raise serializers.ValidationError("Use a two-letter country code, e.g. UG.")
        return value

    def validate(self, attrs):
        if not attrs.get("price_on_request", getattr(self.instance, "price_on_request", False)):
            if attrs.get("price", getattr(self.instance, "price", 0)) <= 0:
                raise serializers.ValidationError({"price": "Enter a price, or choose 'Price on request'."})
        if attrs.get("min_order_qty", 1) < 1:
            raise serializers.ValidationError({"min_order_qty": "Minimum order must be at least 1."})
        return attrs

    def _save_specs(self, listing, specs):
        if specs is None:
            return
        listing.specs.all().delete()
        ListingSpec.objects.bulk_create([
            ListingSpec(listing=listing, label=s["label"].strip()[:80], value=s["value"].strip()[:255], position=i)
            for i, s in enumerate(specs[:20]) if s.get("label", "").strip() and s.get("value", "").strip()
        ])

    def create(self, validated_data):
        specs = validated_data.pop("specs", None)
        listing = super().create(validated_data)
        self._save_specs(listing, specs)
        return listing

    def update(self, instance, validated_data):
        specs = validated_data.pop("specs", None)
        listing = super().update(instance, validated_data)
        self._save_specs(listing, specs)
        return listing


class QuotationRequestSerializer(serializers.ModelSerializer):
    listing = serializers.PrimaryKeyRelatedField(queryset=Listing.objects.filter(is_active=True))
    listing_slug = serializers.CharField(source="listing.slug", read_only=True, default="")
    buyer_name = serializers.SerializerMethodField()
    seller_name = serializers.SerializerMethodField()
    quotation_count = serializers.SerializerMethodField()
    buyer_rating = serializers.SerializerMethodField()

    class Meta:
        model = QuotationRequest
        fields = ["id", "listing", "listing_slug", "product_name", "quantity", "unit", "comment", "buyer_name",
                  "buyer_rating", "seller_name", "status", "quotation_count", "conversation", "created_at"]
        read_only_fields = ["product_name", "unit", "status", "conversation", "created_at"]

    def get_buyer_name(self, obj):
        return obj.buyer_org.name if obj.buyer_org_id else obj.buyer.name

    def get_seller_name(self, obj):
        return obj.seller_org.name if obj.seller_org_id else obj.seller.name

    def get_quotation_count(self, obj):
        return obj.quotations.count()

    def get_buyer_rating(self, obj):
        """How sellers rated this buyer: the average and the count only (rule T7)."""
        return buyer_summary(obj.buyer_id, obj.buyer_org_id)

    def validate_quantity(self, v):
        if v <= 0:
            raise serializers.ValidationError("Enter a quantity greater than zero.")
        return v


class QuotationSerializer(serializers.ModelSerializer):
    seller_name = serializers.SerializerMethodField()
    buyer_name = serializers.CharField(source="buyer.name", read_only=True)
    total = serializers.IntegerField(read_only=True)
    is_expired = serializers.SerializerMethodField()
    seller_receives = serializers.SerializerMethodField()
    seller_rating = serializers.SerializerMethodField()
    payment = serializers.SerializerMethodField()

    class Meta:
        model = Quotation
        fields = ["id", "request", "buyer_request", "listing", "product_name", "seller_name", "seller_rating", "buyer_name",
                  "quantity", "unit", "unit_price", "total", "incoterm", "valid_until", "notes", "status",
                  "is_expired", "seller_receives", "order", "payment", "created_at"]
        read_only_fields = ["request", "buyer_request", "listing", "product_name", "status", "order", "created_at"]

    def get_seller_name(self, obj):
        return obj.seller_org.name if obj.seller_org_id else obj.seller.name

    def get_is_expired(self, obj):
        return obj.valid_until < timezone.localdate()

    def get_seller_rating(self, obj):
        """How buyers rated this seller: the average and the count only (rule T7)."""
        return seller_summary(obj.seller_id, obj.seller_org_id)

    def get_payment(self, obj):
        """The order made from an accepted quote, with what the buyer pays and whether it is paid.

        The buyer pays from the quote itself: /orders/<id>/ only lists a seller-role account's sales,
        so a cooperative or farmer who buys could never reach the order to pay for it.
        """
        order = obj.order if obj.order_id else None
        if order is None:
            return None
        return {
            "id": order.id, "item_name": order.item_name, "quantity": order.quantity, "unit": order.unit,
            "total": order.total, "delivery_fee": order.delivery_fee,
            "is_paid": order.payments.filter(status__in=["held", "released"]).exists(),
        }

    def get_seller_receives(self, obj):
        """What the seller is paid for this quote after the platform fee (rule Q10)."""
        from payments.fees import split_fee
        from payments.models import PlatformSettings
        return split_fee(obj.total, PlatformSettings.load().commission_rate)[1]


class QuoteCreateSerializer(serializers.Serializer):
    unit_price = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, required=False)
    valid_until = serializers.DateField()
    incoterm = serializers.ChoiceField(choices=Listing.Incoterm.choices, default="EXW")
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")

    def validate_valid_until(self, v):
        if v < timezone.localdate():
            raise serializers.ValidationError("The quotation must be valid until today or later.")
        return v


class BuyerRequestSerializer(serializers.ModelSerializer):
    buyer_name = serializers.SerializerMethodField()
    quotation_count = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = BuyerRequest
        fields = ["id", "product_name", "category", "quantity", "unit", "district", "region", "target_price", "deadline",
                  "notes", "status", "buyer_name", "quotation_count", "is_mine", "created_at"]
        read_only_fields = ["status", "created_at"]

    def get_buyer_name(self, obj):
        return obj.buyer_org.name if obj.buyer_org_id else obj.buyer.name

    def get_quotation_count(self, obj):
        return obj.quotations.count()

    def get_is_mine(self, obj):
        request = self.context.get("request")
        return bool(request and obj.buyer_id == request.user.id)

    def validate_category(self, v):
        if v not in Listing.Category.values:
            raise serializers.ValidationError("Choose a valid category.")
        return v

    def validate_unit(self, v):
        if v not in Listing.Unit.values:
            raise serializers.ValidationError("Choose a valid unit.")
        return v

    def validate_deadline(self, v):
        if v < timezone.localdate():
            raise serializers.ValidationError("The deadline cannot be in the past.")
        return v

    def validate_quantity(self, v):
        if v <= 0:
            raise serializers.ValidationError("Enter a quantity greater than zero.")
        return v


class InquirySerializer(serializers.ModelSerializer):
    listing = serializers.PrimaryKeyRelatedField(queryset=Listing.objects.filter(is_active=True))

    class Meta:
        model = Inquiry
        fields = ["id", "kind", "listing", "message", "preferred_date", "conversation", "created_at"]
        read_only_fields = ["conversation", "created_at"]

    def validate(self, attrs):
        if attrs["kind"] in (Inquiry.Kind.QUESTION, Inquiry.Kind.MEETING) and len(attrs.get("message", "").strip()) < 5:
            raise serializers.ValidationError({"message": "Write your question or what you would like to discuss."})
        if attrs["kind"] == Inquiry.Kind.MEETING and not attrs.get("preferred_date"):
            raise serializers.ValidationError({"preferred_date": "Choose a preferred meeting date."})
        return attrs


class CartItemSerializer(serializers.ModelSerializer):
    product = serializers.SerializerMethodField()
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = ["id", "listing", "quantity", "product", "line_total", "added_at"]

    def get_product(self, obj):
        return ListingCardSerializer(obj.listing, context=self.context).data

    def get_line_total(self, obj):
        return obj.quantity * obj.listing.price


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source="sender.name", read_only=True, default="")
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ["id", "sender_name", "is_mine", "body", "created_at"]
        read_only_fields = ["created_at"]

    def get_is_mine(self, obj):
        return obj.sender_id == self.context["request"].user.id

    def validate_body(self, v):
        v = v.strip()
        if not v:
            raise serializers.ValidationError("Write a message.")
        return v


class ConversationSerializer(serializers.ModelSerializer):
    other_party = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()
    unread = serializers.SerializerMethodField()
    listing_slug = serializers.CharField(source="listing.slug", read_only=True, default="")

    class Meta:
        model = Conversation
        fields = ["id", "subject", "listing_slug", "other_party", "last_message", "unread", "last_message_at"]

    def get_other_party(self, obj):
        me = self.context["request"].user.id
        other = next((p.user for p in obj.participants.all() if p.user_id != me), None)
        return other.name if other else ""

    def get_last_message(self, obj):
        msg = obj.messages.order_by("-created_at").first()
        return msg.body[:140] if msg else ""

    def get_unread(self, obj):
        me = self.context["request"].user.id
        mine = next((p for p in obj.participants.all() if p.user_id == me), None)
        qs = obj.messages.exclude(sender_id=me)
        if mine and mine.last_read_at:
            qs = qs.filter(created_at__gt=mine.last_read_at)
        return qs.count()
