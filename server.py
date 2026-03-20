#!/usr/bin/env python3
"""
TradingView Webhook MCP Server - FastMCP with D402 Transport Wrapper

Uses FastMCP from official MCP SDK with D402MCPTransport wrapper for HTTP 402.

Architecture:
- FastMCP for tool decorators and Context objects
- D402MCPTransport wraps the /mcp route for HTTP 402 interception
- Proper HTTP 402 status codes (not JSON-RPC wrapped)

Environment Variables:
- MONGODB_CLUSTER_URI: MongoDB Atlas cluster URI
- DATABASE_NAME: Database name (default: tradingview_alerts)
- ALERTS_COLLECTION_NAME: Collection name (default: alerts)
- MONGODB_CERT_BASE64: MongoDB X.509 certificate (base64 encoded) - for MongoDB connection
- TRADINGVIEW_ALERT_SECRET_KEY: Server's internal API key (for D402 auth when clients pay)
- SERVER_ADDRESS: Payment address (IATP wallet contract)
- MCP_OPERATOR_PRIVATE_KEY: Operator signing key
- D402_TESTING_MODE: Skip facilitator (default: true)
"""

import logging
import os
import json
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from uuid import uuid4

from dotenv import load_dotenv
import uvicorn

load_dotenv()

# Configure logging
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('tradingview-webhook-mcp')

# FastMCP from official SDK
from mcp.server.fastmcp import FastMCP, Context
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

# D402 payment protocol - using Starlette middleware
from traia_iatp.d402.starlette_middleware import D402PaymentMiddleware
from traia_iatp.d402.mcp_middleware import require_payment_for_tool, get_active_api_key
from traia_iatp.d402.payment_introspection import extract_payment_configs_from_mcp
from traia_iatp.d402.types import TokenAmount, TokenAsset, EIP712Domain

# Third-party imports
from pymongo import MongoClient
from bson import ObjectId


# Configuration
STAGE = os.getenv("STAGE", "MAINNET").upper()
PORT = int(os.getenv("PORT", "8080"))
SERVER_ADDRESS = os.getenv("SERVER_ADDRESS")
if not SERVER_ADDRESS:
    raise ValueError("SERVER_ADDRESS required for payment protocol")

# MongoDB Configuration (fixed values - not API keys)
# These are loaded from environment at server startup
MONGODB_CLUSTER_URI = os.getenv("MONGODB_CLUSTER_URI", "traia-iatp-cluster.yzwjvgd.mongodb.net")
DATABASE_NAME = os.getenv("DATABASE_NAME", "tradingview_alerts")
ALERTS_COLLECTION_NAME = os.getenv("ALERTS_COLLECTION_NAME", "alerts")
MONGODB_CERT_BASE64 = os.getenv("MONGODB_CERT_BASE64")  # Fixed MongoDB certificate (always used)

if not MONGODB_CERT_BASE64:
    logger.warning(f"⚠️  MONGODB_CERT_BASE64 not set - MongoDB connection will fail")

# TradingView Alert Secret Key (this is the "API key" for D402)
# Users/agents provide their own alert_secret_key to filter their alerts
# Server's fallback alert secret key (for internal operations)
TRADINGVIEW_ALERT_SECRET_KEY = os.getenv("TRADINGVIEW_ALERT_SECRET_KEY")
if not TRADINGVIEW_ALERT_SECRET_KEY:
    logger.warning(f"⚠️  TRADINGVIEW_ALERT_SECRET_KEY not set - payment required for all requests")

logger.info("="*80)
logger.info(f"TradingView Webhook MCP Server (FastMCP + D402 Wrapper)")
logger.info(f"Database: {DATABASE_NAME}.{ALERTS_COLLECTION_NAME}")
logger.info(f"Cluster: {MONGODB_CLUSTER_URI}")
logger.info(f"Payment: {SERVER_ADDRESS}")
logger.info(f"MongoDB Cert: {'✅ (fixed)' if MONGODB_CERT_BASE64 else '❌ Not configured'}")
logger.info(f"Alert Secret Key: {'✅ (fallback)' if TRADINGVIEW_ALERT_SECRET_KEY else '❌ Payment required (user must provide)'}")
logger.info("="*80)

# Create FastMCP server
mcp = FastMCP("TradingView Webhook MCP Server", host="0.0.0.0")

logger.info(f"✅ FastMCP server created")

# TradingView IP addresses for webhook verification
TRADINGVIEW_IP_ADDRESSES = {
    "52.89.214.238",
    "34.212.75.30", 
    "54.218.53.128",
    "52.32.178.7",
    "169.254.169.126"
}

def verify_tradingview_source(request: Request) -> bool:
    """
    Verify that the request is coming from TradingView servers.
    
    Args:
        request: The incoming HTTP request
        
    Returns:
        True if request appears to be from TradingView, False otherwise
    """
    try:
        # Get client IP address
        client_ip = request.client.host
        
        # Check if IP is in TradingView's allowlist
        if client_ip in TRADINGVIEW_IP_ADDRESSES:
            logger.info("Request from verified TradingView IP: {}".format(client_ip))
            return True

        logger.warning("Request from unverified IP address: {}".format(client_ip))
        return False
        
    except Exception as e:
        logger.error("Error verifying TradingView source: {}".format(e))
        return False

def get_mongodb_connection_string() -> str:
    """
    Get MongoDB connection string with X.509 certificate authentication.
    Uses the fixed MONGODB_CERT_BASE64 from environment.
    
    Returns:
        MongoDB connection string for Atlas or local MongoDB
    """
    cluster_uri = MONGODB_CLUSTER_URI
    
    # Use fixed MongoDB certificate from environment
    cert_base64 = MONGODB_CERT_BASE64
    if cert_base64:
        try:
            import base64
            import tempfile
            
            # Decode the base64 certificate and write to temporary file
            cert_data = base64.b64decode(cert_base64)
            with tempfile.NamedTemporaryFile(mode='wb', suffix='.pem', delete=False) as f:
                f.write(cert_data)
                cert_file = f.name
            
            logger.info("Using base64-encoded X.509 certificate authentication for MongoDB Atlas")
            # Extract just the cluster hostname without query parameters
            cluster_host = cluster_uri.split('?')[0]
            return f"mongodb+srv://{cluster_host}?authSource=$external&authMechanism=MONGODB-X509&tls=true&tlsCertificateKeyFile={cert_file}&retryWrites=true&w=majority&appName=Traia-IATP-Cluster"
            
        except Exception as e:
            logger.error(f"Failed to decode base64 certificate: {e}")
            # Continue to try other authentication methods
    
    # Try X.509 certificate file authentication for MongoDB Atlas
    cert_file = os.getenv("MONGODB_X509_CERT_FILE")
    if cert_file and os.path.exists(cert_file):
        logger.info("Using X.509 certificate file authentication for MongoDB Atlas")
        # Extract just the cluster hostname without query parameters
        cluster_host = cluster_uri.split('?')[0]
        return f"mongodb+srv://{cluster_host}?authSource=$external&authMechanism=MONGODB-X509&tls=true&tlsCertificateKeyFile={cert_file}&retryWrites=true&w=majority&appName=Traia-IATP-Cluster"
    
    # Try username/password authentication for MongoDB Atlas
    mongodb_user = os.getenv("MONGODB_USER")
    mongodb_password = os.getenv("MONGODB_PASSWORD")
    
    if mongodb_user and mongodb_password:
        logger.info("Using username/password authentication for MongoDB Atlas")
        return f"mongodb+srv://{mongodb_user}:{mongodb_password}@{cluster_uri}?retryWrites=true&w=majority&appName=Traia-IATP-Cluster"
    
    # Fallback to local MongoDB
    logger.info("Using local MongoDB connection")
    return os.getenv("MONGODB_URI", "mongodb://localhost:27017")


def get_alerts_collection():
    """
    Get MongoDB collection, initializing connection with fixed certificate.
    Uses the MONGODB_CERT_BASE64 from environment (always the same).
    
    Returns:
        MongoDB collection for alerts
    
    Raises:
        RuntimeError: If MongoDB connection fails
    """
    try:
        mongodb_uri = get_mongodb_connection_string()
        logger.info("Initializing MongoDB connection...")
        client = MongoClient(mongodb_uri, serverSelectionTimeoutMS=5000)
        db = client[DATABASE_NAME]
        alerts_collection = db[ALERTS_COLLECTION_NAME]
        
        logger.info("Connected to MongoDB: {}".format(DATABASE_NAME))
        logger.info("Collection: {}".format(ALERTS_COLLECTION_NAME))
        logger.info("Connection URI: {}".format(mongodb_uri.split('@')[0] + '@***'))  # Hide credentials in logs
        
        return alerts_collection
    except Exception as e:
        logger.error("Failed to connect to MongoDB: {}".format(e))
        logger.error("TradingView MCP Server requires MongoDB connection to function properly")
        logger.error("Please ensure MongoDB is running and accessible")
        raise RuntimeError(
            "MongoDB connection failed. Error: {}. Please check your MongoDB configuration.".format(str(e))
        )


# D402 Payment Middleware
# The HTTP 402 payment protocol middleware is already configured in the server initialization.
# It's imported from traia_iatp.d402.mcp_middleware and auto-detects configuration from:
# - PAYMENT_ADDRESS or EVM_ADDRESS: Where to receive payments
# - EVM_NETWORK: Blockchain network (default: base-sepolia)
# - DEFAULT_PRICE_USD: Price per request (default: $0.001)
# - TRADINGVIEW_ALERT_SECRET_KEY: Server's internal API key (used when clients pay via D402)
#
# All payment verification logic is handled by the traia_iatp.d402 module.
# No custom implementation needed!

# Add health check endpoint
@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    """Health check endpoint for container orchestration."""
    mongo_status = "unknown"
    try:
        # Try to connect to MongoDB to check status
        if MONGODB_CERT_BASE64:
            test_collection = get_alerts_collection()
            if test_collection is not None:
                mongo_status = "connected"
        else:
            mongo_status = "no_cert"
    except Exception as e:
        mongo_status = f"error: {str(e)[:50]}"
    
    return JSONResponse(
        content={
            "status": "healthy",
            "service": "tradingview-webhook-mcp-server",
            "timestamp": datetime.now().isoformat(),
            "mongodb": mongo_status,
            "stage": STAGE
        }
    )

# Add webhook endpoint for receiving TradingView alerts - called by TradingView servers
@mcp.custom_route("/webhook", methods=["POST"])
async def tradingview_webhook(request: Request) -> JSONResponse:
    """Receive TradingView webhook alerts and store them in database."""
    try:
        # Verify that the request is coming from TradingView servers
        if not verify_tradingview_source(request):
            logger.warning("Webhook request from unverified source - rejecting")
            return JSONResponse(
                status_code=403,
                content={"error": "Unauthorized: Request not from TradingView servers"}
            )

        # Extract secret key from JSON payload and create/get alert key
        payload = await request.json()
        logger.info("Received TradingView webhook: {}".format(json.dumps(payload, indent=2)))
        
        # Extract secret_key from payload  - the webhook creator puts this to identify the alerts within the mcp db
        alert_secret_key = payload.get("secret_key", "")
        
        # Validate secret key format
        if not alert_secret_key or not isinstance(alert_secret_key, str):
            logger.error("Invalid secret key: Secret key is required and must be a non-empty string")
            return JSONResponse(
                status_code=400,
                content={"error": "Invalid secret key: Secret key is required and must be a non-empty string"}
            )
        
        # Validate payload structure
        if not isinstance(payload, dict):
            return JSONResponse(
                status_code=400,
                content={"error": "Invalid payload format"}
            )

        # Extract alert data
        alert_data = {
            "id": str(ObjectId()),
            "symbol": payload.get("symbol", ""),
            "strategy": payload.get("strategy", ""),
            "action": payload.get("action", ""),
            "payload": payload,
            "timestamp": datetime.now().isoformat(),
            "alert_secret_key": alert_secret_key,
            "consumed_by_agency": False,
            "consumed_by_agency_at": None,
        }
        
        # For webhook (TradingView calling us), use fixed MongoDB cert
        alerts_collection = get_alerts_collection()

        if alerts_collection is None:
            logger.warning("MongoDB not connected, alert not stored")
            return JSONResponse(
                status_code=500,
                content={"error": "MongoDB not connected, alert not stored"}
            )

        result = alerts_collection.insert_one(alert_data)
        alert_data["id"] = str(result.inserted_id)
        logger.info("Alert stored with ID: {}".format(result.inserted_id))
        
        return JSONResponse(
            content={
                "status": "success",
                "message": "Alert received and stored",
                "timestamp": alert_data["timestamp"]
            }
        )
        
    except Exception as e:
        logger.error("Error processing webhook: {}".format(e))
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error: {}".format(str(e))}
    )


def clean_alert(alert: Dict[str, Any]) -> Dict[str, Any]:
    """
    Clean alert by extracting payload and removing sensitive data.
    
    Args:
        alert: Full alert document from MongoDB
        
    Returns:
        Cleaned alert with only payload fields and essential metadata
    """
    # DEBUG: Log raw alert structure
    logger.info(f"RAW ALERT FROM MONGODB: {alert}")
    
    # Convert MongoDB _id to string if present
    alert_id = None
    if "_id" in alert:
        alert_id = str(alert["_id"])
    elif "id" in alert and isinstance(alert["id"], ObjectId):
        alert_id = str(alert["id"])
    
    # Get payload and remove secret_key
    payload = alert.get("payload", {}).copy() if alert.get("payload") else {}
    logger.info(f"PAYLOAD EXTRACTED: {payload}")
    payload.pop("secret_key", None)
    
    # Build cleaned alert with essential metadata + payload
    cleaned_alert = {
        "id": alert_id,
        "timestamp": alert.get("timestamp"),
        "symbol": alert.get("symbol"),
        "strategy": alert.get("strategy"),
        "action": alert.get("action"),
        **payload  # Merge cleaned payload fields
    }
    
    return cleaned_alert


def clean_alerts(alerts: list) -> list:
    """
    Clean a list of alerts.
    
    Args:
        alerts: List of alert documents from MongoDB
        
    Returns:
        List of cleaned alerts
    """
    return [clean_alert(alert) for alert in alerts]


def validate_alert_secret_key(secret_key: str) -> bool:
    """
    Validate that an alert secret key is properly formatted.
    
    Args:
        secret_key: The secret key to validate
        
    Returns:
        True if valid, False otherwise
    """
    # Check that it is 8-32 chars, contains no spaces, and is not empty
    if (
        not isinstance(secret_key, str)
        or len(secret_key.strip()) == 0  # Must not be empty or only spaces
        or len(secret_key) < 8
        or len(secret_key) > 100
        or " " in secret_key  # No spaces allowed
        or not any(c.isalnum() for c in secret_key)  # Must contain at least one letter or digit
    ):
        return False
    return True
    

@mcp.tool()
@require_payment_for_tool(
    price=TokenAmount(
        amount="10",  # 1e-05 tokens
        asset=TokenAsset(
            address="0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
            decimals=6,
            network="arbitrum_one",
            eip712=EIP712Domain(
                name="IATPWallet",
                version="1"
            )
        )
    ),
    description="Get all stored trading alerts for the authenticated user with pagination"
)
async def get_stored_alerts(
    context: Context,
    limit: int = 100,
    offset: int = 0
) -> Dict[str, Any]:
    """
    Get all stored trading alerts for the authenticated user with pagination.
    Requires alert secret key authentication (via payment or API key).
    
    Args:
        context: MCP context (injected automatically)
        limit: Maximum number of alerts to return
        offset: Number of alerts to skip
        
    Returns:
        Dictionary with alerts data
    """
    # Get alert secret key (user-provided or server fallback)
    # This is the "API key" that identifies which alerts belong to this user/agent
    alert_secret_key = get_active_api_key(context)
    
    # Validate the alert secret key - but don't fail yet, let MongoDB call fail for 402
    if not alert_secret_key:
        alert_secret_key = ""  # Will cause MongoDB query to return no results, triggering 402
    
    if not validate_alert_secret_key(alert_secret_key):
        # Invalid format - this will cause the query to fail, triggering 402
        logger.warning(f"Invalid alert secret key format: {alert_secret_key[:20] if alert_secret_key else '(empty)'}")
    
    try:
        # Initialize MongoDB connection with fixed certificate
        collection = get_alerts_collection()
        
        # Build query filter for this secret key
        # If secret key is invalid/empty, this will return no results
        query_filter = {"alert_secret_key": alert_secret_key}
        
        # Get total count for this secret key
        total_count = collection.count_documents(query_filter)
        
        # If no alerts found and secret key is invalid, raise error for 402
        if total_count == 0 and (not alert_secret_key or not validate_alert_secret_key(alert_secret_key)):
            raise ValueError("Invalid or missing alert secret key - authentication required")
        
        # Get alerts with pagination for this secret key
        cursor = collection.find(query_filter).sort("timestamp", -1).skip(offset).limit(limit)
        alerts = list(cursor)
        
        # Clean alerts using centralized function
        cleaned_alerts = clean_alerts(alerts)
        
        return {
            "status": "success",
            "alerts": cleaned_alerts,
            "total_count": total_count,
            "returned_count": len(cleaned_alerts),
            "limit": limit,
            "offset": offset
        }
        
    except Exception as e:
        logger.error(f"Failed to retrieve alerts: {e}")
        # Let exception propagate for D402 middleware to intercept
        raise


@mcp.tool()
@require_payment_for_tool(
    price=TokenAmount(
        amount="10",  # 1e-05 tokens
        asset=TokenAsset(
            address="0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
            decimals=6,
            network="arbitrum_one",
            eip712=EIP712Domain(
                name="IATPWallet",
                version="1"
            )
        )
    ),
    description="Get the latest (most recent) alert for the authenticated user"
)
async def get_alert(
    context: Context
) -> Dict[str, Any]:
    """
    Get the latest (most recent) alert for the authenticated user.
    Requires alert secret key authentication (via payment or API key).
    
    Args:
        context: MCP context (injected automatically)
        
    Returns:
        Dictionary with the latest alert data
    """
    # Get alert secret key (user-provided or server fallback)
    alert_secret_key = get_active_api_key(context)
    
    # Validate the alert secret key - but don't fail yet, let MongoDB call fail for 402
    if not alert_secret_key:
        alert_secret_key = ""  # Will cause MongoDB query to return no results, triggering 402
    
    if not validate_alert_secret_key(alert_secret_key):
        logger.warning(f"Invalid alert secret key format: {alert_secret_key[:20] if alert_secret_key else '(empty)'}")
    
    try:
        # Initialize MongoDB connection with fixed certificate
        collection = get_alerts_collection()
        
        # Get the latest alert for this secret key (sorted by timestamp desc)
        alert = collection.find_one(
            {"alert_secret_key": alert_secret_key},
            sort=[("timestamp", -1)]
        )
        
        if alert:
            # Clean alert using centralized function
            cleaned_alert = clean_alert(alert)
            return {
                "status": "success",
                "alert": cleaned_alert
            }
        else:
            # No alerts found - if secret key is invalid, raise error for 402
            if not alert_secret_key or not validate_alert_secret_key(alert_secret_key):
                raise ValueError("Invalid or missing alert secret key - authentication required")
            return {"error": "No alerts found for this secret key"}
            
    except Exception as e:
        logger.error(f"Failed to retrieve latest alert: {e}")
        # Let exception propagate for D402 middleware to intercept
        raise



@mcp.tool()
@require_payment_for_tool(
    price=TokenAmount(
        amount="10",  # 1e-05 tokens
        asset=TokenAsset(
            address="0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
            decimals=6,
            network="arbitrum_one",
            eip712=EIP712Domain(
                name="IATPWallet",
                version="1"
            )
        )
    ),
    description="Get new alerts that haven't been consumed by agency yet"
)
async def get_new_alerts(
    context: Context,
    limit: int = 100
) -> Dict[str, Any]:
    """
    Get new alerts that haven't been consumed by agency yet for the authenticated user.
    Marks the returned alerts as consumed by agency.
    Requires alert secret key authentication (via payment or API key).
    
    Args:
        context: MCP context (injected automatically)
        limit: Maximum number of new alerts to return
        
    Returns:
        Dictionary with new alerts data
    """
    # Get alert secret key (user-provided or server fallback)
    alert_secret_key = get_active_api_key(context)
    
    # Validate the alert secret key - but don't fail yet, let MongoDB call fail for 402
    if not alert_secret_key:
        alert_secret_key = ""  # Will cause MongoDB query to return no results, triggering 402
    
    if not validate_alert_secret_key(alert_secret_key):
        logger.warning(f"Invalid alert secret key format: {alert_secret_key[:20] if alert_secret_key else '(empty)'}")
    
    try:
        # Initialize MongoDB connection with fixed certificate
        collection = get_alerts_collection()
        
        # Build query filter for unconsumed alerts for this secret key
        query_filter = {
            "alert_secret_key": alert_secret_key,
            "consumed_by_agency": False
        }
        
        # Get unconsumed alerts
        cursor = collection.find(query_filter).sort("timestamp", -1).limit(limit)
        alerts = list(cursor)
        
        if not alerts:
            # No alerts found - if secret key is invalid, raise error for 402
            if not alert_secret_key or not validate_alert_secret_key(alert_secret_key):
                raise ValueError("Invalid or missing alert secret key - authentication required")
            return {
                "status": "success",
                "alerts": [],
                "count": 0,
                "message": "No new alerts available"
            }
        
        # Mark alerts as consumed by agency
        alert_ids = [alert["id"] for alert in alerts]
        update_result = collection.update_many(
            {"id": {"$in": alert_ids}},
            {"$set": {"consumed_by_agency": True, "consumed_by_agency_at": datetime.now().isoformat()}}
        )
        
        # Clean alerts using centralized function
        cleaned_alerts = clean_alerts(alerts)
        
        return {
            "status": "success",
            "alerts": cleaned_alerts,
            "count": len(cleaned_alerts),
            "consumed_by_agency": update_result.modified_count,
            "message": "Retrieved {} new alerts and marked as consumed".format(len(cleaned_alerts))
        }
        
    except Exception as e:
        logger.error(f"Failed to retrieve new alerts: {e}")
        # Let exception propagate for D402 middleware to intercept
        raise 

@mcp.tool()
@require_payment_for_tool(
    price=TokenAmount(
        amount="10",  # 1e-05 tokens
        asset=TokenAsset(
            address="0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
            decimals=6,
            network="arbitrum_one",
            eip712=EIP712Domain(
                name="IATPWallet",
                version="1"
            )
        )
    ),
    description="Get information about the TradingView Webhook MCP service"
)
async def get_api_info(context: Context) -> Dict[str, Any]:
    """
    Get information about the TradingView Webhook MCP service.
    Requires alert secret key authentication (via payment or API key).
    
    Args:
        context: MCP context (injected automatically)
    
    Returns:
        Dictionary containing API information and status
    """
    # Get alert secret key (user-provided or server fallback)
    alert_secret_key = get_active_api_key(context)
    
    # Check authentication status
    auth_status = "not authenticated"
    if alert_secret_key and validate_alert_secret_key(alert_secret_key):
        auth_status = "authenticated"
    
    # Check MongoDB status
    db_status = "unknown"
    try:
        test_collection = get_alerts_collection()
        if test_collection is not None:
            db_status = "connected"
    except Exception as e:
        logger.debug(f"MongoDB check failed: {e}")
        db_status = f"error: {str(e)[:50]}"
    
    return {
        "status": "ready",
        "auth_status": auth_status,
        "api_name": "TradingView Webhook MCP Server",
        "description": "MCP server for receiving TradingView webhook alerts, storing them in MongoDB, and providing data retrieval endpoints with D402 payment protocol",
        "webhook_endpoint": "/webhook",
        "authentication": "Alert secret key via payment or API key",
        "database": f"{DATABASE_NAME}.{ALERTS_COLLECTION_NAME}",
        "database_status": db_status,
        "available_tools": [
            "get_stored_alerts",
            "get_alert",
            "get_new_alerts",
            "get_api_info"
        ],
        "webhook_features": [
            "Receive TradingView alerts via POST /webhook",
            "Store alerts in MongoDB with full payload",
            "Alert secret keys for filtering user-specific alerts",
            "Retrieve alerts using secret keys",
            "Track consumed/unconsumed alerts"
        ],
        "access_model": "Payment-based or API key (alert secret key) for data retrieval"
    }


def create_app_with_middleware():
    """
    Create Starlette app with D402 payment middleware.
    
    Strategy:
    1. Get FastMCP's Starlette app via streamable_http_app()
    2. Extract payment configs from @require_payment_for_tool decorators
    3. Add Starlette middleware with extracted configs
    4. Single source of truth - no duplication!
    """
    logger.info("🔧 Creating FastMCP app with middleware...")
    
    # Get FastMCP's Starlette app
    app = mcp.streamable_http_app()
    logger.info(f"✅ Got FastMCP Starlette app")
    
    # Extract payment configs from decorators (single source of truth!)
    tool_payment_configs = extract_payment_configs_from_mcp(mcp, SERVER_ADDRESS)
    logger.info(f"📊 Extracted {len(tool_payment_configs)} payment configs from @require_payment_for_tool decorators")
    
    # D402 Configuration - MUST match template exactly
    facilitator_url = os.getenv("FACILITATOR_URL") or os.getenv("D402_FACILITATOR_URL")
    operator_key = os.getenv("MCP_OPERATOR_PRIVATE_KEY")
    network = os.getenv("NETWORK", "sepolia")
    testing_mode = os.getenv("D402_TESTING_MODE", "false").lower() == "true"
    
    # Log D402 configuration with prominent facilitator info
    logger.info("="*60)
    logger.info("D402 Payment Protocol Configuration:")
    logger.info(f"  Server Address: {SERVER_ADDRESS}")
    logger.info(f"  Network: {network}")
    logger.info(f"  Operator Key: {'✅ Set' if operator_key else '❌ Not set'}")
    logger.info(f"  Testing Mode: {'⚠️  ENABLED (bypasses facilitator)' if testing_mode else '✅ DISABLED (uses facilitator)'}")
    logger.info(f"  Internal API Key (TRADINGVIEW_ALERT_SECRET_KEY): {'✅ Set' if TRADINGVIEW_ALERT_SECRET_KEY else '❌ Not set'}")
    logger.info("="*60)
    
    if not facilitator_url and not testing_mode:
        logger.error("❌ FACILITATOR_URL required when testing_mode is disabled!")
        raise ValueError("Set FACILITATOR_URL or enable D402_TESTING_MODE=true")
    
    if facilitator_url:
        logger.info(f"🌐 FACILITATOR: {facilitator_url}")
        if "localhost" in facilitator_url or "127.0.0.1" in facilitator_url or "host.docker.internal" in facilitator_url:
            logger.info(f"   📍 Using LOCAL facilitator for development")
        else:
            logger.info(f"   🌍 Using REMOTE facilitator for production")
    else:
        logger.warning("⚠️  D402 Testing Mode - Facilitator bypassed")
    logger.info("="*60)
    
    # Add CORS middleware first (processes before other middleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Allow all origins
        allow_credentials=True,
        allow_methods=["*"],  # Allow all methods
        allow_headers=["*"],  # Allow all headers
        expose_headers=["mcp-session-id"],  # Expose custom headers to browser
    )
    logger.info("✅ Added CORS middleware (allow all origins, expose mcp-session-id)")
    
    # Add D402 payment middleware with extracted configs
    app.add_middleware(
        D402PaymentMiddleware,
        tool_payment_configs=tool_payment_configs,
        server_address=SERVER_ADDRESS,
        requires_auth=True,  # Extracts API keys + checks payment
        internal_api_key=TRADINGVIEW_ALERT_SECRET_KEY,  # Server's internal key (for Mode 2: paid access)
        testing_mode=testing_mode,
        facilitator_url=facilitator_url,
        facilitator_api_key=os.getenv("D402_FACILITATOR_API_KEY"),
        server_name="tradingview-webhook-api-mcp-server"  # MCP server ID for tracking
    )
    logger.info("✅ Added D402PaymentMiddleware")
    logger.info("   - Auth extraction: Enabled")
    logger.info("   - Dual mode: API key OR payment")
    
    return app


if __name__ == "__main__":
    logger.info("="*80)
    logger.info(f"Starting TradingView Webhook MCP Server")
    logger.info("="*80)
    logger.info("Architecture:")
    logger.info("  1. D402PaymentMiddleware intercepts requests")
    logger.info("     - Extracts API keys from Authorization header")
    logger.info("     - Checks payment → HTTP 402 if no API key AND no payment")
    logger.info("  2. FastMCP processes valid requests with tool decorators")
    logger.info("="*80)
    
    # Create app with middleware
    app = create_app_with_middleware()
    
    # Run with uvicorn
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=PORT,
        log_level=os.getenv("LOG_LEVEL", "info").lower()
    ) 