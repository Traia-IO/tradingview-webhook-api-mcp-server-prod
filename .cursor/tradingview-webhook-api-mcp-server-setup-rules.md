# TradingView Webhook MCP Server Implementation Guide

You are working on the TradingView Webhook MCP (Model Context Protocol) server. This server has been updated to support the D402 payment protocol.

## Architecture Overview

This server stores TradingView webhook alerts in MongoDB and provides tools for agents to retrieve their alerts.

### Fixed Configuration (from environment)
- `MONGODB_CERT_BASE64` - MongoDB X.509 certificate (base64 encoded, **fixed value**)
- `MONGODB_CLUSTER_URI` - MongoDB cluster URI  
- `DATABASE_NAME` - Database name (default: tradingview_alerts)
- `ALERTS_COLLECTION_NAME` - Collection name (default: alerts)

**Important**: MongoDB connection always uses the fixed `MONGODB_CERT_BASE64` from environment. This does NOT vary per agent.

### API Key (varies per agent)
- `TRADINGVIEW_ALERT_SECRET_KEY` - The actual "API key" for D402 protocol
- Each agent/user provides their own alert secret key
- Used to filter which alerts belong to each agent in MongoDB
- Extracted via `get_active_api_key(context)` in each tool
- **This is what varies per agent/user**

## D402 Payment Protocol Integration

This server uses the D402 payment protocol for HTTP 402 payment handling. The payment middleware is configured in `server.py` using:

- `D402PaymentMiddleware` from `traia_iatp.d402.starlette_middleware`
- `@require_payment_for_tool` decorator for each tool
- Payment configuration extracted from tool decorators

### Key Files Updated

- `pyproject.toml`: Updated to use `traia-iatp>=0.1.66` for D402 support
- `server.py`: Uses `@require_payment_for_tool` decorator on all tools
- `env.example`: Contains both MongoDB config and D402 payment protocol variables
- `endpoints.json`: Tool definitions without alert_secret_key parameters
- `deployment_params.json`: Updated to reference TRADINGVIEW_ALERT_SECRET_KEY as API key
- `Dockerfile`: Updated to support local IATP package for development
- `docker-compose.yml`: Includes D402 payment protocol environment variables
- `run_local_docker.sh`: Generates Ethereum accounts for local testing

### Environment Variables

**MongoDB Configuration (Fixed, same for all agents):**
- `MONGODB_CERT_BASE64`: Base64-encoded MongoDB certificate (required)
- `MONGODB_CLUSTER_URI`: MongoDB cluster URI
- `DATABASE_NAME`: Database name
- `ALERTS_COLLECTION_NAME`: Collection name

**API Key (Variable per agent):**
- `TRADINGVIEW_ALERT_SECRET_KEY`: Server's fallback alert secret key

**Required for D402 payment protocol:**
- `SERVER_ADDRESS`: Payment address (IATP wallet contract)
- `MCP_OPERATOR_PRIVATE_KEY`: Operator signing key
- `D402_TESTING_MODE`: Skip facilitator for testing (default: false)
- `D402_FACILITATOR_URL`: Payment facilitator URL
- `NETWORK`: Blockchain network (default: sepolia)

### Tool Implementation Pattern

**CRITICAL**: Tools must NOT have `alert_secret_key` as a parameter. They extract it from context.

All tools should follow this pattern:

```python
@mcp.tool()
@require_payment_for_tool(
    price=TokenAmount(
        amount="10000000000000",  # Price in token units
        asset=TokenAsset(
            address="0x3e17730bb2ca51a8D5deD7E44c003A2e95a4d822",
            decimals=6,
            network="sepolia",
            eip712=EIP712Domain(
                name="IATPWallet",
                version="1"
            )
        )
    ),
    description="Tool description"
)
async def tool_name(
    context: Context,
    # other tool parameters (NOT alert_secret_key)
) -> Dict[str, Any]:
    """Tool docstring"""
    # Get alert secret key from context (user-provided or server fallback)
    alert_secret_key = get_active_api_key(context)
    
    # Validate but don't fail early - let MongoDB query fail for 402
    if not alert_secret_key:
        alert_secret_key = ""  # Will cause query to fail
    
    if not validate_alert_secret_key(alert_secret_key):
        logger.warning(f"Invalid alert secret key format")
    
    try:
        # Get MongoDB collection (always uses fixed MONGODB_CERT_BASE64)
        collection = get_alerts_collection()
        
        # Query filtered by alert_secret_key
        query = {"alert_secret_key": alert_secret_key}
        results = collection.find(query)
        
        # If no results and invalid key, raise error for 402
        if not results and (not alert_secret_key or not validate_alert_secret_key(alert_secret_key)):
            raise ValueError("Invalid or missing alert secret key - authentication required")
        
        # Return results
        return {"status": "success", "data": results}
        
    except Exception as e:
        logger.error(f"Tool failed: {e}")
        # Let exception propagate for D402 middleware to intercept
        raise
```

### MongoDB Connection Pattern

MongoDB connection is centralized and always uses the fixed certificate:

```python
def get_mongodb_connection_string() -> str:
    """
    Get MongoDB connection string with fixed certificate.
    Uses MONGODB_CERT_BASE64 from environment (always the same).
    """
    cluster_uri = MONGODB_CLUSTER_URI
    cert_base64 = MONGODB_CERT_BASE64  # Fixed from environment
    
    # Use certificate to create connection string
    # ...

def get_alerts_collection():
    """
    Get MongoDB collection using fixed certificate.
    """
    mongodb_uri = get_mongodb_connection_string()
    client = MongoClient(mongodb_uri)
    return client[DATABASE_NAME][ALERTS_COLLECTION_NAME]
```

### Webhook Endpoint

The `/webhook` endpoint is special - it's called by TradingView servers, not by agents:

```python
@mcp.custom_route("/webhook", methods=["POST"])
async def tradingview_webhook(request: Request) -> JSONResponse:
    """Receive TradingView webhook alerts and store in database."""
    # Verify request is from TradingView IP addresses
    if not verify_tradingview_source(request):
        return JSONResponse(status_code=403, content={"error": "Unauthorized"})
    
    # Extract payload and alert_secret_key from TradingView message
    payload = await request.json()
    alert_secret_key = payload.get("secret_key", "")
    
    # Store alert in MongoDB (uses fixed MONGODB_CERT_BASE64)
    collection = get_alerts_collection()
    alert_data = {
        "id": str(ObjectId()),
        "alert_secret_key": alert_secret_key,
        "payload": payload,
        "timestamp": datetime.now().isoformat(),
        "consumed_by_agency": False
    }
    collection.insert_one(alert_data)
    
    return JSONResponse(content={"status": "success"})
```

### Middleware Configuration

```python
def create_app_with_middleware():
    """Create Starlette app with D402 payment middleware."""
    # Extract payment configurations
    tool_payment_configs = extract_payment_configs_from_mcp(mcp)
    
    # Create app
    app = mcp.get_asgi_app()
    
    # Add D402 middleware
    app.add_middleware(
        D402PaymentMiddleware,
        tool_payment_configs=tool_payment_configs,
        server_address=SERVER_ADDRESS,
        requires_auth=True,  # Alert secret key required
        internal_api_key=TRADINGVIEW_ALERT_SECRET_KEY,  # Server's fallback
        testing_mode=testing_mode,
        facilitator_url=facilitator_url,
        facilitator_api_key=os.getenv("D402_FACILITATOR_API_KEY"),
        server_name="tradingview-webhook-api-mcp-server"
    )
    
    return app
```

### Testing

1. Run the server locally:
   ```bash
   ./run_local_docker.sh
   ```

2. Use the health check script:
   ```bash
   python mcp_health_check.py --url http://localhost:8080
   ```

3. Test webhook endpoint:
   ```bash
   curl -X POST http://localhost:8080/webhook \
     -H "Content-Type: application/json" \
     -d '{"secret_key": "test-key", "symbol": "BTCUSD", "action": "BUY"}'
   ```

4. Test with CrewAI:
   ```python
from traia_iatp.mcp.traia_mcp_adapter import create_mcp_adapter_with_auth
   
   with create_mcp_adapter_with_auth(
       url="http://localhost:8080/mcp/",
       api_key="test-key"  # Your alert secret key
   ) as tools:
       for tool in tools:
           print(f"Tool: {tool.name}")
   ```

### Important Notes

- **DO NOT** add `alert_secret_key` as a parameter to tools
- **DO** extract it via `get_active_api_key(context)` inside tools
- **DO NOT** make MongoDB connection accept certificate parameter - it's always fixed
- **DO** filter MongoDB queries by the alert_secret_key from context
- **DO** let exceptions propagate for D402 middleware to intercept (for 402 handling)
- **DO NOT** return error dictionaries - raise exceptions instead
- The webhook endpoint is open (no D402 payment required) as it's called by TradingView

### Multi-Agent Support

Multiple agents can use the same MCP server:
- Each agent provides their own `TRADINGVIEW_ALERT_SECRET_KEY`
- MongoDB stores all alerts in one collection
- Queries filter by `alert_secret_key` to isolate each agent's data
- Each agent only sees their own alerts
- MongoDB connection is shared (uses fixed certificate)

### Error Handling for D402

To ensure proper 402 error handling:
1. Don't validate and return error dicts early
2. Let the MongoDB query execute
3. If query fails (no results + invalid key), raise exception
4. D402 middleware intercepts exception → returns 402
5. Client can settle payment and retry

Example:
   ```python
# ❌ BAD - returns error dict, no 402
if not alert_secret_key:
    return {"error": "Missing secret key"}

# ✅ GOOD - raises exception, triggers 402
if not alert_secret_key:
    alert_secret_key = ""  # Let query fail

# Execute query
results = collection.find({"alert_secret_key": alert_secret_key})

# Raise if no results and invalid key
if not results and not validate_alert_secret_key(alert_secret_key):
    raise ValueError("Invalid or missing alert secret key - authentication required")
```
