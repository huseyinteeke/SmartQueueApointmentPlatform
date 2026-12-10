"""
Download real business data for the six project cities from OpenStreetMap (Overpass API).

Run once from the project root (a stopped run continues where it left off); the result is saved to Dataset_insert/data/osm_businesses.json and
faker_worker.py reads that file, so seeding works offline and gives the same data on every machine:

    python -m Dataset_insert.osm_fetch

Data (c) OpenStreetMap contributors, available under the Open Database License (ODbL):
https://www.openstreetmap.org/copyright
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CITIES = ['İstanbul', 'Ankara', 'İzmir', 'Bursa', 'Antalya', 'Eskişehir']

# OSM tags that match the six values of businesses.category
TAG_FILTERS = [
    'nwr["shop"="hairdresser"]["name"](area.a);',                 # hair_salon or barber (see category_of)
    'nwr["shop"="beauty"]["name"](area.a);',                      # beauty_center
    'nwr["craft"="electronics_repair"]["name"](area.a);',         # repair_shop
    'nwr["shop"="mobile_phone"]["repair"]["name"](area.a);',      # repair_shop
    'nwr["shop"="car_repair"]["name"](area.a);',                  # service_center
    'nwr["craft"~"^(tailor|photographer)$"]["name"](area.a);',    # other
]

SERVERS = [
    'https://overpass-api.de/api/interpreter',
    'https://maps.mail.ru/osm/tools/overpass/api/interpreter',
]
OUT_PATH = os.path.join(os.path.dirname(__file__), 'data', 'osm_businesses.json')
KEEP_TAGS = ['name', 'shop', 'craft', 'hairdresser', 'male', 'female', 'unisex', 'opening_hours', 'phone',
             'contact:phone', 'addr:street', 'addr:housenumber', 'addr:district', 'addr:suburb',
             'addr:city', 'addr:postcode', 'website', 'contact:website']


def category_of(tags):
    """Map OSM tags to the businesses.category ENUM, or None if the place does not fit."""
    shop, craft = tags.get('shop'), tags.get('craft')
    name = tags.get('name', '').lower()
    if shop == 'hairdresser':
        barber = (tags.get('hairdresser') == 'barber' or tags.get('male') == 'yes'
                  or 'berber' in name or 'barber' in name or 'erkek kuaf' in name)
        return 'barber' if barber else 'hair_salon'
    if shop == 'beauty':
        return 'beauty_center'
    if craft == 'electronics_repair' or shop == 'mobile_phone':
        return 'repair_shop'
    if shop == 'car_repair':
        return 'service_center'
    if craft in ('tailor', 'photographer'):
        return 'other'
    return None


def run_query(ql):
    """POST an Overpass QL query, trying each server with exponential backoff (the servers are often busy)."""
    delay = 10
    for attempt in range(6):
        for url in SERVERS:
            try:
                req = urllib.request.Request(url, data=urllib.parse.urlencode({'data': ql}).encode(),
                                             headers={'User-Agent': 'bbf302e-student-project/1.0'})
                body = urllib.request.urlopen(req, timeout=180).read()
                return json.loads(body)
            except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as ex:
                print(f'  {url.split("/")[2]}: {str(ex)[:80]}')
        print(f'  all servers busy, waiting {delay} s')
        time.sleep(delay)
        delay *= 2
    raise RuntimeError('Overpass API is not reachable, try again later')


def fetch_city(city):
    ql = ('[out:json][timeout:120];\n'
          f'area["name"="{city}"]["admin_level"="4"]["boundary"="administrative"]->.a;\n'
          '(\n  ' + '\n  '.join(TAG_FILTERS) + '\n);\nout center tags;')
    places = []
    for e in run_query(ql)['elements']:
        tags = e.get('tags', {})
        category = category_of(tags)
        if category is None:
            continue
        lat = e.get('lat') or e.get('center', {}).get('lat')
        lon = e.get('lon') or e.get('center', {}).get('lon')
        places.append({'osm_id': f"{e['type']}/{e['id']}", 'city': city, 'category': category,
                       'lat': lat, 'lon': lon, 'tags': {k: tags[k] for k in KEEP_TAGS if k in tags}})
    return places


def save(places, complete):
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, 'w', encoding='utf-8') as f:
        json.dump({'source': 'OpenStreetMap contributors, ODbL (https://www.openstreetmap.org/copyright)',
                   'downloaded': time.strftime('%Y-%m-%d'), 'complete': complete, 'places': places},
                  f, ensure_ascii=False, indent=1)


def main():
    """Download city by city and save after each one, so a run stopped halfway continues where it left off.
    Delete the JSON file to download everything again."""
    all_places = []
    if os.path.exists(OUT_PATH):
        with open(OUT_PATH, encoding='utf-8') as f:
            all_places = json.load(f)['places']
    done = {p['city'] for p in all_places}
    for city in CITIES:
        if city in done:
            print(f'{city}: already downloaded')
            continue
        print(f'{city} ...')
        places = fetch_city(city)
        counts = {}
        for p in places:
            counts[p['category']] = counts.get(p['category'], 0) + 1
        print(f'  {len(places)} places {counts}')
        all_places.extend(places)
        save(all_places, complete=False)
        time.sleep(5)                        # be polite to the public server
    save(all_places, complete=True)
    print(f'saved {len(all_places)} places to {OUT_PATH}')


if __name__ == '__main__':
    main()
