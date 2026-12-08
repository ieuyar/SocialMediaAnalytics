"""Guess the country a post is about from its caption and hashtags.

Looks for country names (in English and the local language), demonyms, and well-known
cities, regions and landmarks. Hashtags are often run together (#amsterdamcity, #bledlake)
or cut short, so inside a hashtag a place counts when the hashtag starts with it.
The country mentioned most wins; on a tie, the one mentioned first. No match: "".

Add your own places to PLACES, or set COUNTRY_KEYWORDS in settings.env, e.g.
    COUNTRY_KEYWORDS=giethoorn:Netherlands, my village:Germany
"""
import re
import unicodedata

PLACES = {
    "Netherlands": "netherlands nederland holland dutch amsterdam amsterdammer iamsterdam rotterdam utrecht "
                   "the hague den haag haarlem leiden delft keukenhof lisse giethoorn zaanse schans zaanseschans "
                   "kinderdijk maastricht groningen eindhoven gouda alkmaar volendam marken edam texel "
                   "museumplein jordaan rijksmuseum noordoostpolder flevoland zeeland friesland diemen "
                   "prinsengracht keizersgracht herengracht spiegelgracht bloemgracht reguliersgracht leidsegracht "
                   "brouwersgracht egelantiersgracht westerkerk damrak magere brug vondelpark rembrandtplein "
                   "zuiderkerk oudekerk begijnhof amstel red light district wallen lomanstraat hetbruggetje "
                   "almere zaandam zaanstad amstelveen haarlemmermeer muiderslot naarden",
    "Belgium": "belgium belgie belgique belgian brussels bruxelles brussel bruges brugge ghent gent antwerp antwerpen "
               "leuven dinant",
    "Germany": "germany deutschland german cologne koln berlin munich munchen hamburg frankfurt dresden heidelberg "
               "neuschwanstein bavaria bayern rothenburg dusseldorf nuremberg nurnberg black forest schwarzwald",
    "France": "france french paris parisian eiffel louvre montmartre alsace colmar strasbourg riquewihr "
              "eguisheim provence lyon nice marseille normandy normandie mont saint michel bordeaux annecy "
              "chamonix versailles cote d azur",
    "Luxembourg": "luxembourg",
    "Switzerland": "switzerland swiss schweiz suisse zurich geneva geneve lucerne luzern interlaken zermatt "
                   "lauterbrunnen grindelwald bern matterhorn",
    "Austria": "austria osterreich austrian vienna wien salzburg hallstatt innsbruck",
    "Italy": "italy italia italian rome roma venice venezia florence firenze milan milano tuscany toscana "
             "amalfi positano dolomites dolomiti cinque terre como naples napoli sicily sicilia pisa verona",
    "Spain": "spain espana spanish madrid barcelona seville sevilla valencia granada ibiza eivissa formentera mallorca "
             "majorca tenerife canary malaga andalusia",
    "Portugal": "portugal portuguese lisbon lisboa porto sintra madeira algarve azores",
    "United Kingdom": "uk united kingdom england english britain british london scotland scottish edinburgh "
                      "wales cornwall bath oxford cambridge cotswolds big ben",
    "Ireland": "ireland irish dublin galway cliffs of moher",
    "Denmark": "denmark danmark danish copenhagen kobenhavn nyhavn",
    "Sweden": "sweden sverige swedish stockholm gothenburg",
    "Norway": "norway norge norwegian oslo bergen lofoten tromso fjord",
    "Finland": "finland suomi finnish helsinki lapland",
    "Iceland": "iceland icelandic reykjavik",
    "Poland": "poland polska polish krakow cracow warsaw warszawa gdansk",
    "Czechia": "czechia czech republic prague praha cesky krumlov",
    "Hungary": "hungary magyarorszag hungarian budapest",
    "Slovenia": "slovenia slovenija slovenian bled ljubljana bohinj piran",
    "Croatia": "croatia hrvatska croatian zagreb dubrovnik split plitvice hvar rovinj",
    "Greece": "greece hellas greek athens santorini mykonos crete meteora",
    "Turkey": "turkey turkiye turkish kefken istanbul bosphorus bogazici kizkulesi galata cappadocia kapadokya "
              "antalya izmir ankara bodrum pamukkale fethiye kas trabzon",
    "Georgia": "tbilisi batumi kazbegi",
    "Russia": "russia rossiya russian kazan kul sharif moscow saint petersburg saintpetersburg st petersburg",
    "United States": "usa united states america american new york nyc manhattan brooklyn los angeles "
                     "san francisco chicago miami las vegas california hawaii",
    "Canada": "canada canadian toronto vancouver montreal banff",
    "Japan": "japan japanese tokyo kyoto osaka mount fuji",
    "United Arab Emirates": "uae dubai abu dhabi",
    "Morocco": "morocco moroccan marrakech marrakesh chefchaouen fes",
    "Egypt": "egypt egyptian cairo giza",
    "Thailand": "thailand thai bangkok phuket chiang mai",
    "Indonesia": "indonesia bali",
}
# Too short or too common to trust inside a run-together hashtag; still matched as whole words.
WORD_ONLY = {"uk", "usa", "uae", "kas", "bath", "nice", "split", "fes", "bern", "como", "bled",
             "english", "american", "french", "german", "dutch", "greek", "irish", "thai", "swiss", "turkish"}


def _norm(text):
    # Letters lose their accents (Köln -> koln); everything else (dashes, emoji, apostrophes) becomes a space,
    # so "Paradise—Netherlands" stays two words.
    text = "".join(c if unicodedata.category(c)[0] in "LNM" or c in "#@_" else " " for c in text or "")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


# Flag emojis are two "regional indicator" letters spelling the country code: 🇳🇱 = NL.
FLAGS = {"NL": "Netherlands", "BE": "Belgium", "DE": "Germany", "FR": "France", "LU": "Luxembourg",
         "CH": "Switzerland", "AT": "Austria", "IT": "Italy", "ES": "Spain", "PT": "Portugal",
         "GB": "United Kingdom", "IE": "Ireland", "DK": "Denmark", "SE": "Sweden", "NO": "Norway",
         "FI": "Finland", "IS": "Iceland", "PL": "Poland", "CZ": "Czechia", "HU": "Hungary", "SI": "Slovenia",
         "HR": "Croatia", "GR": "Greece", "TR": "Turkey", "RU": "Russia", "US": "United States", "CA": "Canada",
         "JP": "Japan", "GE": "Georgia", "AE": "United Arab Emirates", "MA": "Morocco", "EG": "Egypt", "TH": "Thailand",
         "ID": "Indonesia"}


def _flags(text):
    codes = [chr(ord(c) - 0x1F1E6 + 65) for c in text or "" if 0x1F1E6 <= ord(c) <= 0x1F1FF]
    return [FLAGS.get(codes[i] + codes[i + 1]) for i in range(0, len(codes) - 1, 2)]


def _build(extra=None):
    phrases = []
    for country, words in PLACES.items():
        # Multi-word places are listed with spaces; split on two spaces is not needed:
        # every name is either a single token or a known multi-word phrase below.
        for p in _phrases(words):
            phrases.append((p, country))
    for p, country in (extra or []):
        phrases.append((_norm(p), country))
    # Longest first, so "new york" wins over "york" and "saint petersburg" over "saint".
    return sorted(set(phrases), key=lambda x: -len(x[0]))


MULTI = ["red light district", "the hague", "den haag", "zaanse schans", "black forest", "mont saint michel", "cote d azur",
         "cinque terre", "canary", "united kingdom", "big ben", "cliffs of moher", "czech republic",
         "cesky krumlov", "magere brug", "kul sharif", "saint petersburg", "st petersburg", "united states", "new york", "los angeles",
         "san francisco", "las vegas", "mount fuji", "abu dhabi", "chiang mai"]


def _phrases(words):
    out, rest = [], " " + words + " "
    for m in MULTI:
        if " " + m + " " in rest:
            out.append(m)
            rest = rest.replace(" " + m + " ", " ")
    return out + rest.split()


_PHRASES = _build()


def configure(keywords):
    """Add places from settings, e.g. 'giethoorn:Netherlands, my village:Germany'."""
    global _PHRASES
    extra = []
    for part in (keywords or "").split(","):
        if ":" in part:
            place, country = part.split(":", 1)
            if place.strip() and country.strip():
                extra.append((place.strip(), country.strip()))
    _PHRASES = _build(extra)


def country_of(text):
    t = _norm(text)
    if not t.strip():
        return ""
    hits = {}  # country -> [count, first position]

    def hit(country, pos):
        h = hits.setdefault(country, [0, pos])
        h[0] += 1
        h[1] = min(h[1], pos)

    for country in _flags(text):
        if country:
            hit(country, -1)

    # Hashtags first: #amsterdamcity counts for Amsterdam, #netherla for the Netherlands.
    for m in re.finditer(r"[#@](\w+)", t):
        tag = m.group(1).replace("_", "")
        for phrase, country in _PHRASES:
            flat = phrase.replace(" ", "")
            if tag == flat or (phrase not in WORD_ONLY and len(flat) >= 5 and tag.startswith(flat)) \
                    or (phrase not in WORD_ONLY and len(flat) >= 7 and flat in tag) \
                    or (len(tag) >= 6 and flat.startswith(tag) and len(flat) >= 8 and phrase not in WORD_ONLY):
                hit(country, m.start())
                break
    # Plain words in the caption, with the hashtags taken out so they aren't counted twice.
    plain = " " + re.sub(r"[#@]\w+", " ", re.sub(r"[^\w#@]+", " ", t)) + " "
    for phrase, country in _PHRASES:
        i = plain.find(" " + phrase + " ")
        while i != -1:
            hit(country, i)
            plain = plain[:i] + " " * (len(phrase) + 1) + plain[i + len(phrase) + 1:]
            i = plain.find(" " + phrase + " ")
    if not hits:
        return ""
    return sorted(hits.items(), key=lambda kv: (-kv[1][0], kv[1][1]))[0][0]


if __name__ == "__main__":
    for s in ["Heaven—Tulip fields of the Netherlands 🌷🇳🇱 #tulips #keukenhof", "#amsterdamcity #amste #fyp",
              "Kız Kulesi at sunrise #istanbul #bosphorus #turkiye", "Christmas in Colmar #alsace #france",
              "Lake Bled in autumn #bledlake #slovenia", "Cologne cathedral #köln #christmasmarket",
              "Sunset vibes #sunset #nature", "Saint Petersburg nights #saintpetersburg", "#netherla #tulipfields"]:
        print(repr(country_of(s)), "<-", s)
