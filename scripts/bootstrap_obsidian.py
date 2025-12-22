import os
import time
import json
import urllib.request
import urllib.error
import urllib.parse

# Configuration
API_URL = "http://localhost:8001"
OBSIDIAN_URL = os.environ.get("OBSIDIAN_URL", "http://host.docker.internal:27124")
# Auto-correct http -> https for port 3443 (likely self-signed config)
if OBSIDIAN_URL.startswith("http:") and ":3443" in OBSIDIAN_URL:
    print("Detected port 3443 with http scheme, upgrading to https...")
    OBSIDIAN_URL = OBSIDIAN_URL.replace("http:", "https:")

OBSIDIAN_API_KEY = os.environ.get("OBSIDIAN_API_KEY")

if not OBSIDIAN_API_KEY:
    print("Error: OBSIDIAN_API_KEY environment variable not set.")
    # For now, let's not exit, maybe it was passed differently or we can just try?
    # Actually, the user's .env usually has it.
    pass


def make_request(method, endpoint, data=None):
    url = f"{API_URL}{endpoint}"
    headers = {"Content-Type": "application/json", "Accept": "application/json"}

    if data:
        data_bytes = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    else:
        req = urllib.request.Request(url, headers=headers, method=method)

    try:
        with urllib.request.urlopen(req) as response:
            status = response.getcode()
            response_body = response.read().decode("utf-8")
            if status >= 200 and status < 300:
                if response_body:
                    try:
                        return json.loads(response_body), status
                    except json.JSONDecodeError:
                        return response_body, status
                return None, status
            else:
                return None, status
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        if e.code != 404:  # Don't log 404s as errors during specific checks
            print(f"HTTP Error {e.code}: {body}")
        raise
    except urllib.error.URLError:
        # print(f"URL Error: {e.reason}")
        raise


def wait_for_api():
    print("Waiting for Airweave API to be healthy...")
    max_retries = 30
    for i in range(max_retries):
        try:
            _, status = make_request("GET", "/health")
            if status == 200:
                print("Airweave API is healthy.")
                return True
        except Exception:
            pass

        time.sleep(2)
        print(f"Waiting for API... ({i + 1}/{max_retries})")

    print("Error: Airweave API failed to become healthy.")
    return False


def create_collection():
    print("Ensuring default collection exists...")
    try:
        collections, _ = make_request("GET", "/collections")
        # Ensure collections is a list
        if isinstance(collections, list):
            for col in collections:
                if col.get("name") == "Default Collection":
                    print(f"Collection 'Default Collection' already exists (ID: {col['id']})")
                    return col["id"], col["readable_id"]

    except Exception as e:
        print(f"Checking collections: {e}")

    # Create if not found
    try:
        payload = {"name": "Default Collection", "description": "Default collection for bootstrapped sources"}
        data, _ = make_request("POST", "/collections", payload)
        print(f"Created collection 'Default Collection' (ID: {data['id']})")
        return data["id"], data["readable_id"]
    except Exception as e:
        print(f"Error creating collection: {e}")
        return None, None


def create_obsidian_source(readable_collection_id):
    print("Creating Obsidian source connection...")

    try:
        sources, _ = make_request("GET", "/source-connections")
        if isinstance(sources, list):
            for source in sources:
                if source.get("short_name") == "obsidian":
                    print(f"Obsidian source connection already exists (ID: {source['id']})")
                    return source["id"]
    except Exception as e:
        print(f"Warning checking sources: {e}")

    try:
        payload = {
            "name": "Obsidian Vault",
            "short_name": "obsidian",
            "readable_collection_id": readable_collection_id,
            "sync_immediately": True,
            "authentication": {"credentials": {"url": OBSIDIAN_URL, "api_key": OBSIDIAN_API_KEY}},
        }

        print(f"Payload: {json.dumps(payload)}")

        data, _ = make_request("POST", "/source-connections", payload)
        print(f"Created Obsidian source connection (ID: {data['id']})")
        return data["id"]
    except urllib.error.HTTPError as e:
        print(f"Failed to create source (HTTP {e.code})")
        return None
    except Exception as e:
        print(f"Error creating source: {e}")
        return None


if __name__ == "__main__":
    if wait_for_api():
        col_uuid, col_readable_id = create_collection()
        if col_readable_id:
            # SourceConnectionCreate schema expects readable_collection_id
            create_obsidian_source(col_readable_id)
        elif col_uuid:
            # Fallback? The schema says readable_collection_id.
            # In many systems readable_id is the UUID if no specific readable ID is generated.
            create_obsidian_source(str(col_uuid))
