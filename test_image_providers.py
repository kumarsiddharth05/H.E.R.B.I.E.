import time
from pathlib import Path

import requests
from dotenv import dotenv_values

ENV_PATH = Path(__file__).resolve().parent / '.env'
config = dotenv_values(ENV_PATH)
KEYS = {
    'serpkite': config.get('SERPKITE_API_KEY'),
    'serper': config.get('SERPER_API_KEY'),
    'serpapi': config.get('SERPAPI_API_KEY'),
}
PROVIDERS = {
    '1': ('serpkite', 'google'),
    '2': ('serpkite', 'auto'),
    '3': ('serper', 'google'),
    '4': ('serpapi', 'google'),
}
QUERIES = {
    '1': 'Galactus Marvel Comics artwork',
    '2': 'Doctor Doom Earth-616 Marvel Comics artwork',
    '3': 'Venom Eddie Brock Marvel Comics artwork',
    '4': 'Carnage Marvel Comics artwork',
    '5': 'Toxin Marvel Comics symbiote artwork',
    '6': 'Secret Wars 2015 Marvel comic cover',
    '7': 'Iron Man Mark 85 Avengers Endgame',
    '8': 'Chris Hemsworth Thor MCU',
}


def search_images(provider, query, engine):
    key = KEYS[provider]
    if not key:
        print('API key missing.')
        return
    start = time.perf_counter()
    try:
        if provider == 'serpkite':
            response = requests.post(
                'https://api.serpkite.com/v1/images',
                headers={'Authorization': f'Bearer {key}'},
                json={'q': query, 'engine': engine, 'country': 'us', 'language': 'en'},
                timeout=45,
            )
        elif provider == 'serper':
            response = requests.post(
                'https://google.serper.dev/images',
                headers={'X-API-KEY': key},
                json={'q': query, 'gl': 'us', 'hl': 'en'},
                timeout=45,
            )
        else:
            response = requests.get(
                'https://serpapi.com/search.json',
                params={'engine': 'google_images', 'q': query, 'api_key': key, 'gl': 'us', 'hl': 'en'},
                timeout=45,
            )
    except requests.RequestException as exc:
        print(f'Request failed: {type(exc).__name__}')
        return
    elapsed = time.perf_counter() - start
    print('\n' + '=' * 70)
    print(f'Provider: {provider}')
    print(f'Query: {query}')
    print(f'HTTP status: {response.status_code}')
    print(f'Latency: {elapsed:.2f}s')
    if not response.ok:
        print('Search failed. No automatic retry.')
        return
    try:
        data = response.json()
    except ValueError:
        print('Invalid JSON response.')
        return
    if not isinstance(data, dict) or data.get('error'):
        print('Provider returned an unexpected response or API error.')
        return
    if provider == 'serpkite':
        images = data.get('results') or data.get('images') or []
        meta = data.get('meta') or {}
        print('Actual engine:', meta.get('engine', 'Unknown'))
        for header in ('X-Credits-Used', 'X-Credits-Remaining'):
            print(f'{header}: {response.headers.get(header, "Unknown")}')
    elif provider == 'serper':
        images = data.get('images') or []
        print('Credits:', data.get('credits', 'Unknown'))
    else:
        images = data.get('images_results') or []
        meta = data.get('search_metadata') or {}
        print('Search status:', meta.get('status', 'Unknown'))
        print('Credits: Check provider dashboard')
    if not isinstance(images, list):
        print('Unexpected image result format. Top-level fields:', ', '.join(data))
        return
    print(f'Images returned: {len(images)}')
    if not images:
        print('Top-level fields:', ', '.join(data))
    for index, image in enumerate(images[:5], 1):
        if not isinstance(image, dict):
            continue
        original = image.get('image_url') or image.get('imageUrl') or image.get('original')
        width = image.get('width') or image.get('imageWidth') or image.get('original_width')
        height = image.get('height') or image.get('imageHeight') or image.get('original_height')
        print(f'\nRESULT {index}')
        print('Title:', image.get('title'))
        print('Source:', image.get('source') or image.get('domain'))
        print('Source page:', image.get('link') or image.get('source_url') or image.get('page_url'))
        print('Image URL:', original)
        print(f'Dimensions: {width} x {height}')
    if images and isinstance(images[0], dict):
        print('\nAvailable fields:', ', '.join(images[0]))
    print('=' * 70)


def main():
    print('H.E.R.B.I.E. — Image Provider Benchmark')
    print(f'Environment file: {ENV_PATH}')
    print(f'Environment file exists: {ENV_PATH.is_file()}')
    for provider, key in KEYS.items():
        print(f'{provider}: {"Configured" if key else "Missing"}')
    if not any(KEYS.values()):
        print('No API keys found. Check the .env file next to this script.')
        return
    while True:
        print('\nSELECT PROVIDER')
        print('1. SerpKite — Google requested')
        print('2. SerpKite — Automatic engine selection')
        print('3. Serper')
        print('4. SerpApi')
        print('0. Exit')
        choice = input('\nProvider: ').strip()
        if choice == '0':
            break
        if choice not in PROVIDERS:
            continue
        print('\nSELECT SEARCH QUERY')
        for number, query in QUERIES.items():
            print(f'{number}. {query}')
        print('9. Custom query')
        selection = input('\nQuery: ').strip()
        query = input('Enter search query: ').strip() if selection == '9' else QUERIES.get(selection)
        if query:
            provider, engine = PROVIDERS[choice]
            search_images(provider, query, engine)


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print('\nBenchmark stopped.')
