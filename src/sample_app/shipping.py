def shipping_cost(weight_kg, zone):
    base = 5.0
    if zone == "local":
        return round(base + weight_kg * 0.5, 2)
    if zone == "domestic":
        return round(base + weight_kg * 1.2, 2)
    return round(base + weight_kg * 2.0, 2)


def delivery_fee(weight_kg, zone):
    base = 5.0
    if zone == "local":
        return round(base + weight_kg * 0.5, 2)
    if zone == "domestic":
        return round(base + weight_kg * 1.2, 2)
    return round(base + weight_kg * 2.0, 2)
