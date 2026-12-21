"""Synthetic global travel catalog with deterministic pricing and fallback estimation.

All routes, airlines, hotel names, seasonal multipliers, and activity listings are
100% synthetic for reproducible testing and evaluation with zero external API keys.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import date

HOTEL_TAX_RATE = 0.14  # 14% synthetic occupancy + city tax
MAX_GUESTS_PER_ROOM = 2


@dataclass(frozen=True)
class HubCoords:
    code: str
    city: str
    region: str
    lat: float
    lon: float


@dataclass(frozen=True)
class SyntheticHotelSpec:
    suffix_id: str
    name: str
    neighborhood: str
    tier: str  # "budget" | "standard" | "luxury"
    stars: int
    base_nightly_usd: float
    amenities: tuple[str, ...]


@dataclass(frozen=True)
class SyntheticActivitySpec:
    suffix_id: str
    title: str
    category: str
    duration_hours: float
    per_person_usd: float
    highlights: str


@dataclass(frozen=True)
class DestinationProfile:
    slug: str
    city: str
    country: str
    airport_code: str
    region: str
    lat: float
    lon: float
    daily_meals_transit_usd: dict[str, float]  # tier -> per-person daily USD
    peak_months: tuple[int, ...]
    off_peak_months: tuple[int, ...]
    seasonal_notes: dict[int, str]
    weather_summary: dict[str, str]  # season_label -> weather note
    hotels: tuple[SyntheticHotelSpec, ...]
    activities: tuple[SyntheticActivitySpec, ...]


ORIGIN_HUBS: dict[str, HubCoords] = {
    "sfo": HubCoords("SFO", "San Francisco", "north_america_west", 37.6213, -122.3790),
    "san francisco": HubCoords("SFO", "San Francisco", "north_america_west", 37.6213, -122.3790),
    "lax": HubCoords("LAX", "Los Angeles", "north_america_west", 33.9416, -118.4085),
    "los angeles": HubCoords("LAX", "Los Angeles", "north_america_west", 33.9416, -118.4085),
    "sea": HubCoords("SEA", "Seattle", "north_america_west", 47.4502, -122.3088),
    "seattle": HubCoords("SEA", "Seattle", "north_america_west", 47.4502, -122.3088),
    "san diego": HubCoords("SAN", "San Diego", "north_america_west", 32.7338, -117.1933),
    "san": HubCoords("SAN", "San Diego", "north_america_west", 32.7338, -117.1933),
    "jfk": HubCoords("JFK", "New York", "north_america_east", 40.6413, -73.7781),
    "nyc": HubCoords("JFK", "New York", "north_america_east", 40.6413, -73.7781),
    "new york": HubCoords("JFK", "New York", "north_america_east", 40.6413, -73.7781),
    "bos": HubCoords("BOS", "Boston", "north_america_east", 42.3656, -71.0096),
    "boston": HubCoords("BOS", "Boston", "north_america_east", 42.3656, -71.0096),
    "ord": HubCoords("ORD", "Chicago", "north_america_central", 41.9742, -87.9073),
    "chicago": HubCoords("ORD", "Chicago", "north_america_central", 41.9742, -87.9073),
    "dfw": HubCoords("DFW", "Dallas", "north_america_central", 32.8998, -97.0403),
    "dallas": HubCoords("DFW", "Dallas", "north_america_central", 32.8998, -97.0403),
    "mia": HubCoords("MIA", "Miami", "north_america_east", 25.7959, -80.2870),
    "miami": HubCoords("MIA", "Miami", "north_america_east", 25.7959, -80.2870),
    "lhr": HubCoords("LHR", "London", "europe", 51.4700, -0.4543),
    "london": HubCoords("LHR", "London", "europe", 51.4700, -0.4543),
    "cdg": HubCoords("CDG", "Paris", "europe", 49.0097, 2.5479),
    "paris": HubCoords("CDG", "Paris", "europe", 49.0097, 2.5479),
    "nrt": HubCoords("NRT", "Tokyo", "asia", 35.7720, 140.3929),
    "tokyo": HubCoords("NRT", "Tokyo", "asia", 35.7720, 140.3929),
}


DESTINATIONS: dict[str, DestinationProfile] = {
    "lisbon": DestinationProfile(
        slug="lisbon",
        city="Lisbon",
        country="Portugal",
        airport_code="LIS",
        region="europe",
        lat=38.7742,
        lon=-9.1342,
        daily_meals_transit_usd={"budget": 42.0, "standard": 75.0, "luxury": 155.0},
        peak_months=(6, 7, 8, 9),
        off_peak_months=(1, 2, 11),
        seasonal_notes={
            7: "Warm Atlantic summer; book tram and palace tickets early.",
            8: "Peak European holiday month with elevated coastal hotel demand.",
        },
        weather_summary={
            "peak": "Sunny and warm (24-29C), cool coastal evenings.",
            "shoulder": "Mild spring/autumn sunshine (18-23C), ideal walking weather.",
            "off_peak": "Crisp mild winter (11-16C) with occasional Atlantic rain.",
        },
        hotels=(
            SyntheticHotelSpec("lis-b1", "Alfama Courtyard Hostel & Suites", "Alfama", "budget", 2, 95.0, ("Wi-Fi", "Breakfast nook", "Metro 4 min")),
            SyntheticHotelSpec("lis-s1", "Baixa Tile Boutique Hotel", "Baixa-Chiado", "standard", 4, 175.0, ("Rooftop terrace", "Breakfast included", "River view")),
            SyntheticHotelSpec("lis-s2", "Avenida Liberdade Urban Inn", "Avenida", "standard", 3, 148.0, ("Fitness studio", "Cafe bar", "Central metro")),
            SyntheticHotelSpec("lis-l1", "Tagus Palace Grand Hotel", "Principe Real", "luxury", 5, 360.0, ("Infinity pool", "Spa", "Fine dining", "Concierge")),
        ),
        activities=(
            SyntheticActivitySpec("lis-a1", "Alfama & Miradouros Walking Walk", "culture", 3.0, 0.0, "Self-guided historic hilltop viewpoints and tiled alleys"),
            SyntheticActivitySpec("lis-a2", "Belem Tower & Jeronimos Monastery Pass", "culture", 3.5, 28.0, "Maritime age monuments plus pastel de nata stop"),
            SyntheticActivitySpec("lis-a3", "Time Out Market & Tasca Tasting Tour", "food", 3.0, 62.0, "Guided petiscos, seafood, and local pastry tastings"),
            SyntheticActivitySpec("lis-a4", "Sintra Palaces & Cabo da Roca Day Excursion", "nature", 7.0, 85.0, "Fairy-tale hilltop palaces and westernmost Atlantic cliffs"),
            SyntheticActivitySpec("lis-a5", "Tagus Sunset Sailboat Cruise", "relaxation", 2.0, 48.0, "Golden-hour river cruise past 25 de Abril Bridge"),
            SyntheticActivitySpec("lis-a6", "Intimate Fado Evening in Bairro Alto", "nightlife", 2.5, 55.0, "Traditional acoustic Fado performance with dinner"),
        ),
    ),
    "tokyo": DestinationProfile(
        slug="tokyo",
        city="Tokyo",
        country="Japan",
        airport_code="NRT",
        region="asia",
        lat=35.6762,
        lon=139.6503,
        daily_meals_transit_usd={"budget": 48.0, "standard": 85.0, "luxury": 190.0},
        peak_months=(3, 4, 10, 11),
        off_peak_months=(1, 2, 6),
        seasonal_notes={
            3: "Cherry blossom season drives high hotel occupancy.",
            4: "Peak sakura and Golden Week lead-up; reserve early.",
            6: "Early summer rainy season (tsuyu); pack a compact umbrella.",
            8: "Hot and humid mid-summer conditions (31-35C).",
        },
        weather_summary={
            "peak": "Crisp, clear skies (15-22C) with blossoms or autumn foliage.",
            "shoulder": "Pleasant temperate weather (18-26C).",
            "off_peak": "Dry sunny winter (5-12C) or June early-summer showers.",
        },
        hotels=(
            SyntheticHotelSpec("tyo-b1", "Asakusa Lantern Business Inn", "Asakusa", "budget", 2, 105.0, ("Compact twin", "Coin laundry", "Subway 2 min")),
            SyntheticHotelSpec("tyo-s1", "Shinjuku Skyline Century Hotel", "Shinjuku", "standard", 4, 195.0, ("City views", "JR station access", "Breakfast buffet")),
            SyntheticHotelSpec("tyo-s2", "Ginza Courtyard Stay", "Ginza", "standard", 3, 165.0, ("Quiet rooms", "Espresso lounge", "Walkable dining")),
            SyntheticHotelSpec("tyo-l1", "Aoyama Sanctuary Tower", "Minato", "luxury", 5, 440.0, ("Onsen spa", "Skyline bar", "Tea salon", "Concierge")),
        ),
        activities=(
            SyntheticActivitySpec("tyo-a1", "Meiji Shrine, Harajuku & Shibuya Crossing Walk", "culture", 3.5, 0.0, "Iconic forested shrine and neon district walk"),
            SyntheticActivitySpec("tyo-a2", "Tsukiji Outer Market Morning Street Food Tour", "food", 3.0, 68.0, "Tamagoyaki, fresh sashimi skewers, and matcha tasting"),
            SyntheticActivitySpec("tyo-a3", "Digital Art Immersive Museum & Odaiba Bay", "culture", 3.5, 38.0, "Interactive projection rooms and waterfront promenade"),
            SyntheticActivitySpec("tyo-a4", "Kamakura Great Buddha & Coastal Enoden Day Trip", "nature", 6.5, 52.0, "Zen temples, bamboo grove, and seaside tram"),
            SyntheticActivitySpec("tyo-a5", "Izakaya Alleyway Evening Hop in Yurakucho", "nightlife", 2.5, 64.0, "Yakitori and craft beverages under the brick railway arches"),
            SyntheticActivitySpec("tyo-a6", "Ueno Park Museums & Yanaka Old Town Stroll", "family", 4.0, 18.0, "National museum admission and preserved Edo-era neighborhood"),
        ),
    ),
    "paris": DestinationProfile(
        slug="paris",
        city="Paris",
        country="France",
        airport_code="CDG",
        region="europe",
        lat=48.8566,
        lon=2.3522,
        daily_meals_transit_usd={"budget": 55.0, "standard": 95.0, "luxury": 210.0},
        peak_months=(5, 6, 7, 8, 9),
        off_peak_months=(1, 2, 11),
        seasonal_notes={
            7: "Peak summer museum crowds and higher airfares.",
            8: "Many neighborhood bakeries take mid-August holidays.",
        },
        weather_summary={
            "peak": "Long daylight evenings and warm temperatures (21-27C).",
            "shoulder": "Classic cafe weather (14-20C) with light showers.",
            "off_peak": "Cool museum season (4-10C) with shorter queues.",
        },
        hotels=(
            SyntheticHotelSpec("par-b1", "Canal Saint-Martin Pocket Hotel", "10th Arr.", "budget", 2, 130.0, ("Metro access", "Bakery breakfast", "Courtyard")),
            SyntheticHotelSpec("par-s1", "Saint-Germain Left Bank Boutique", "6th Arr.", "standard", 4, 245.0, ("Classic balconies", "Lounge", "Walk to Seine")),
            SyntheticHotelSpec("par-s2", "Marais Artisans Hotel", "Le Marais", "standard", 3, 205.0, ("Historic courtyard", "Continental breakfast")),
            SyntheticHotelSpec("par-l1", "Vendome Maison Imperiale", "1st Arr.", "luxury", 5, 520.0, ("Spa", "Michelin bistro", "Tuileries view")),
        ),
        activities=(
            SyntheticActivitySpec("par-a1", "Seine Riverbanks, Ile de la Cite & Montmartre Walk", "culture", 3.5, 0.0, "Iconic bridges, bookstalls, and hilltop basilica views"),
            SyntheticActivitySpec("par-a2", "Louvre & Musee d'Orsay Timed Entry Highlights", "culture", 4.0, 44.0, "Masterpieces and Impressionist gallery pass"),
            SyntheticActivitySpec("par-a3", "Le Marais Boulangerie, Fromagerie & Wine Walk", "food", 3.0, 78.0, "Artisan croissants, aged cheeses, and bistro pairing"),
            SyntheticActivitySpec("par-a4", "Versailles Palace & Gardens Day Excursion", "culture", 6.0, 65.0, "Hall of Mirrors and landscaped royal parklands"),
            SyntheticActivitySpec("par-a5", "Illuminated Evening Seine River Cruise", "relaxation", 1.5, 24.0, "Sparkling Eiffel Tower views from an open-top boat"),
            SyntheticActivitySpec("par-a6", "Luxembourg Gardens & Latin Quarter Jazz Club", "nightlife", 3.0, 42.0, "Afternoon park stroll followed by live cellar jazz"),
        ),
    ),
    "mexico city": DestinationProfile(
        slug="mexico-city",
        city="Mexico City",
        country="Mexico",
        airport_code="MEX",
        region="latin_america",
        lat=19.4326,
        lon=-99.1332,
        daily_meals_transit_usd={"budget": 30.0, "standard": 58.0, "luxury": 135.0},
        peak_months=(3, 4, 10, 11, 12),
        off_peak_months=(6, 7, 8, 9),
        seasonal_notes={
            7: "Summer afternoon rain showers (mornings remain sunny and clear).",
            10: "Dia de los Muertos parades create festive peak hotel demand.",
        },
        weather_summary={
            "peak": "Spring-like highland sunshine (21-26C) and dry skies.",
            "shoulder": "Mild days (20-25C) and crisp evenings.",
            "off_peak": "Lush green parks with brief late-afternoon showers (19-23C).",
        },
        hotels=(
            SyntheticHotelSpec("mex-b1", "Centro Historico Casa Posada", "Centro", "budget", 2, 68.0, ("Rooftop patio", "Wi-Fi", "Zocalo 5 min")),
            SyntheticHotelSpec("mex-s1", "Roma Norte Jacaranda Boutique", "Roma Norte", "standard", 4, 138.0, ("Garden courtyard", "Artisan breakfast", "Bikes")),
            SyntheticHotelSpec("mex-s2", "Condesa Parque Suites", "Condesa", "standard", 3, 115.0, ("Tree-lined avenue", "Kitchenette", "Cafe")),
            SyntheticHotelSpec("mex-l1", "Polanco Reforma Grand Residence", "Polanco", "luxury", 5, 295.0, ("Spa", "Mezcal library", "Chauffeur service")),
        ),
        activities=(
            SyntheticActivitySpec("mex-a1", "Zocalo, Palacio Bellas Artes & Parque Mexico Walk", "culture", 3.5, 0.0, "Murals, Art Deco architecture, and leafy plazas"),
            SyntheticActivitySpec("mex-a2", "National Museum of Anthropology & Chapultepec Castle", "culture", 4.0, 22.0, "World-renowned Aztec/Maya halls and hilltop castle"),
            SyntheticActivitySpec("mex-a3", "Roma & Mercado Jamaica Taco and Street Food Safari", "food", 3.5, 54.0, "Al pastor, flower market carnitas, and churros"),
            SyntheticActivitySpec("mex-a4", "Teotihuacan Pyramids Early-Morning Excursion", "culture", 6.0, 62.0, "Sun & Moon avenues before midday crowds"),
            SyntheticActivitySpec("mex-a5", "Coyoacan Artisan Market & Frida Kahlo Neighborhood", "culture", 3.5, 32.0, "Cobblestone plazas, tostadas, and historic courtyard"),
            SyntheticActivitySpec("mex-a6", "Xochimilco Floating Gardens Gondola Afternoon", "relaxation", 3.5, 40.0, "Colorful trajinera canal boat with mariachi music"),
        ),
    ),
    "cancun": DestinationProfile(
        slug="cancun",
        city="Cancun",
        country="Mexico",
        airport_code="CUN",
        region="latin_america",
        lat=21.1619,
        lon=-86.8515,
        daily_meals_transit_usd={"budget": 36.0, "standard": 68.0, "luxury": 150.0},
        peak_months=(1, 2, 3, 12),
        off_peak_months=(8, 9, 10),
        seasonal_notes={
            3: "Spring break peak pricing along Hotel Zone beaches.",
            9: "Atlantic tropical storm/hurricane watch season; flexible tickets advised.",
            10: "Late wet season with lower resort rates and potential tropical rain.",
        },
        weather_summary={
            "peak": "Dry Caribbean breeze and turquoise water (26-29C).",
            "shoulder": "Warm tropical beach weather (28-31C).",
            "off_peak": "Humid late-summer warmth with tropical showers.",
        },
        hotels=(
            SyntheticHotelSpec("cun-b1", "Laguna Breeze Downtown Inn", "Centro Cancun", "budget", 2, 78.0, ("Pool", "Beach shuttle", "Breakfast")),
            SyntheticHotelSpec("cun-s1", "Playa Delfines Oceanfront Resort", "Hotel Zone", "standard", 4, 175.0, ("Beachfront", "2 pools", "Snorkel gear")),
            SyntheticHotelSpec("cun-l1", "Nizuc Coral Sanctuary Spa Resort", "Punta Nizuc", "luxury", 5, 390.0, ("Private cove", "Hydrotherapy spa", "Ocean suites")),
        ),
        activities=(
            SyntheticActivitySpec("cun-a1", "Playa Delfines & El Rey Mayan Ruins Coastal Morning", "relaxation", 3.0, 8.0, "Public white-sand beach and breezy coastal ruins"),
            SyntheticActivitySpec("cun-a2", "Isla Mujeres Catamaran & Reef Snorkel", "nature", 5.5, 69.0, "Coral reef snorkel and golf-cart island exploration"),
            SyntheticActivitySpec("cun-a3", "Chichen Itza & Sacred Cenote Swim Day Trip", "culture", 8.0, 92.0, "Wonder of the World pyramid and limestone cenote swim"),
            SyntheticActivitySpec("cun-a4", "Yucatecan Cochinita & Marquesita Evening Food Tour", "food", 3.0, 49.0, "Parque las Palapas street food and regional specialties"),
            SyntheticActivitySpec("cun-a5", "Rio Secreto Underground Crystal Caverns", "family", 4.0, 75.0, "Guided wade through stalactite cenote caves"),
        ),
    ),
    "honolulu": DestinationProfile(
        slug="honolulu",
        city="Honolulu",
        country="United States",
        airport_code="HNL",
        region="pacific",
        lat=21.3069,
        lon=-157.8583,
        daily_meals_transit_usd={"budget": 52.0, "standard": 92.0, "luxury": 195.0},
        peak_months=(6, 7, 8, 12, 1),
        off_peak_months=(4, 5, 9, 10),
        seasonal_notes={
            12: "Holiday surf and winter getaway peak pricing across Oahu.",
        },
        weather_summary={
            "peak": "Sunny trade-wind beach days (27-30C).",
            "shoulder": "Warm ocean water and gentle trade winds (26-29C).",
            "off_peak": "Pleasant island warmth with brief passing mauka showers.",
        },
        hotels=(
            SyntheticHotelSpec("hnl-b1", "Waikiki Surfboard Hostel & Studios", "Waikiki", "budget", 2, 145.0, ("2 blocks to beach", "Kitchenette", "Board lockers")),
            SyntheticHotelSpec("hnl-s1", "Kaimana Palms Ocean View Hotel", "Diamond Head", "standard", 4, 255.0, ("Lanai balcony", "Pool deck", "Beach chairs")),
            SyntheticHotelSpec("hnl-l1", "Kahala Lagoon Resort & Spa", "Kahala", "luxury", 5, 510.0, ("Secluded beach", "Luau lawn", "Oceanfront spa")),
        ),
        activities=(
            SyntheticActivitySpec("hnl-a1", "Diamond Head Crater Sunrise Hike", "nature", 2.5, 5.0, "Panoramic summit views over Waikiki coastline"),
            SyntheticActivitySpec("hnl-a2", "Waikiki Beginner Longboard Surf Lesson", "nature", 2.0, 79.0, "Gentle rolling waves with local surf instructor"),
            SyntheticActivitySpec("hnl-a3", "Hanauma Bay Reef Snorkel Preserve", "nature", 3.5, 25.0, "Protected volcanic marine bay teeming with reef fish"),
            SyntheticActivitySpec("hnl-a4", "North Shore Poke, Shave Ice & Coffee Farm Loop", "food", 6.0, 84.0, "Island food trucks, macadamia farm, and surf beaches"),
            SyntheticActivitySpec("hnl-a5", "Pearl Harbor & Bishop Hawaiian Heritage Museum", "culture", 4.5, 34.0, "Historic harbor memorial and Polynesian artifacts"),
        ),
    ),
    "new york": DestinationProfile(
        slug="new-york",
        city="New York",
        country="United States",
        airport_code="JFK",
        region="north_america_east",
        lat=40.7128,
        lon=-74.0060,
        daily_meals_transit_usd={"budget": 55.0, "standard": 98.0, "luxury": 220.0},
        peak_months=(5, 6, 9, 10, 12),
        off_peak_months=(1, 2),
        seasonal_notes={
            12: "Holiday window displays and Broadway demand spike hotel rates.",
            1: "Cold winter weather (0-5C) with great hotel and theater deals.",
        },
        weather_summary={
            "peak": "Crisp autumn or late-spring city weather (17-24C).",
            "shoulder": "Warm summer or mild April days.",
            "off_peak": "Brisk winter days (-2 to 6C); ideal for museums and shows.",
        },
        hotels=(
            SyntheticHotelSpec("nyc-b1", "Pod Midtown Micro Hotel", "Midtown East", "budget", 2, 155.0, ("Subway 1 block", "Rooftop deck", "Compact queen")),
            SyntheticHotelSpec("nyc-s1", "Chelsea High Line Boutique Hotel", "Chelsea", "standard", 4, 265.0, ("Gallery district", "Espresso bar", "Fitness room")),
            SyntheticHotelSpec("nyc-l1", "Fifth Avenue Park Conservatory Hotel", "Upper East Side", "luxury", 5, 560.0, ("Central Park views", "jazz bar", "Spa")),
        ),
        activities=(
            SyntheticActivitySpec("nyc-a1", "High Line, West Village & Brooklyn Bridge Walk", "culture", 3.5, 0.0, "Elevated rail park and skyline bridge crossing"),
            SyntheticActivitySpec("nyc-a2", "Metropolitan Museum of Art & Central Park Ramble", "culture", 4.0, 30.0, "World-class art wing and iconic park landmarks"),
            SyntheticActivitySpec("nyc-a3", "Lower East Side & Chinatown Dumpling/Deli Crawl", "food", 3.0, 65.0, "Bagels, hand-pulled noodles, and historic appetizing shops"),
            SyntheticActivitySpec("nyc-a4", "Broadway Evening Musical Orchestra/Mezzanine Seat", "nightlife", 3.0, 125.0, "Signature Theater District evening performance"),
            SyntheticActivitySpec("nyc-a5", "Staten Island Ferry & Downtown Harbor Viewpoint", "family", 2.0, 0.0, "Free Statue of Liberty harbor sail and Battery Park"),
        ),
    ),
    "san diego": DestinationProfile(
        slug="san-diego",
        city="San Diego",
        country="United States",
        airport_code="SAN",
        region="north_america_west",
        lat=32.7157,
        lon=-117.1611,
        daily_meals_transit_usd={"budget": 44.0, "standard": 78.0, "luxury": 165.0},
        peak_months=(6, 7, 8),
        off_peak_months=(1, 2, 11),
        seasonal_notes={
            6: "Mild coastal 'June Gloom' morning clouds clearing by noon.",
        },
        weather_summary={
            "peak": "Sunny Southern California beach weather (22-26C).",
            "shoulder": "Clear skies and mild ocean breeze (20-24C).",
            "off_peak": "Crisp sunny coastal winter (16-20C), whale-watching season.",
        },
        hotels=(
            SyntheticHotelSpec("san-b1", "Old Town Adobe Courtyard Inn", "Old Town", "budget", 2, 118.0, ("Trolley stop", "Continental breakfast", "Patio")),
            SyntheticHotelSpec("san-s1", "Little Italy Harborfront Hotel", "Little Italy", "standard", 4, 205.0, ("Bay views", "Heated pool", "Walk to dining")),
            SyntheticHotelSpec("san-l1", "Coronado Coastal Grand Lodge", "Coronado", "luxury", 5, 420.0, ("Beachfront", "Ocean spa", "Cabanas")),
        ),
        activities=(
            SyntheticActivitySpec("san-a1", "La Jolla Cove Sea Lions & Torrey Pines Bluff Trail", "nature", 3.5, 0.0, "dramatic sandstone cliffs and coastal wildlife"),
            SyntheticActivitySpec("san-a2", "Balboa Park Gardens & Museums Explorer Pass", "culture", 4.0, 38.0, "Spanish Renaissance plazas, botanical building, and museums"),
            SyntheticActivitySpec("san-a3", "Barrio Logan & Old Town Baja Fish Taco Trail", "food", 2.5, 48.0, "Handmade tortillas, ceviche, and Chicano Park murals"),
            SyntheticActivitySpec("san-a4", "San Diego Bay Sunset Harbor Sail", "relaxation", 2.0, 52.0, "Coronado Bridge and Naval skyline cruise"),
            SyntheticActivitySpec("san-a5", "World-Famous San Diego Zoo Full-Day Pass", "family", 5.5, 72.0, "Lush canyons and conservation habitats"),
        ),
    ),
    "banff": DestinationProfile(
        slug="banff",
        city="Banff",
        country="Canada",
        airport_code="YYC",
        region="north_america_west",
        lat=51.1784,
        lon=-115.5708,
        daily_meals_transit_usd={"budget": 46.0, "standard": 82.0, "luxury": 175.0},
        peak_months=(6, 7, 8, 9),
        off_peak_months=(4, 11),
        seasonal_notes={
            7: "Glacial lakes are thawed and turquoise; shuttle reservations required.",
            11: "Shoulder transition between autumn hiking and winter ski season.",
        },
        weather_summary={
            "peak": "Crisp alpine summer days (18-24C) and long daylight.",
            "shoulder": "Golden larch autumn or snowy spring ski days (2-14C).",
            "off_peak": "Quiet mountain town shoulder (-4 to 8C).",
        },
        hotels=(
            SyntheticHotelSpec("yyc-b1", "Bow Valley Alpine Hostel & Cabins", "Banff Ave", "budget", 2, 115.0, ("Roam bus pass", "Mountain lounge", "Kitchen")),
            SyntheticHotelSpec("yyc-s1", "Tunnel Mountain Timber Lodge", "Banff", "standard", 4, 215.0, ("Outdoor hot pools", "Fireplace", "Shuttle")),
            SyntheticHotelSpec("yyc-l1", "Lake Louise Chateau Peaks", "Lake Louise", "luxury", 5, 465.0, ("Glacier lake view", "Alpine spa", "Fine dining")),
        ),
        activities=(
            SyntheticActivitySpec("yyc-a1", "Johnston Canyon Waterfalls & Bow River Trail", "nature", 3.5, 0.0, "Catwalk canyon bridges over turquoise rapids"),
            SyntheticActivitySpec("yyc-a2", "Lake Louise & Moraine Lake Alpine Shuttle Explorer", "nature", 5.0, 28.0, "Iconic Valley of the Ten Peaks glacial lakes"),
            SyntheticActivitySpec("yyc-a3", "Sulphur Mountain Gondola & Boardwalk", "nature", 2.5, 54.0, "360-degree Canadian Rockies summit boardwalk"),
            SyntheticActivitySpec("yyc-a4", "Banff Upper Hot Springs & Alberta Smokehouse Dinner", "relaxation", 3.0, 58.0, "Thermal mineral soak and mountain lodge dinner"),
            SyntheticActivitySpec("yyc-a5", "Icefields Parkway Glacier Panorama Tour", "family", 7.0, 88.0, "Peyto Lake viewpoint and Columbia Icefield valley"),
        ),
    ),
    "rome": DestinationProfile(
        slug="rome",
        city="Rome",
        country="Italy",
        airport_code="FCO",
        region="europe",
        lat=41.9028,
        lon=12.4964,
        daily_meals_transit_usd={"budget": 48.0, "standard": 84.0, "luxury": 185.0},
        peak_months=(5, 6, 7, 9, 10),
        off_peak_months=(1, 2, 11),
        seasonal_notes={
            7: "Hot Mediterranean afternoons (32C+); schedule ruins early morning.",
        },
        weather_summary={
            "peak": "Warm sunny piazzas (22-30C).",
            "shoulder": "Mild Roman spring/autumn (16-22C).",
            "off_peak": "Crisp uncrowded winter (8-15C).",
        },
        hotels=(
            SyntheticHotelSpec("rom-b1", "Monti Cobblestone Guesthouse", "Rione Monti", "budget", 2, 112.0, ("Espresso breakfast", "Walk to Colosseum")),
            SyntheticHotelSpec("rom-s1", "Campo de' Fiori Palazzo Hotel", "Centro Storico", "standard", 4, 210.0, ("Roof terrace", "Breakfast", "Historic courtyard")),
            SyntheticHotelSpec("rom-l1", "Villa Borghese Garden Luxury Suites", "Via Veneto", "luxury", 5, 470.0, ("Park views", "Spa", "Rooftop dining")),
        ),
        activities=(
            SyntheticActivitySpec("rom-a1", "Pantheon, Piazza Navona & Trevi Twilight Walk", "culture", 3.0, 0.0, "Baroque fountains and ancient sunlit dome"),
            SyntheticActivitySpec("rom-a2", "Colosseum, Roman Forum & Palatine Hill Timed Entry", "culture", 3.5, 36.0, "Ancient amphitheater and imperial ruins"),
            SyntheticActivitySpec("rom-a3", "Trastevere Suppli, Pasta & Gelato Evening Walk", "food", 3.0, 68.0, "Roman carbonara, fried artichokes, and artisan gelato"),
            SyntheticActivitySpec("rom-a4", "Vatican Museums & St. Peter's Basilica Morning", "culture", 4.0, 42.0, "Sistine Chapel frescoes and Renaissance basilica"),
            SyntheticActivitySpec("rom-a5", "Appian Way E-Bike & Aqueduct Park Ride", "nature", 3.5, 54.0, "Ancient pine-lined Roman road and monumental arches"),
        ),
    ),
    "reykjavik": DestinationProfile(
        slug="reykjavik",
        city="Reykjavik",
        country="Iceland",
        airport_code="KEF",
        region="europe",
        lat=64.1466,
        lon=-21.9426,
        daily_meals_transit_usd={"budget": 62.0, "standard": 105.0, "luxury": 215.0},
        peak_months=(6, 7, 8),
        off_peak_months=(11, 1, 2),
        seasonal_notes={
            12: "Only ~4-5 hours of daylight, but prime Northern Lights skies.",
            1: "Sub-arctic winter winds; pack thermal layers (aurora season).",
        },
        weather_summary={
            "peak": "Midnight sun and cool green highlands (10-15C).",
            "shoulder": "Crisp air with balanced daylight and aurora chances (3-9C).",
            "off_peak": "Snowy Nordic winter (-3 to 3C) with aurora borealis nights.",
        },
        hotels=(
            SyntheticHotelSpec("rek-b1", "Harbor Loft Guesthouse", "Old Harbour", "budget", 2, 138.0, ("Shared kitchen", "Harbor walk", "Wi-Fi")),
            SyntheticHotelSpec("rek-s1", "Hallgrimskirkja Nordic Design Hotel", "Downtown", "standard", 4, 235.0, ("Sauna", "Nordic breakfast", "Aurora wake-up")),
            SyntheticHotelSpec("rek-l1", "Lava Moss Geothermal Retreat", "Reykjavik Coast", "luxury", 5, 495.0, ("Geothermal lagoon", "Tasting menu", "Spa")),
        ),
        activities=(
            SyntheticActivitySpec("rek-a1", "Sun Voyager, Harpa Glass Hall & Old Harbour Walk", "culture", 2.5, 0.0, "Volcanic bay views and Nordic architecture"),
            SyntheticActivitySpec("rek-a2", "Golden Circle: Thingvellir, Geysir & Gullfoss Tour", "nature", 7.0, 86.0, "Tectonic rift valley, erupting geysers, and glacial waterfall"),
            SyntheticActivitySpec("rek-a3", "Sky Lagoon Geothermal Ocean-Edge Soak", "relaxation", 2.5, 78.0, "Infinity thermal waters and 7-step Nordic sauna ritual"),
            SyntheticActivitySpec("rek-a4", "South Coast Black Sand Beach & Waterfalls Day Trip", "nature", 8.5, 98.0, "Seljalandsfoss, Skogafoss, and Reynisfjara basalt stacks"),
            SyntheticActivitySpec("rek-a5", "Reykjavik Rye Bread Soup, Lamb & Craft Bakery Tasting", "food", 2.5, 74.0, "Warm Nordic comfort classics across 5 family spots"),
        ),
    ),
    "bangkok": DestinationProfile(
        slug="bangkok",
        city="Bangkok",
        country="Thailand",
        airport_code="BKK",
        region="asia",
        lat=13.7563,
        lon=100.5018,
        daily_meals_transit_usd={"budget": 26.0, "standard": 50.0, "luxury": 130.0},
        peak_months=(11, 12, 1, 2),
        off_peak_months=(5, 6, 9, 10),
        seasonal_notes={
            4: "Very hot pre-monsoon season (35C+) and Songkran water festival.",
            9: "Peak southwest monsoon downpours in late afternoon.",
        },
        weather_summary={
            "peak": "Warm, drier tropical breezes (26-31C).",
            "shoulder": "Tropical warmth with occasional afternoon rain.",
            "off_peak": "Lush monsoon season with lower 5-star hotel rates.",
        },
        hotels=(
            SyntheticHotelSpec("bkk-b1", "Ari Leafy Lane Boutique Hostel", "Ari", "budget", 2, 48.0, ("BTS Skytrain 3 min", "Cafe", "AC twin")),
            SyntheticHotelSpec("bkk-s1", "Chao Phraya Riverside Heritage Hotel", "Riverside", "standard", 4, 112.0, ("River pool", "Ferry pier", "Breakfast buffet")),
            SyntheticHotelSpec("bkk-l1", "Siam Lotus Sanctuary Capella-Style", "Sathorn River", "luxury", 5, 275.0, ("Riverfront villas", "Thai spa", "Fine dining")),
        ),
        activities=(
            SyntheticActivitySpec("bkk-a1", "Lumphini Park Monitor Lizards & Talat Noi Street Art", "culture", 3.0, 0.0, "Heritage shophouses and riverside alleys"),
            SyntheticActivitySpec("bkk-a2", "Grand Palace, Wat Pho & Wat Arun River Ferry Loop", "culture", 4.0, 26.0, "Reclining Buddha and porcelain riverside spires"),
            SyntheticActivitySpec("bkk-a3", "Yaowarat Chinatown Tuk-Tuk Night Street Food Tour", "food", 3.5, 46.0, "Wok-fired seafood, mango sticky rice, and Michelin stalls"),
            SyntheticActivitySpec("bkk-a4", "Thonburi Klong Longtail Canal & Orchid Farm Morning", "nature", 3.0, 34.0, "Wooden stilt houses and quiet waterways"),
            SyntheticActivitySpec("bkk-a5", "Traditional Thai Herbal Spa & Rooftop Sunset Mocktail", "relaxation", 2.5, 52.0, "90-minute massage and 45th-floor skyline view"),
        ),
    ),
    "bali": DestinationProfile(
        slug="bali",
        city="Bali",
        country="Indonesia",
        airport_code="DPS",
        region="asia",
        lat=-8.4095,
        lon=115.1889,
        daily_meals_transit_usd={"budget": 28.0, "standard": 54.0, "luxury": 140.0},
        peak_months=(7, 8, 9),
        off_peak_months=(1, 2, 11),
        seasonal_notes={
            1: "Peak tropical rainy season with humid showers.",
            2: "Humid wet season; morning excursions recommended.",
        },
        weather_summary={
            "peak": "Sunny dry-season trade winds and low humidity (27-29C).",
            "shoulder": "Warm island days (28-30C) with green rice terraces.",
            "off_peak": "Tropical rain showers with lush waterfalls and low villa rates.",
        },
        hotels=(
            SyntheticHotelSpec("dps-b1", "Ubud Ricefield Homestay Bungalows", "Ubud", "budget", 2, 52.0, ("Garden pool", "Banana pancake breakfast")),
            SyntheticHotelSpec("dps-s1", "Seminyak Frangipani Courtyard Resort", "Seminyak", "standard", 4, 128.0, ("Lagoon pool", "Beach walk", "Yoga shala")),
            SyntheticHotelSpec("dps-l1", "Ayung Valley Cliff Pool Villas", "Ubud Highlands", "luxury", 5, 310.0, ("Private plunge pool", "Jungle spa", "Driver")),
        ),
        activities=(
            SyntheticActivitySpec("dps-a1", "Campuhan Ridge Sunrise Walk & Saraswati Water Temple", "nature", 2.5, 0.0, "Misty palm valley ridge and lotus pond temple"),
            SyntheticActivitySpec("dps-a2", "Tegallalang Rice Terraces & Tirta Empul Water Temple", "culture", 5.0, 38.0, "Subak UNESCO terraces and sacred spring courtyard"),
            SyntheticActivitySpec("dps-a3", "Balinese Farm Market & Spice Cooking Class", "food", 4.0, 44.0, "Morning produce market and 6-dish traditional feast"),
            SyntheticActivitySpec("dps-a4", "Uluwatu Cliff Temple & Kecak Sunset Fire Dance", "culture", 4.0, 32.0, "Indian Ocean limestone cliffs and sunset chant"),
            SyntheticActivitySpec("dps-a5", "Nusa Penida Snorkel & Coastal Cliffs Boat Day", "nature", 7.5, 76.0, "Manta bay snorkel and turquoise cove viewpoints"),
        ),
    ),
    "london": DestinationProfile(
        slug="london",
        city="London",
        country="United Kingdom",
        airport_code="LHR",
        region="europe",
        lat=51.5072,
        lon=-0.1276,
        daily_meals_transit_usd={"budget": 56.0, "standard": 96.0, "luxury": 215.0},
        peak_months=(6, 7, 8, 12),
        off_peak_months=(1, 2, 11),
        seasonal_notes={
            7: "Wimbledon and summer park festivals drive peak West End demand.",
        },
        weather_summary={
            "peak": "Long summer evenings (19-24C) across royal parks.",
            "shoulder": "Crisp mild days (12-18C); pack a light layer.",
            "off_peak": "Cozy pub and free-museum winter season (4-9C).",
        },
        hotels=(
            SyntheticHotelSpec("lon-b1", "Bloomsbury Garden Hub Hotel", "Bloomsbury", "budget", 2, 135.0, ("Tube 2 min", "British Museum walk")),
            SyntheticHotelSpec("lon-s1", "Southwark Thames Townhouse", "South Bank", "standard", 4, 240.0, ("Borough Market walk", "Breakfast", "Lounge")),
            SyntheticHotelSpec("lon-l1", "Mayfair Georgian Park Hotel", "Mayfair", "luxury", 5, 535.0, ("Afternoon tea", "Spa", "Butler service")),
        ),
        activities=(
            SyntheticActivitySpec("lon-a1", "British Museum, Covent Garden & South Bank Walk", "culture", 4.0, 0.0, "World-renowned free national museum and riverside stroll"),
            SyntheticActivitySpec("lon-a2", "Tower of London & Crown Jewels Morning Entry", "culture", 3.0, 42.0, "Medieval fortress and Yeoman Warder tour"),
            SyntheticActivitySpec("lon-a3", "Borough Market Artisan Pie, Cheese & Cider Tasting", "food", 2.5, 68.0, "Victorian railway market food stalls"),
            SyntheticActivitySpec("lon-a4", "West End Theatre Evening Performance", "nightlife", 3.0, 95.0, "Classic Shaftesbury Avenue play or musical"),
            SyntheticActivitySpec("lon-a5", "Greenwich Royal Observatory Boat Ride & Park", "family", 4.0, 28.0, "Thames clipper cruise to Prime Meridian hilltop"),
        ),
    ),
    "sydney": DestinationProfile(
        slug="sydney",
        city="Sydney",
        country="Australia",
        airport_code="SYD",
        region="oceania",
        lat=-33.8688,
        lon=151.2093,
        daily_meals_transit_usd={"budget": 50.0, "standard": 88.0, "luxury": 190.0},
        peak_months=(12, 1, 2),
        off_peak_months=(6, 7, 8),
        seasonal_notes={
            12: "Southern Hemisphere summer and New Year's Harbour fireworks peak.",
            7: "Mild Australian winter (9-17C) — whale migration along coastal cliffs.",
        },
        weather_summary={
            "peak": "Warm Southern Hemisphere beach summer (23-28C).",
            "shoulder": "Sunny harbor days (19-24C).",
            "off_peak": "Crisp sunny winter (9-17C) with clear coastal trails.",
        },
        hotels=(
            SyntheticHotelSpec("syd-b1", "Surry Hills Terrace Stay", "Surry Hills", "budget", 2, 118.0, ("Light rail", "Cafe strip", "Courtyard")),
            SyntheticHotelSpec("syd-s1", "Circular Quay Harbour View Hotel", "The Rocks", "standard", 4, 225.0, ("Ferry wharf walk", "Rooftop pool")),
            SyntheticHotelSpec("syd-l1", "Bennelong Sails Luxury Harbour Suites", "Circular Quay", "luxury", 5, 480.0, ("Opera House view", "Spa", "Harbour dining")),
        ),
        activities=(
            SyntheticActivitySpec("syd-a1", "Bondi to Coogee Coastal Cliff Walk", "nature", 3.0, 0.0, "6km oceanfront sandstone boardwalk and rock pools"),
            SyntheticActivitySpec("syd-a2", "Sydney Opera House Architectural Tour & Botanic Gardens", "culture", 2.5, 34.0, "Inside the iconic shells plus harbourside gardens"),
            SyntheticActivitySpec("syd-a3", "Manly Beach Ferry & Harbour Fish Market Lunch", "food", 4.0, 52.0, "Iconic green-and-gold ferry across Sydney Heads"),
            SyntheticActivitySpec("syd-a4", "Blue Mountains Three Sisters & Eucalyptus Valley Day", "nature", 8.0, 89.0, "Dramatic sandstone gorges and temperate rainforest"),
            SyntheticActivitySpec("syd-a5", "Taronga Harbour Wildlife Sanctuary Ferry Pass", "family", 4.0, 44.0, "Koalas and kangaroos overlooking Sydney skyline"),
        ),
    ),
    "san francisco": DestinationProfile(
        slug="san-francisco",
        city="San Francisco",
        country="United States",
        airport_code="SFO",
        region="north_america_west",
        lat=37.7749,
        lon=-122.4194,
        daily_meals_transit_usd={"budget": 50.0, "standard": 88.0, "luxury": 195.0},
        peak_months=(7, 8, 9, 10),
        off_peak_months=(1, 2),
        seasonal_notes={
            9: "Warmest, sunniest 'Indian Summer' month on the Bay.",
        },
        weather_summary={
            "peak": "Crisp mornings and sunny autumn afternoons (17-23C).",
            "shoulder": "Breezy bay weather (14-19C); bring a windbreaker.",
            "off_peak": "Cool green hills (10-15C) with fewer Alcatraz crowds.",
        },
        hotels=(
            SyntheticHotelSpec("sfo-b1", "Marina Lombard Motor Inn", "Marina", "budget", 2, 138.0, ("Presidio walk", "Wi-Fi", "Coffee")),
            SyntheticHotelSpec("sfo-s1", "Union Square Cable Car Boutique", "Nob Hill", "standard", 4, 230.0, ("Cable car line", "Lounge", "Gym")),
            SyntheticHotelSpec("sfo-l1", "Embarcadero Bayfront Sanctuary", "Waterfront", "luxury", 5, 490.0, ("Bay Bridge views", "Ferry Building across street")),
        ),
        activities=(
            SyntheticActivitySpec("sfo-a1", "Golden Gate Bridge, Crissy Field & Lands End Walk", "nature", 3.5, 0.0, "Iconic suspension span and Pacific cliff trail"),
            SyntheticActivitySpec("sfo-a2", "Alcatraz Island Ferry & Audio Cellhouse Tour", "culture", 3.5, 46.0, "Historic bay island National Park tour"),
            SyntheticActivitySpec("sfo-a3", "Ferry Building, Chinatown & North Beach Food Walk", "food", 3.0, 68.0, "Artisan sourdough, dim sum, and espresso"),
            SyntheticActivitySpec("sfo-a4", "Muir Woods Giant Redwoods & Sausalito Half-Day", "nature", 5.0, 74.0, "Old-growth coastal redwoods and bayside village"),
            SyntheticActivitySpec("sfo-a5", "California Academy of Sciences & Japanese Tea Garden", "family", 4.0, 48.0, "Living roof rainforest dome in Golden Gate Park"),
        ),
    ),
}

# Helpful aliases for natural user inputs
DESTINATION_ALIASES: dict[str, str] = {
    "nyc": "new york",
    "new york city": "new york",
    "jfk": "new york",
    "cdmx": "mexico city",
    "mex": "mexico city",
    "sf": "san francisco",
    "sfo": "san francisco",
    "oahu": "honolulu",
    "hawaii": "honolulu",
    "waikiki": "honolulu",
    "hnl": "honolulu",
    "iceland": "reykjavik",
    "kef": "reykjavik",
    "portugal": "lisbon",
    "lis": "lisbon",
    "japan": "tokyo",
    "nrt": "tokyo",
    "hnd": "tokyo",
    "france": "paris",
    "cdg": "paris",
    "italy": "rome",
    "fco": "rome",
    "thailand": "bangkok",
    "bkk": "bangkok",
    "indonesia": "bali",
    "ubud": "bali",
    "dps": "bali",
    "uk": "london",
    "lhr": "london",
    "australia": "sydney",
    "syd": "sydney",
    "calgary": "banff",
    "canadian rockies": "banff",
}


def _deterministic_unit(seed_text: str) -> float:
    """Map text deterministically to [0.0, 1.0]."""
    digest = hashlib.sha256(seed_text.strip().lower().encode("utf-8")).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def resolve_origin(origin_raw: str) -> HubCoords:
    """Resolve an origin string to coordinates, using a deterministic fallback if unlisted."""
    key = origin_raw.strip().lower()
    if key in ORIGIN_HUBS:
        return ORIGIN_HUBS[key]
    if key in DESTINATION_ALIASES and DESTINATION_ALIASES[key] in DESTINATIONS:
        d = DESTINATIONS[DESTINATION_ALIASES[key]]
        return HubCoords(d.airport_code, d.city, d.region, d.lat, d.lon)
    if key in DESTINATIONS:
        d = DESTINATIONS[key]
        return HubCoords(d.airport_code, d.city, d.region, d.lat, d.lon)

    # Deterministic synthetic hub coordinates in North America/Europe range
    u = _deterministic_unit(f"origin:{key}")
    code = "".join(ch for ch in origin_raw.upper() if ch.isalpha())[:3].ljust(3, "X")
    lat = 28.0 + u * 22.0
    lon = -118.0 + u * 45.0
    return HubCoords(code, origin_raw.strip().title(), "synthetic_region", lat, lon)


def resolve_destination(destination_raw: str) -> DestinationProfile:
    """Resolve a destination profile from the curated catalog or build a deterministic synthetic one."""
    key = destination_raw.strip().lower()
    if key in DESTINATION_ALIASES:
        key = DESTINATION_ALIASES[key]
    if key in DESTINATIONS:
        return DESTINATIONS[key]
    # Partial match (e.g. "Tokyo, Japan" -> "tokyo")
    for slug_key, profile in DESTINATIONS.items():
        if slug_key in key or profile.city.lower() in key:
            return profile

    u = _deterministic_unit(f"dest:{key}")
    city_title = destination_raw.strip().title()
    slug = "".join(ch if ch.isalnum() else "-" for ch in key).strip("-") or "custom-city"
    code = "".join(ch for ch in city_title.upper() if ch.isalpha())[:3].ljust(3, "Z")
    budget_hotel = round(80.0 + u * 65.0, 2)
    std_hotel = round(budget_hotel * 1.85, 2)
    lux_hotel = round(budget_hotel * 3.9, 2)
    b_meal = round(35.0 + u * 25.0, 2)

    return DestinationProfile(
        slug=slug,
        city=city_title,
        country="Synthetic Global Catalog",
        airport_code=code,
        region="global",
        lat=-10.0 + u * 60.0,
        lon=-80.0 + u * 190.0,
        daily_meals_transit_usd={
            "budget": b_meal,
            "standard": round(b_meal * 1.75, 2),
            "luxury": round(b_meal * 3.7, 2),
        },
        peak_months=(6, 7, 8, 12),
        off_peak_months=(1, 2, 11),
        seasonal_notes={7: f"Peak summer visitor season in {city_title}."},
        weather_summary={
            "peak": f"Sunny peak travel weather in {city_title}.",
            "shoulder": f"Mild shoulder-season temperatures in {city_title}.",
            "off_peak": f"Quieter off-peak season in {city_title} with lower lodging rates.",
        },
        hotels=(
            SyntheticHotelSpec(f"{slug}-b1", f"{city_title} Central Courtyard Inn", "Old Quarter", "budget", 2, budget_hotel, ("Wi-Fi", "Transit nearby")),
            SyntheticHotelSpec(f"{slug}-s1", f"{city_title} Heritage Boutique Hotel", "City Center", "standard", 4, std_hotel, ("Breakfast included", "Rooftop terrace")),
            SyntheticHotelSpec(f"{slug}-l1", f"Grand {city_title} Sanctuary", "Promenade", "luxury", 5, lux_hotel, ("Full spa", "Fine dining", "Concierge")),
        ),
        activities=(
            SyntheticActivitySpec(f"{slug}-a1", f"{city_title} Historic Quarter & Promenade Walk", "culture", 3.0, 0.0, "Architectural landmarks and public plazas"),
            SyntheticActivitySpec(f"{slug}-a2", f"{city_title} Local Market & Culinary Tasting", "food", 3.0, 58.0, "Guided neighborhood food market walk"),
            SyntheticActivitySpec(f"{slug}-a3", f"{city_title} National Museum & Cultural Pass", "culture", 3.5, 30.0, "Curated gallery and heritage entry"),
            SyntheticActivitySpec(f"{slug}-a4", f"{city_title} Scenic Day Excursion", "nature", 6.0, 76.0, "Regional nature reserve and panoramic viewpoints"),
            SyntheticActivitySpec(f"{slug}-a5", f"{city_title} Sunset River/Bay Lounge", "relaxation", 2.0, 42.0, "Relaxed golden-hour scenic cruise"),
        ),
    )


def get_season_info(profile: DestinationProfile, travel_date: date) -> tuple[str, float, str | None]:
    """Return (season_label, price_multiplier, seasonal_advisory) for a destination and date."""
    month = travel_date.month
    advisory = profile.seasonal_notes.get(month)
    if month in profile.peak_months:
        return "peak", 1.25, advisory
    if month in profile.off_peak_months:
        return "off_peak", 0.85, advisory
    return "shoulder", 1.0, advisory


def estimate_route_metrics(origin: HubCoords, dest: DestinationProfile) -> tuple[float, float, int]:
    """Return (distance_km, one_way_hours, recommended_min_nights) for an origin->destination pair."""
    dist_km = haversine_km(origin.lat, origin.lon, dest.lat, dest.lon)
    if dist_km < 80:
        return dist_km, 0.5, 1
    # Commercial jet block time + connection/airport buffer
    flight_hours = round(1.2 + dist_km / 800.0 + (1.5 if dist_km > 4500 else 0.4), 1)
    if flight_hours >= 11.0:
        min_nights = 4
    elif flight_hours >= 7.0:
        min_nights = 3
    elif flight_hours >= 4.0:
        min_nights = 2
    else:
        min_nights = 1
    return dist_km, flight_hours, min_nights


def compute_base_economy_roundtrip_usd(dist_km: float, season_mult: float) -> float:
    """Compute synthetic base round-trip economy fare per traveler."""
    if dist_km < 80:
        # Local surface transit / regional train when already in metro area
        return 40.0
    base = 165.0 + dist_km * 0.072
    return round(base * season_mult, 2)


def compute_rooms_required(travelers: int) -> int:
    """Compute minimum hotel rooms assuming standard double occupancy."""
    return max(1, math.ceil(travelers / MAX_GUESTS_PER_ROOM))


def list_curated_destinations() -> list[DestinationProfile]:
    """Return all curated destination profiles for alternative discovery."""
    return list(DESTINATIONS.values())
