"""Dish enrichment (temperature, weight, dish_type).

`RuleEnricher` uses keyword tables only (all tables live in this file). A Bedrock-backed
enricher (a later task) implements the same `Enricher` Protocol.
"""

import re
from dataclasses import dataclass
from typing import Protocol

from dish_common.vocabulary import DishType, Temperature, Weight

from app.seed.rows import RawDish


@dataclass(frozen=True)
class Enrichment:
    temperature: Temperature
    weight: Weight | None
    dish_type: DishType


class Enricher(Protocol):
    def enrich(self, dish: RawDish) -> Enrichment: ...

    def enrich_many(self, dishes: list[RawDish]) -> dict[int, Enrichment]: ...


def _rx(words: str) -> re.Pattern[str]:
    """Alternatives separated by '|'; whole-word match, optional plural 's'/'es'."""
    alts = "|".join(w.strip() for w in words.split("|"))
    return re.compile(rf"(?<![a-z])(?:{alts})(?:e?s)?(?![a-z])")


# Ordered: the first matching dish type wins. Form-factor words (what the dish IS) come
# before ingredient words (what it contains).
_TYPE_RULES: list[tuple[DishType, re.Pattern[str]]] = [
    (DishType("pizza"), _rx("pizza|flatbread pizza|calzone|pizzetta")),
    (DishType("burger"), _rx("burger|slider|patty melt")),
    (
        DishType("wrap"),
        _rx(
            "wrap|burrito|taco|quesadilla|fajita|enchilada|shawarma|gyro|"
            "souvlaki wrap|tortilla|roll-up|lettuce cup|arepa|crepe wrap"
        ),
    ),
    (
        DishType("sandwich"),
        _rx(
            "sandwich|sub|panini|hoagie|sloppy joe|banh mi|torta|"
            "toastie|club|pita|melt|reuben|bocadillo|dabeli|vada pav"
        ),
    ),
    (
        DishType("dumplings"),
        _rx(
            "dumpling|gyoza|momo|pierogi|potsticker|wonton|baozi|bao|"
            "samosa|empanada|mandu|khinkali|manti|pelmeni|ravioli|"
            "tortellini|dim sum|xiaolongbao|siu mai|shumai|kreplach"
        ),
    ),
    (
        DishType("soup"),
        _rx(
            "soup|broth|bisque|chowder|gazpacho|consomme|pho|matzo ball|"
            "bouillon|pozole|menudo|harira|avgolemono|borscht|"
            "hot pot|hotpot|laksa|congee|tom yum|tom kha|ajiaco|cawl|"
            "chorba|lagman|kharcho|shorba"
        ),
    ),
    (
        DishType("salad"),
        _rx(
            "salad|slaw|tabbouleh|tabouleh|fattoush|caprese|"
            "panzanella|kachumber|larb|raita|taboule|crudo|cobb"
        ),
    ),
    (
        DishType("curry"),
        _rx(
            "curry|masala|korma|vindaloo|tikka masala|dal|dhal|daal|"
            "saag|vindalho|rendang|jalfrezi|bhuna|madras|kari|"
            "makhani|butter chicken|paneer"
        ),
    ),
    (
        DishType("stew"),
        _rx(
            "stew|tagine|tajine|casserole|goulash|cholent|ragout|ragu|"
            "cassoulet|braise|braised|pot roast|chili con carne|"
            "chili$|chile$|chilli$|stifado|jjigae|jigae|tibs|wat|wot|fesenjan|ghormeh|gheimeh|khoresh|"
            "chakhokhbili|ostri|tas kebab|moussaka|pastitsio|"
            "caldo|cocido|fabada|feijoada|bourguignon|daube|"
            "ratatouille|shakshuka|menemen|yahni|ghapama|chanakhi|"
            "coq au vin|tavas|guvec|guisado|sancocho|mole"
        ),
    ),
    (
        DishType("pasta"),
        _rx(
            "pasta|spaghetti|penne|fettuccine|linguine|lasagna|lasagne|"
            "gnocchi|rigatoni|carbonara|macaroni|mac and cheese|"
            "tagliatelle|cannelloni|orzo|fusilli|bolognese|pappardelle|"
            "ziti|vermicelli pasta|cacio e pepe|alfredo|manicotti|"
            "agnolotti|cappelletti|bucatini|paccheri|farfalle"
        ),
    ),
    (
        DishType("noodles"),
        _rx(
            "noodle|pad thai|udon|soba|lo mein|chow mein|vermicelli|"
            "pad see ew|ramen|japchae|bun cha|dan dan|yakisoba|mee|"
            "pancit|chapchae|idiyappam|idli noodles|ramen noodle|"
            "rice noodle|glass noodle|chow fun|bihun|kway teow|"
            "chapati noodle"
        ),
    ),
    (DishType("dessert"), _rx("rice pudding|arroz con leche|mango sticky rice|sticky rice mango")),
    (
        DishType("rice_dish"),
        _rx(
            "rice|biryani|pilaf|pilau|polo|risotto|paella|fried rice|"
            "bibimbap|jollof|congee rice|arroz|plov|khichdi|kichari|"
            "tahdig|tah dig|tahchin|dolma|dolmades|onigiri|"
            "pulao|bap|kimbap|gimbap|donburi|chirashi|bowl|"
            "sarma|fideua|loobia|baghali|zereshk|chelow|chelo|"
            "mujaddara|maqluba|kabsa|mansaf|risi|arancini|"
            "gallo pinto|moros|rondon"
        ),
    ),
    (
        DishType("bread"),
        _rx(
            "bread|naan|pita bread|focaccia|baguette|roti|paratha|"
            "chapati|injera|lavash|khachapuri|bun|brioche|"
            "flatbread|ciabatta|toast|bagel|pretzel|puri|bhatura|"
            "kulcha|challah|matzo|matzah|tortilla bread|msemen|"
            "harcha|baghrir|shotis puri|lahmacun|manakish|manakeesh|"
            "pide|simit|sourdough|garlic bread|cornbread|roll|"
            "dosa|uttapam|appam|thepla|bhakri|pogaca|borek|"
            "bourek|boureka|bolani|gozleme|khubz|markook"
        ),
    ),
    (
        DishType("dessert"),
        _rx(
            "cheesecake|ice cream|gelato|sorbet|pudding|brownie|"
            "cookie|tiramisu|baklava|flan|mousse|custard|egg tart|"
            "dessert|cannoli|churro|halva|halwa|kheer|gulab jamun|"
            "jalebi|kulfi|panna cotta|creme brulee|parfait|sundae|"
            "macaron|fudge|candy|mochi|dorayaki|"
            "kunafa|kunafeh|knafeh|basbousa|tres leches|alfajor|"
            "turron|crema catalana|profiterole|eclair|trifle|"
            "cobbler|crumble|semifreddo|affogato|sfenj|loukoumades|"
            "lokma|sutlac|kadayif|helva|lokum|turkish delight|"
            "maamoul|ma'amoul|date ball|donut|doughnut|"
            "cupcake|shortbread|baked alaska|banana split|"
            "gateau|torte|clafoutis|madeleine|financier|"
            "granita|popsicle|smoothie|frozen yogurt"
        ),
    ),
    (
        DishType("breakfast"),
        _rx(
            "breakfast|pancake|waffle|omelet|omelette|french toast|"
            "scramble|scrambled eggs|granola|oatmeal|porridge|"
            "benedict|hash|frittata|quiche|shakshouka|huevos|"
            "eggs|egg|crepe|crepa|muesli|brunch|biscuits and gravy|"
            "gravy|bagel and lox|full english|tortilla de patatas|"
            "tortilla espanola|ful medames|ful|chilaquiles|"
            "migas|congee breakfast|ejjeh|eggah|kuku|khagina|"
            "nargesi|kayagana|cilbir|kaygana"
        ),
    ),
    (
        DishType("seafood"),
        _rx(
            "fish|salmon|tuna|shrimp|prawn|crab|lobster|scallop|"
            "oyster|clam|mussel|squid|calamari|octopus|ceviche|"
            "sashimi|poke|cod|halibut|bass|snapper|trout|sardine|"
            "sushi|anchovy|mackerel|tilapia|catfish|eel|unagi|"
            "seafood|langoustine|crawfish|crayfish|swordfish|"
            "mahi|branzino|dorade|sea bream|monkfish|haddock|"
            "pescado|camaron|mariscos|marisco|gambas|pulpo|"
            "bacalao|caviar|roe|tartare|carpaccio|fugu|ebi|"
            "hamachi|sea urchin|abalone|prawns|"
            "escargot|snail|gefilte|lox|whitefish|carp|"
            "pike|perch|sole|flounder|grouper|shellfish"
        ),
    ),
    (
        DishType("grilled_meat"),
        _rx(
            "kebab|kabob|kebap|steak|ribs|rib|brisket|"
            "kofta|kefta|kafta|souvlaki|satay|yakitori|"
            "tikka|anticucho|churrasco|asado|schnitzel|cutlet|"
            "tenderloin|sirloin|ribeye|filet mignon|wagyu|"
            "pork belly|bulgogi|galbi|kalbi|samgyeopsal|"
            "jerk|rotisserie|doner|döner|iskender|"
            "adana|shish|shashlik|mtsvadi|ojakhuri|"
            "lamb|beef|chicken|duck|pork|turkey|sausage|"
            "meatball|meat|goat|veal|rabbit|quail|"
            "wings|drumstick|thigh|confit|prosciutto|chorizo|"
            "tere siga|kitfo|gored gored|doro|"
            "pollo|carne|cordero|lomo|bistec|barbacoa|"
            "carnitas|al pastor|pastor|tinga|cochinita|"
            "pibil|bacon|ham|salami|jamon"
        ),
    ),
    (
        DishType("appetizer"),
        _rx(
            "appetizer|starter|meze|mezze|mezedes|tapas|tapa|"
            "dip|hummus|houmous|baba ganoush|baba ghanoush|"
            "falafel|fritter|croquette|spring roll|egg roll|"
            "bruschetta|crostini|nachos|platter|"
            "snack|bite|bites|pakora|bhaji|bajji|chaat|"
            "papdi|bhel|sev puri|pani puri|tostada|"
            "guacamole|salsa|queso|ceviche chip|chips|fries|"
            "patatas bravas|bravas|olives|olive|pickle|"
            "pickled|torshi|tzatziki|taramasalata|tarama|"
            "labneh|labne|muhammara|mutabbal|tahini|"
            "pkhali|badrijani|lobiani|"
            "kibbeh|kibbe|kubbeh|sambousek|sambusa|"
            "spanakopita|tiropita|"
            "cheese plate|charcuterie|antipasto|antipasti|"
            "zucchini blossom|tempura|"
            "edamame|karaage|takoyaki|okonomiyaki|"
            "tteokbokki|jeon|pajeon|buchimgaem|"
            "banchan|kimchi|namul|fava|"
            "mashed|puree|pate|terrine|foie gras|"
            "rillette|gougere|vol-au-vent|escargots|"
            "canape|deviled eggs|poutine|jalapeno popper|"
            "onion ring|mozzarella stick|"
            "gyoza appetizer|empanadilla|"
            "croqueta|pincho|pintxo|montadito|"
            "banderilla|boquerones|"
            "pimiento|padron|piquillo|gambas al ajillo"
        ),
    ),
]

_COLD_NAME = _rx(
    "salad|ceviche|gazpacho|chilled|cold|ice cream|gelato|sorbet|sashimi|poke|tartare|"
    "carpaccio|granita|semifreddo|popsicle|slaw|tiramisu|cheesecake|panna cotta|parfait|"
    "sundae|smoothie|shake|crudo|tabbouleh|tabouleh|fattoush|hummus|tzatziki|kulfi|"
    "frozen|iced|raita|vichyssoise|ajo blanco|salmorejo|okroshka|tataki|pudding|mousse|"
    "creme brulee|sushi|nigiri|maki|tzatziki|dip|tarama|taramasalata|labneh|muhammara|"
    "baba ganoush|baba ghanoush|pkhali|antipasto|charcuterie|"
    "cheese plate|tapenade|rillette|pate|terrine|cevicheria|leche de tigre|tiradito|"
    "causa|ensalada|insalata|salade|salata|salat"
)
_COLD_DESC = re.compile(
    r"(?<![a-z])(?:served (?:ice[- ])?cold|chilled|served chilled|frozen|ice[- ]cold|"
    r"cold[- ]served|served over ice|refrigerated)(?![a-z])"
)

_LIGHT_NAME = _rx(
    "soup|salad|ceviche|sashimi|poke|carpaccio|broth|gazpacho|tartare|crudo|slaw|"
    "consomme|tabbouleh|tabouleh|fattoush|pho|tataki|tiradito|nigiri|"
    "light|steamed|cucumber|miso|sorbet|granita|edamame|summer roll|"
    "fresh roll|spring roll|lettuce wrap|lettuce cup|congee|caprese|raita|"
    "tom yum|tom kha|sunomono|namasu|ensalada|insalata|salade|salata"
)
_HEAVY_NAME = _rx(
    "stew|fried|deep-fried|cream|creamy|cheese|lamb|cheesy|braised|ribs|rib|brisket|"
    "gravy|casserole|lasagna|lasagne|cholent|tagine|tajine|goulash|poutine|"
    "carbonara|alfredo|loaded|bacon|sausage|pork belly|mac and cheese|short rib|"
    "oxtail|moussaka|pastitsio|bourguignon|confit|cassoulet|pot roast|ragu|"
    "bolognese|burger|parmesan|parmigiana|melt|schnitzel|biryani|khachapuri|"
    "wellington|tibs|fritter|katsu"
)
_HEAVY_DESC = re.compile(
    r"(?<![a-z])(?:deep[- ]fried|(?<!stir-)(?<!pan-)(?<!stir )(?<!pan )fried|"
    r"slow[- ]cooked|braised|hearty|gravy|stew|stewed|smothered)(?![a-z])"
)

_HEAVY_INGREDIENT = _rx("cheese|cream|lamb|bacon|sausage|mozzarella|parmesan|feta")

# Used only when the name gives no match: weaker form-factor words in the description.
_DESC_TYPE_RULES: list[tuple[DishType, re.Pattern[str]]] = [
    (DishType("soup"), _rx("soup|broth|bisque|chowder")),
    (DishType("salad"), _rx("salad|slaw")),
    (DishType("stew"), _rx("stew|stewed|braised|casserole|tagine")),
    (DishType("curry"), _rx("curry|curried")),
    (DishType("dumplings"), _rx("dumpling|wonton|gyoza|ravioli")),
    (DishType("pasta"), _rx("pasta|spaghetti|penne")),
    (DishType("noodles"), _rx("noodle")),
    (DishType("rice_dish"), _rx("rice|pilaf|risotto|biryani")),
    (DishType("sandwich"), _rx("sandwich|bun|pita|roll")),
    (DishType("wrap"), _rx("wrapped|tortilla|wrap")),
    (DishType("bread"), _rx("bread|dough|flatbread")),
    (DishType("breakfast"), _rx("breakfast|pancake|omelet|omelette|eggs|egg")),
    (DishType("seafood"), _rx("fish|shrimp|salmon|seafood|tuna|squid|crab|lobster|prawn")),
]

_LIGHT_TYPES = {DishType("soup"), DishType("salad")}

# Dessert words that are also common in savory dishes ("fish cakes", "cheese pies", "sweet
# potato"): they only count when nothing savory appears in the name.
_SOFT_DESSERT = _rx("cake|pie|tart|pastry|sweet|chocolate|strawberry|caramel|truffle|shake|honey")
_SAVORY = _rx(
    "fish|crab|shrimp|salmon|tuna|seafood|chicken|lamb|beef|pork|duck|turkey|goat|meat|"
    "sausage|bacon|spinach|cheese|feta|halloumi|potato|veggie|vegetable|tofu|mushroom|"
    "onion|beet|eggplant|zucchini|cauliflower|cabbage|tomato|pepper|lentil|bean|chickpea|"
    "herb|garlic|falafel|bastilla|b'stilla|chili|curry|stew|savory|pumpkin|squash|corn|"
    "kale|lamb|liver|egg|tangine|tagine|tajine|ratatouille|quiche|pot pie|shepherd"
)
_COOK_WORD = _rx(
    "grilled|char-grilled|roast|roasted|bbq|barbecue|skewer|pan-seared|seared|chop|"
    "braised|smoked|tandoori|kebab"
)
_PROTEIN_INGREDIENT = _rx(
    "chicken|beef|lamb|pork|turkey|duck|goat|veal|sausage|steak|meat|ribs|brisket|wagyu"
)
_MEAT_OR_FISH = {DishType("grilled_meat"), DishType("seafood")}

# Side dishes ("served with a side salad") must not decide what the dish is.
_SIDE = re.compile(r"[,;.]?\s*(?:served|accompanied|alongside|garnished|topped)\b.*$")

_SPLIT = re.compile(r"\s+(?:with|in|on|over|y|con|de|du|au|aux|alla|al|a la)\s+|,|\(")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip()


def _first_type(
    text: str,
    rules: list[tuple[DishType, re.Pattern[str]]],
    skip: frozenset[DishType] = frozenset(),
) -> DishType | None:
    for dish_type, rx in rules:
        if dish_type not in skip and rx.search(text):
            return dish_type
    return None


class RuleEnricher:
    def enrich(self, dish: RawDish) -> Enrichment:
        name = _norm(dish.dish_name)
        desc = _norm(dish.description)
        ingredients = _norm(dish.ingredients)

        tags = set(dish.dietary_tags.lower().split("|"))
        plant_based = bool(tags & {"vegetarian", "vegan"})
        skip = frozenset(_MEAT_OR_FISH) if plant_based else frozenset()

        head = _SPLIT.split(name, maxsplit=1)[0]
        dish_type = _first_type(head, _TYPE_RULES, skip) or _first_type(name, _TYPE_RULES, skip)
        # A cooking method alone is not meat: it needs a protein among the ingredients.
        if (
            dish_type is None
            and not plant_based
            and _COOK_WORD.search(name)
            and _PROTEIN_INGREDIENT.search(ingredients)
        ):
            dish_type = DishType("grilled_meat")
        # No flavor_profile fallback: "sweet" is too common on savory dishes (measured).
        if dish_type is None and _SOFT_DESSERT.search(name) and not _SAVORY.search(name):
            dish_type = DishType("dessert")
        if dish_type is None:
            dish_type = _first_type(_SIDE.sub("", desc), _DESC_TYPE_RULES, skip) or DishType(
                "other"
            )

        cold = bool(_COLD_NAME.search(name)) or bool(_COLD_DESC.search(desc))
        temperature = Temperature("cold_dish" if cold else "hot_dish")

        weight: Weight | None = None
        if dish_type == DishType("salad"):
            weight = Weight("light")
        elif dish_type == DishType("dessert"):
            weight = None  # sweet dishes: no ingredient-based heavy/light cue
        elif _HEAVY_NAME.search(name):
            weight = Weight("heavy")
        elif _LIGHT_NAME.search(name) or dish_type in _LIGHT_TYPES:
            weight = Weight("light")
        elif _HEAVY_DESC.search(desc) or _HEAVY_INGREDIENT.search(ingredients):
            weight = Weight("heavy")
        return Enrichment(temperature, weight, dish_type)

    def enrich_many(self, dishes: list[RawDish]) -> dict[int, Enrichment]:
        return {d.dish_id: self.enrich(d) for d in dishes}
