import requests
import re
import urllib.parse

def main():
    r = requests.get('https://cheezious.com/menu', headers={'User-Agent': 'Mozilla/5.0'})
    scripts = re.findall(r'src="(/_next/static/chunks/.*?\.js)"', r.text)
    print(f"Found {len(scripts)} scripts.")
    for s in scripts:
        s_url = urllib.parse.urljoin('https://cheezious.com/', s)
        s_res = requests.get(s_url, headers={'User-Agent': 'Mozilla/5.0'})
        
        # Let's search for keywords:
        # e.g., "branches", "products", "categories", "menu"
        for keyword in ['branches', 'products', 'categories', 'menu']:
            for m in re.finditer(rf'[\'"`]/[a-zA-Z0-9_\-/]*{keyword}', s_res.text):
                print(f"[{keyword}] Found in {s}: {m.group(0)}")
                start = max(0, m.start() - 150)
                end = min(len(s_res.text), m.end() + 250)
                print(f"Context:\n{s_res.text[start:end]}\n{'-'*50}")

if __name__ == '__main__':
    main()
