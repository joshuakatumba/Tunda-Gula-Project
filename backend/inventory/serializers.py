from rest_framework import serializers

from listings.models import Listing

from .models import StockMovement


class StockProductSerializer(serializers.ModelSerializer):
    stock_left = serializers.IntegerField(source="quantity", read_only=True)
    last_change_at = serializers.DateTimeField(read_only=True, default=None)

    class Meta:
        model = Listing
        fields = ["id", "name", "category", "grade", "unit", "stock_left", "is_active", "last_change_at"]


class StockMovementSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="listing.name", read_only=True)
    unit = serializers.CharField(source="listing.unit", read_only=True)
    created_by_name = serializers.CharField(source="created_by.name", read_only=True, default="")

    class Meta:
        model = StockMovement
        fields = ["id", "listing", "product_name", "unit", "direction", "reason", "quantity", "balance_after",
                  "order", "collection", "note", "created_by_name", "created_at"]
        read_only_fields = fields


class StockMoveSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=10_000_000)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
