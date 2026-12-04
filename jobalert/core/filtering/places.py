"""
Offline place names for the location rule (FR5): US states, major US cities, and countries.

Kept as plain data so it can be extended without code changes elsewhere.
"""

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia", "PR": "Puerto Rico",
}

# Major US cities (and common short names) -> state code. Used when a location has no state.
US_CITIES = {
    "new york": "NY", "new york city": "NY", "nyc": "NY", "san francisco bay area": "CA", "bay area": "CA", "manhattan": "NY", "brooklyn": "NY", "san francisco": "CA", "sf": "CA",
    "los angeles": "CA", "la": "CA", "san jose": "CA", "san diego": "CA", "palo alto": "CA",
    "mountain view": "CA", "menlo park": "CA", "sunnyvale": "CA", "cupertino": "CA", "santa clara": "CA",
    "redwood city": "CA", "oakland": "CA", "berkeley": "CA", "irvine": "CA", "santa monica": "CA",
    "culver city": "CA", "pasadena": "CA", "san mateo": "CA", "foster city": "CA", "south san francisco": "CA",
    "sacramento": "CA", "emeryville": "CA", "burbank": "CA", "playa vista": "CA", "el segundo": "CA",
    "seattle": "WA", "bellevue": "WA", "redmond": "WA", "kirkland": "WA", "tacoma": "WA",
    "austin": "TX", "dallas": "TX", "houston": "TX", "san antonio": "TX", "plano": "TX", "irving": "TX",
    "fort worth": "TX", "frisco": "TX", "boston": "MA", "cambridge": "MA", "waltham": "MA", "burlington": "MA",
    "chicago": "IL", "evanston": "IL", "denver": "CO", "boulder": "CO", "atlanta": "GA", "alpharetta": "GA",
    "miami": "FL", "orlando": "FL", "tampa": "FL", "jacksonville": "FL", "fort lauderdale": "FL",
    "washington": "DC", "washington dc": "DC", "washington d.c.": "DC", "arlington": "VA", "reston": "VA",
    "mclean": "VA", "herndon": "VA", "richmond": "VA", "baltimore": "MD", "bethesda": "MD",
    "philadelphia": "PA", "pittsburgh": "PA", "phoenix": "AZ", "scottsdale": "AZ", "tempe": "AZ",
    "portland": "OR", "salt lake city": "UT", "lehi": "UT", "provo": "UT", "minneapolis": "MN",
    "st. paul": "MN", "detroit": "MI", "ann arbor": "MI", "columbus": "OH", "cleveland": "OH",
    "cincinnati": "OH", "nashville": "TN", "charlotte": "NC", "raleigh": "NC", "durham": "NC",
    "research triangle park": "NC", "las vegas": "NV", "kansas city": "MO", "st. louis": "MO",
    "indianapolis": "IN", "milwaukee": "WI", "madison": "WI", "new orleans": "LA", "honolulu": "HI",
    "jersey city": "NJ", "hoboken": "NJ", "newark": "NJ", "princeton": "NJ", "stamford": "CT",
    "hartford": "CT", "providence": "RI", "omaha": "NE", "boise": "ID", "albuquerque": "NM",
    "louisville": "KY", "birmingham": "AL", "oklahoma city": "OK", "anchorage": "AK", "des moines": "IA",
    "little rock": "AR", "charleston": "SC", "greenville": "SC", "memphis": "TN", "san juan": "PR",
}

# Countries other than the US (lower case), plus common short forms.
COUNTRIES = {
    "afghanistan", "albania", "algeria", "argentina", "armenia", "australia", "austria", "azerbaijan", "bahrain",
    "bangladesh", "belarus", "belgium", "bolivia", "bosnia", "brazil", "bulgaria", "cambodia", "cameroon",
    "canada", "chile", "china", "colombia", "costa rica", "croatia", "cyprus", "czech republic", "czechia",
    "denmark", "dominican republic", "ecuador", "egypt", "el salvador", "estonia", "ethiopia", "finland",
    "france", "georgia (country)", "germany", "ghana", "greece", "guatemala", "honduras", "hong kong",
    "hungary", "iceland", "india", "indonesia", "iran", "iraq", "ireland", "israel", "italy", "jamaica",
    "japan", "jordan", "kazakhstan", "kenya", "korea", "south korea", "kuwait", "latvia", "lebanon",
    "lithuania", "luxembourg", "macau", "malaysia", "malta", "mexico", "moldova", "mongolia", "morocco",
    "nepal", "netherlands", "the netherlands", "new zealand", "nicaragua", "nigeria", "north macedonia",
    "norway", "oman", "pakistan", "panama", "paraguay", "peru", "philippines", "poland", "portugal", "qatar",
    "romania", "russia", "rwanda", "saudi arabia", "senegal", "serbia", "singapore", "slovakia", "slovenia",
    "south africa", "spain", "sri lanka", "sweden", "switzerland", "taiwan", "tanzania", "thailand", "tunisia",
    "turkey", "türkiye", "uganda", "ukraine", "united arab emirates", "uae", "united kingdom", "uk",
    "england", "scotland", "wales", "northern ireland", "great britain", "uruguay", "uzbekistan", "venezuela",
    "vietnam", "zambia", "zimbabwe", "emea", "apac", "latam", "europe", "asia",
}

# Big non-US cities that often appear without a country.
FOREIGN_CITIES = {
    "abu dhabi", "mohali", "warszawa", "xiamen", "london", "toronto", "vancouver", "montreal", "ottawa", "calgary", "waterloo", "dublin", "berlin",
    "munich", "hamburg", "paris", "amsterdam", "madrid", "barcelona", "lisbon", "milan", "rome", "zurich",
    "geneva", "stockholm", "copenhagen", "oslo", "helsinki", "warsaw", "krakow", "prague", "vienna",
    "budapest", "bucharest", "athens", "tel aviv", "bangalore", "bengaluru", "hyderabad", "pune", "chennai",
    "mumbai", "new delhi", "delhi", "gurgaon", "gurugram", "noida", "singapore", "tokyo", "seoul",
    "shanghai", "beijing", "shenzhen", "hong kong", "taipei", "sydney", "melbourne", "auckland",
    "sao paulo", "são paulo", "mexico city", "guadalajara", "bogota", "bogotá", "buenos aires", "santiago",
    "lima", "manila", "jakarta", "kuala lumpur", "bangkok", "ho chi minh city", "hanoi", "dubai", "riyadh",
    "cairo", "lagos", "nairobi", "cape town", "johannesburg", "kyiv", "belgrade", "sofia", "riga", "vilnius",
    "tallinn", "edinburgh", "manchester", "cambridge, uk", "oxford", "belfast", "cork", "galway",
}

US_WORDS = {"united states", "united states of america", "usa", "u.s.", "u.s.a.", "us", "america"}

# Three-letter country codes some boards use ("Pune, IND"). USA is handled as a US word.
COUNTRY_CODES = {"ind", "can", "gbr", "deu", "fra", "esp", "ita", "nld", "irl", "pol", "prt", "rou", "che", "swe", "dnk",
                 "nor", "fin", "aut", "bel", "cze", "hun", "isr", "are", "sau", "tur", "egy", "zaf", "nga", "ken", "chn",
                 "hkg", "twn", "jpn", "kor", "sgp", "mys", "idn", "tha", "vnm", "phl", "aus", "nzl", "mex", "bra", "arg",
                 "chl", "col", "per", "cri"}
