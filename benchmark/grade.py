# Decides if an answer is right, by looking for the expected numbers and names in it.
import re
import unicodedata

STATES = {"SP": "sao paulo", "RJ": "rio de janeiro", "MG": "minas gerais", "RS": "rio grande do sul",
          "PR": "parana", "SC": "santa catarina", "BA": "bahia", "DF": "distrito federal",
          "ES": "espirito santo", "GO": "goias", "PE": "pernambuco", "CE": "ceara"}
CATEGORIES = ["health_beauty", "watches_gifts", "bed_bath_table", "sports_leisure", "computers_accessories",
              "furniture_decor", "housewares", "cool_stuff", "garden_tools", "toys", "baby", "perfumery",
              "telephony", "office_furniture", "stationery", "pet_shop", "electronics", "small_appliances",
              "musical_instruments", "fashion_bags_accessories", "consoles_games", "luggage_accessories",
              "auto", "computers"]
SIZES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}


def plain(text):
    """Removes accents, so that São Paulo matches Sao Paulo."""
    text = unicodedata.normalize("NFKD", text.replace("\u2019", "'").replace("\u2011", "-"))
    return "".join(c for c in text if not unicodedata.combining(c))


def numbers_in(text):
    found = re.findall(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?:\s*(k|thousand|m|million)\b)?", text, flags=re.I)
    return [float(n.replace(",", "")) * SIZES.get(size.lower(), 1) for n, size in found]


def first_mention(text, kind, name):
    if kind == "state":
        match = re.search(rf"\b{name}\b|(?i:\b{STATES.get(name, name)}\b)", text)
    else:  # bed_bath_table also matches "Bed, Bath & Table"
        match = re.search(r"\b" + r"(?:[\s_,&*-]|and)+".join(name.split("_")) + r"\b", text, flags=re.I)
    return match.start() if match else None


def passes(check, answer):
    text = plain(answer)
    if "number" in check:
        return any(abs(n - check["number"]) <= check["tolerance"] + 1e-9 for n in numbers_in(text))
    if "any_of" in check:
        return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text, flags=re.I) for w in check["any_of"])
    known = set(STATES if check["kind"] == "state" else CATEGORIES) | set(check["names"])
    places = sorted((place, len(name) * -1, name) for name in known
                    if (place := first_mention(text, check["kind"], name)) is not None)
    order, used = [], set()
    for place, _, name in places:  # "computers accessories" must not also count as "computers"
        if place not in used:
            order.append(name)
            used.add(place)
    return set(order[:len(check["names"])]) == set(check["names"])


def is_right(question, answer):
    return all(passes(check, answer) for check in question["checks"])
