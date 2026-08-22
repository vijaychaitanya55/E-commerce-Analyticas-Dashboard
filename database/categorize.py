def categorize(description: str) -> str:
    text = description.upper()

    rules = [
        (["CHRISTMAS", "XMAS"], "Christmas & Seasonal"),
        (["EARRING", "BRACELET", "NECKLACE", "RING", "PENDANT"], "Jewelry"),
        (["MUG", "CUP", "KITCHEN", "TEAPOT", "PLATE", "BOWL", "JAR",
          "COASTER", "TRAY", "CAKE"], "Kitchen & Dining"),
        (["CARD", "STATIONERY", "PEN", "NOTEBOOK"], "Cards & Stationery"),
        (["LIGHT", "LANTERN", "CANDLE", "HOLDER", "CLOCK", "FRAME",
          "HOOK", "LAMP", "CUSHION", "DOORMAT", "DOORSTOP", "VASE"], "Home Decor"),
        (["BAG", "PURSE"], "Bags"),
        (["BOX", "STORAGE", "TIN"], "Storage"),
        (["SEWING", "RIBBON", "CRAFT"], "Craft & Sewing"),
        (["TOY", "BLOCK", "GAME", "PUZZLE", "LOLLY"], "Toys & Novelty"),
    ]

    for keywords, category in rules:
        if any(keyword in text for keyword in keywords):
            return category

    return "General"