import asyncio
import os
import urllib.parse

import httpx

# Use environment variables if available
URL = (
    os.environ.get("OBSIDIAN_URL", "https://127.0.0.1:3443")
    .replace("host.docker.internal", "127.0.0.1")
    .replace("localhost", "127.0.0.1")
    .rstrip("/")
)
TOKEN = os.environ.get("OBSIDIAN_API_KEY", "-KSVVJEyZYEO1vhGiW118uJymdw472ERlMqWM9UF6CU")


async def list_files_recursive(client, path=""):
    headers = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.olra.v1.stat+json"}

    encoded_path = urllib.parse.quote(path)
    # Try different combinations if one fails
    url = f"{URL}/vault/{encoded_path}" if path else f"{URL}/vault/"

    try:
        response = await client.get(url, headers=headers)
        if response.status_code != 200:
            # Try without trailing slash for root
            if not path:
                url = f"{URL}/vault"
                response = await client.get(url, headers=headers)

            if response.status_code != 200:
                print(f"Failed to list {path}: {response.status_code} - {response.text}")
                return []

        data = response.json()
        files = []

        # In Obsidian Local REST API, /vault/ returns an object with a 'files' list if it's a directory
        # OR it might return a list of strings if it's a simple list.
        # But with application/vnd.olra.v1.stat+json it should be rich objects.

        # Let's handle different possible response formats
        items = []
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict) and "files" in data:
            items = data["files"]

        for item in items:
            name = item
            if isinstance(item, dict):
                name = item.get("name", item.get("path", ""))
                is_dir = item.get("type") == "folder"
                size = item.get("size", 0)
            else:
                is_dir = item.endswith("/")
                size = 0  # unknown

            full_path = f"{path}{name}"
            if is_dir:
                files.extend(await list_files_recursive(client, full_path if full_path.endswith("/") else full_path + "/"))
            else:
                files.append({"path": full_path, "size": size})

        return files
    except Exception as e:
        print(f"Error listing {path}: {e}")
        return []


async def main():
    async with httpx.AsyncClient(verify=False) as client:
        print("Auditing Obsidian vault...")
        files = await list_files_recursive(client)

        # Sort by size descending
        files.sort(key=lambda x: x["size"], reverse=True)

        print(f"\nTotal files found: {len(files)}")
        print("\nTop 20 largest files:")
        for f in files[:20]:
            print(f"{f['size']:10} bytes - {f['path']}")

        # Also print alphabetical list around the 21st file
        print("\nFiles in alphabetical order (around index 20-30):")
        files.sort(key=lambda x: x["path"])
        for i, f in enumerate(files[15:35]):
            print(f"{i + 15:3}: {f['path']} ({f['size']} bytes)")


if __name__ == "__main__":
    asyncio.run(main())
