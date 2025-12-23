# Troubleshooting Obsidian Connectivity

This document details the common connectivity issues encountered when integrating Airweave with the Obsidian Local REST API, specifically on macOS environments, and how to resolve them.

## The IPv4 vs IPv6 Port Conflict (3443)

### Symptoms
- Airweave Worker (Docker) syncs successfully.
- Local scripts (e.g., `audit_obsidian_vault.py`) or `curl` commands fail with `404 Not Found`.
- `curl -v https://localhost:3443/vault/` returns `404`.
- `curl -v https://127.0.0.1:3443/vault/` returns `200 OK`.

### Root Cause
On some macOS setups, `localhost` resolves to both `127.0.0.1` (IPv4) and `::1` (IPv6). It is possible to have **different services binding to the same port on different protocols**.

```mermaid
graph TD
    Client[Client (curl/script)]
    Host[MacOS Host]
    
    Client -->|Request to localhost:3443| Host
    Client -->|Request to 127.0.0.1:3443| Host
    
    subgraph HostPorts
        IPv6[IPv6 Interface ::1]
        IPv4[IPv4 Interface 127.0.0.1]
    end
    
    Host -->|localhost resolves to ::1| IPv6
    Host -->|127.0.0.1 direct| IPv4
    
    IPv6 -->|Port 3443| MCP[Wrong Service: Obsidian MCP Plugin]
    IPv4 -->|Port 3443| REST[Correct Service: Obsidian Local REST API]
    
    MCP --x|/vault/ -> 404| Client
    REST -->|/vault/ -> 200| Client
    
    style MCP fill:#ffdddd,stroke:#ff0000
    style REST fill:#ddffdd,stroke:#00aa00
```

In our specific case:
1.  **IPv4 (127.0.0.1:3443)**: The **Obsidian Local REST API** (the correct target) was listening here.
2.  **IPv6 (::1:3443)**: An **Obsidian MCP Plugin** (or another service identifying as "Semantic Notes Vault MCP") was listening here.

The MCP Plugin does not expose the same `/vault/` REST endpoints as the Local REST API, causing 404 errors when tools defaulted to IPv6 resolution for `localhost`.

### Resolution

**Always force IPv4 usage** when communicating with the Obsidian Local REST API on localhost.

#### For Python Scripts
Avoid `localhost` and use `127.0.0.1` explicitly:

```python
# BAD
url = "https://localhost:3443"

# GOOD
url = "https://127.0.0.1:3443"
```

#### For Docker Containers
When running Airweave in Docker on Mac, you must use `host.docker.internal` to reach the host. Docker for Mac internally resolves this to the correct gateway IP (typically IPv4).

Env var configuration:
```bash
OBSIDIAN_URL=http://host.docker.internal:3443
```
*Note: The Local REST API often handles HTTP-to-HTTPS upgrade, but direct HTTPS is safer to configured if the cert is trusted or verify=False is used.*

#### For Curl
Use the IP address:
```bash
curl -k -H "Authorization: Bearer <KEY>" https://127.0.0.1:3443/vault/
```

## "Server Disconnected" or Empty Reply

### Symptoms
- Scripts fail with `Server disconnected without sending a response`.
- `curl` returns `(52) Empty reply from server`.

### Cause
This usually happens when attempting to speak HTTP to an HTTPS port, or vice versa, especially with the self-signed certificates used by the Local REST API.

### Resolution
Ensure the scheme matches the port configuration. The Local REST API typically uses HTTPS on port `27124` (default) or `3443` (custom).

If using `https`, ensure you disable SSL verification in development:
- **Python**: `httpx.AsyncClient(verify=False)`
- **Curl**: `curl -k` or `curl --insecure`

## Useful Debugging Commands

Check what is listening on the port (macOS):
```bash
lsof -i :3443
```
Look for `TCP localhost:3443 (LISTEN)` for IPv4 vs `TCP *:3443 (LISTEN)` for IPv6.

Test specific interfaces:
```bash
# Test IPv4
curl -k -v https://127.0.0.1:3443/

# Test IPv6
curl -k -v "https://[::1]:3443/"
```
