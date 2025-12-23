import asyncio
import os

import httpx

API_URL = "http://localhost:8001"
OBSIDIAN_URL = os.environ.get("OBSIDIAN_URL", "http://host.docker.internal:3443")
OBSIDIAN_API_KEY = os.environ.get("OBSIDIAN_API_KEY", "-KSVVJEyZYEO1vhGiW118uJymdw472ERlMqWM9UF6CU")


async def wait_for_api(max_retries=30):
    """Wait for API to be healthy."""
    async with httpx.AsyncClient() as client:
        for i in range(max_retries):
            try:
                response = await client.get(f"{API_URL.replace('/api/v1', '')}/health")
                if response.status_code == 200:
                    print("API is healthy!")
                    return True
            except Exception:
                pass
            print(f"Waiting for API... ({i + 1}/{max_retries})")
            await asyncio.sleep(2)
    return False


async def bootstrap():
    """Bootstrap organization, collection, and Obsidian source."""
    if not await wait_for_api():
        print("API failed to become health. Exiting.")
        return

    async with httpx.AsyncClient() as client:
        # 1. Get or create organization
        try:
            org_response = await client.get(f"{API_URL}/organizations")
            orgs = org_response.json()
            if orgs:
                org_id = orgs[0]["id"]
                print(f"Using existing organization: {org_id}")
            else:
                # Need to use the special bootstrap endpoint if it exists, or just create one
                # Note: creating org usually happens during signup, but locally we might need it
                print("No organizations found. Attempting to create one...")
                create_org_response = await client.post(
                    f"{API_URL}/organizations",
                    json={"name": "Default Organization", "description": "Auto-generated for local dev"},
                )
                if create_org_response.status_code != 200:
                    print(f"Failed to create organization: {create_org_response.text}")
                    return
                org_id = create_org_response.json()["id"]
                print(f"Created organization: {org_id}")
        except Exception as e:
            print(f"Error getting/creating organization: {e}")
            return

        # 2. Get or create collection
        try:
            coll_response = await client.get(f"{API_URL}/collections")
            colls = coll_response.json()
            if colls:
                coll_id = colls[0]["id"]
                print(f"Using existing collection: {coll_id}")
            else:
                print("No collections found. Creating one...")
                create_coll_response = await client.post(
                    f"{API_URL}/collections",
                    json={
                        "name": "Default Collection",
                        "description": "Auto-generated",
                        "organization_id": org_id,
                        "vector_size": 384,  # miniLM
                    },
                )
                if create_coll_response.status_code != 200:
                    print(f"Failed to create collection: {create_coll_response.text}")
                    return
                coll_id = create_coll_response.json()["id"]
                print(f"Created collection: {coll_id}")
        except Exception as e:
            print(f"Error getting/creating collection: {e}")
            return

        # 3. Create Obsidian source connection
        try:
            # Check if Obsidian source already exists
            conn_response = await client.get(f"{API_URL}/source-connections")
            conns = conn_response.json()
            existing_conn = next((c for c in conns if c["short_name"] == "obsidian"), None)

            if existing_conn:
                print(f"Obsidian connection already exists: {existing_conn['id']}")
                conn_id = existing_conn["id"]
            else:
                print("Creating Obsidian source connection...")
                create_conn_payload = {
                    "short_name": "obsidian",
                    "organization_id": org_id,
                    "collection_id": coll_id,
                    "auth_method": "direct",
                    "credentials": {"url": OBSIDIAN_URL, "api_key": OBSIDIAN_API_KEY},
                    "config": {"batch_size": 10},
                }
                create_conn_response = await client.post(f"{API_URL}/source-connections", json=create_conn_payload)
                if create_conn_response.status_code != 200:
                    print(f"Failed to create Obsidian connection: {create_conn_response.text}")
                    # If it failed because of validation, maybe we need to fix the URL
                    if "validation" in create_conn_response.text.lower():
                        print("Validation failed. Trying with host.docker.internal if not already...")

                create_conn_json = create_conn_response.json()
                conn_id = create_conn_json["id"]
                print(f"Created Obsidian connection: {conn_id}")

            print(f"\nSUCCESS! Obsidian Source Connection ID: {conn_id}")
            print(f"Trigger sync with: curl -X POST {API_URL}/source-connections/{conn_id}/sync")

        except Exception as e:
            print(f"Error creating Obsidian connection: {e}")
            return


if __name__ == "__main__":
    asyncio.run(bootstrap())
