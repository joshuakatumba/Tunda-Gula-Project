"""Region and district filters shared by every list that can be narrowed by place."""

from rest_framework.exceptions import ValidationError

from .districts import normalize, parse_region


def by_region(qs, value, field="region"):
    """Keep the rows in a region. Empty or "All" keeps everything; an unknown region is refused."""
    try:
        region = parse_region(value)
    except ValueError as e:
        raise ValidationError({"region": str(e)})
    return qs if region is None else qs.filter(**{field: region})


def by_district(qs, value, field="district"):
    """Keep the rows whose district is the same district as `value`, however either is spelled
    ("Luwero" finds "Luweero District"). Empty or "All" keeps everything."""
    key = normalize(value)
    if not key or str(value).strip().lower() == "all":
        return qs
    names = qs.model._default_manager.order_by().values_list(field, flat=True).distinct()
    return qs.filter(**{f"{field}__in": [n for n in names if normalize(n) == key]})


def by_place(qs, params, region_field="region", district_field="district"):
    """Apply ?region= and ?district= from query params (both may be given: they combine)."""
    qs = by_region(qs, params.get("region"), region_field)
    return by_district(qs, params.get("district"), district_field)
