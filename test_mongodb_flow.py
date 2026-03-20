#!/usr/bin/env python3
"""
Test script to validate the MongoDB flow for TradingView MCP Server.

Uses the EXACT same logic as the tools in server.py:
- validate_alert_secret_key
- get_alerts_collection  
- Query logic from get_stored_alerts, get_alert, get_new_alerts

Usage:
    # Set your MongoDB cert first (copy from env.example or deployment)
    export MONGODB_CERT_BASE64="your_cert_here"
    python test_mongodb_flow.py
"""

import os
import sys
import logging
import base64
import tempfile
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('test_mongodb_flow')

# Test secret key provided by user
TEST_SECRET_KEY = "channel_break_out_strategy_7jgK8*$(%!"

# MongoDB Configuration (same as server.py)
MONGODB_CLUSTER_URI = os.getenv("MONGODB_CLUSTER_URI", "traia-iatp-cluster.yzwjvgd.mongodb.net")
DATABASE_NAME = os.getenv("DATABASE_NAME", "tradingview_alerts")
ALERTS_COLLECTION_NAME = os.getenv("ALERTS_COLLECTION_NAME", "alerts")
MONGODB_CERT_BASE64 = os.getenv("MONGODB_CERT_BASE64")


# ============================================================================
# EXACT COPY OF FUNCTIONS FROM server.py
# ============================================================================

def validate_alert_secret_key(secret_key: str) -> bool:
    """
    Validate that an alert secret key is properly formatted.
    
    EXACT COPY from server.py
    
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


def get_mongodb_connection_string() -> str:
    """
    Get MongoDB connection string with X.509 certificate authentication.
    
    EXACT COPY from server.py
    
    Returns:
        MongoDB connection string for Atlas or local MongoDB
    """
    cluster_uri = MONGODB_CLUSTER_URI
    
    # Use fixed MongoDB certificate from environment
    cert_base64 = MONGODB_CERT_BASE64
    if cert_base64:
        try:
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
    
    # Fallback to local MongoDB
    logger.info("Using local MongoDB connection")
    return os.getenv("MONGODB_URI", "mongodb://localhost:27017")


def get_alerts_collection():
    """
    Get MongoDB collection, initializing connection with fixed certificate.
    
    EXACT COPY from server.py
    
    Returns:
        MongoDB collection for alerts
    
    Raises:
        RuntimeError: If MongoDB connection fails
    """
    from pymongo import MongoClient
    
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
        raise RuntimeError(
            "MongoDB connection failed. Error: {}. Please check your MongoDB configuration.".format(str(e))
        )


def clean_alert(alert: dict) -> dict:
    """
    Clean alert by extracting payload and removing sensitive data.
    
    EXACT COPY from server.py
    """
    from bson import ObjectId
    
    # Convert MongoDB _id to string if present
    alert_id = None
    if "_id" in alert:
        alert_id = str(alert["_id"])
    elif "id" in alert and isinstance(alert["id"], ObjectId):
        alert_id = str(alert["id"])
    
    # Get payload and remove secret_key
    payload = alert.get("payload", {}).copy() if alert.get("payload") else {}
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


# ============================================================================
# TEST FUNCTIONS - Using exact same logic as tools
# ============================================================================

def test_get_stored_alerts(alert_secret_key: str, limit: int = 100, offset: int = 0):
    """
    Test get_stored_alerts tool logic.
    
    EXACT same logic as get_stored_alerts in server.py
    """
    print("\n" + "="*60)
    print("TEST: get_stored_alerts")
    print("="*60)
    
    # Validate the alert secret key
    if not alert_secret_key:
        alert_secret_key = ""
    
    if not validate_alert_secret_key(alert_secret_key):
        logger.warning(f"Invalid alert secret key format: {alert_secret_key[:20] if alert_secret_key else '(empty)'}")
    
    try:
        # Initialize MongoDB connection with fixed certificate
        collection = get_alerts_collection()
        
        # Build query filter for this secret key
        query_filter = {"alert_secret_key": alert_secret_key}
        
        # Get total count for this secret key
        total_count = collection.count_documents(query_filter)
        
        print(f"Query filter: {query_filter}")
        print(f"Total alerts found: {total_count}")
        
        # If no alerts found and secret key is invalid, raise error for 402
        if total_count == 0 and (not alert_secret_key or not validate_alert_secret_key(alert_secret_key)):
            raise ValueError("Invalid or missing alert secret key - authentication required")
        
        # Get alerts with pagination for this secret key
        cursor = collection.find(query_filter).sort("timestamp", -1).skip(offset).limit(limit)
        alerts = list(cursor)
        
        # Clean alerts
        cleaned_alerts = [clean_alert(alert) for alert in alerts]
        
        result = {
            "status": "success",
            "alerts": cleaned_alerts,
            "total_count": total_count,
            "returned_count": len(cleaned_alerts),
            "limit": limit,
            "offset": offset
        }
        
        print(f"\n✅ SUCCESS: Retrieved {len(cleaned_alerts)} alerts")
        if cleaned_alerts:
            print(f"\nFirst alert:")
            for key, value in cleaned_alerts[0].items():
                if key != "payload":
                    print(f"  {key}: {value}")
        
        return result
        
    except Exception as e:
        print(f"❌ FAILED: {e}")
        raise


def test_get_alert(alert_secret_key: str):
    """
    Test get_alert tool logic (get latest alert).
    
    EXACT same logic as get_alert in server.py
    """
    print("\n" + "="*60)
    print("TEST: get_alert (latest)")
    print("="*60)
    
    # Validate the alert secret key
    if not alert_secret_key:
        alert_secret_key = ""
    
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
            # Clean alert
            cleaned_alert = clean_alert(alert)
            result = {
                "status": "success",
                "alert": cleaned_alert
            }
            
            print(f"\n✅ SUCCESS: Found latest alert")
            print(f"\nAlert details:")
            for key, value in cleaned_alert.items():
                print(f"  {key}: {value}")
            
            return result
        else:
            # No alerts found
            if not alert_secret_key or not validate_alert_secret_key(alert_secret_key):
                raise ValueError("Invalid or missing alert secret key - authentication required")
            
            print("⚠️  No alerts found for this secret key")
            return {"error": "No alerts found for this secret key"}
            
    except Exception as e:
        print(f"❌ FAILED: {e}")
        raise


def test_get_new_alerts(alert_secret_key: str, limit: int = 100):
    """
    Test get_new_alerts tool logic (unconsumed alerts).
    
    EXACT same logic as get_new_alerts in server.py
    """
    print("\n" + "="*60)
    print("TEST: get_new_alerts (unconsumed)")
    print("="*60)
    
    # Validate the alert secret key
    if not alert_secret_key:
        alert_secret_key = ""
    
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
        
        print(f"Query filter: {query_filter}")
        
        # Get unconsumed alerts
        cursor = collection.find(query_filter).sort("timestamp", -1).limit(limit)
        alerts = list(cursor)
        
        if not alerts:
            # No alerts found
            if not alert_secret_key or not validate_alert_secret_key(alert_secret_key):
                raise ValueError("Invalid or missing alert secret key - authentication required")
            
            print("⚠️  No new (unconsumed) alerts available")
            return {
                "status": "success",
                "alerts": [],
                "count": 0,
                "message": "No new alerts available"
            }
        
        # Note: In real tool, we would mark alerts as consumed here
        # For test, we just report what we found
        
        # Clean alerts
        cleaned_alerts = [clean_alert(alert) for alert in alerts]
        
        result = {
            "status": "success",
            "alerts": cleaned_alerts,
            "count": len(cleaned_alerts),
            "message": f"Found {len(cleaned_alerts)} new alerts (NOT marked as consumed in test)"
        }
        
        print(f"\n✅ SUCCESS: Found {len(cleaned_alerts)} unconsumed alerts")
        if cleaned_alerts:
            print(f"\nFirst unconsumed alert:")
            for key, value in cleaned_alerts[0].items():
                print(f"  {key}: {value}")
        
        return result
        
    except Exception as e:
        print(f"❌ FAILED: {e}")
        raise


def main():
    """Run all MongoDB flow tests."""
    print("\n" + "="*60)
    print("TradingView MCP Server - MongoDB Flow Test")
    print("="*60)
    print(f"Test Secret Key: {TEST_SECRET_KEY}")
    print(f"MongoDB Cluster: {MONGODB_CLUSTER_URI}")
    print(f"Database: {DATABASE_NAME}")
    print(f"Collection: {ALERTS_COLLECTION_NAME}")
    print(f"Cert configured: {'✅ Yes' if MONGODB_CERT_BASE64 else '❌ No'}")
    
    if not MONGODB_CERT_BASE64:
        print("\n❌ ERROR: MONGODB_CERT_BASE64 not set!")
        print("Please set it before running:")
        print("  export MONGODB_CERT_BASE64='your_cert_here'")
        return 1
    
    # Step 1: Validate secret key
    print("\n" + "-"*60)
    print("Step 1: Validate secret key")
    print("-"*60)
    is_valid = validate_alert_secret_key(TEST_SECRET_KEY)
    print(f"Secret key valid: {is_valid}")
    if not is_valid:
        print("❌ Secret key validation failed!")
        return 1
    print("✅ Secret key is valid")
    
    # Step 2: Test get_stored_alerts
    try:
        test_get_stored_alerts(TEST_SECRET_KEY, limit=5)
    except Exception as e:
        print(f"get_stored_alerts failed: {e}")
        return 1
    
    # Step 3: Test get_alert (latest)
    try:
        test_get_alert(TEST_SECRET_KEY)
    except Exception as e:
        print(f"get_alert failed: {e}")
        return 1
    
    # Step 4: Test get_new_alerts (unconsumed)
    try:
        test_get_new_alerts(TEST_SECRET_KEY, limit=5)
    except Exception as e:
        print(f"get_new_alerts failed: {e}")
        return 1
    
    # Summary
    print("\n" + "="*60)
    print("✅ ALL TESTS PASSED!")
    print("="*60)
    print("\nThe MongoDB flow works correctly:")
    print("  1. validate_alert_secret_key ✅")
    print("  2. get_alerts_collection ✅")
    print("  3. get_stored_alerts query ✅")
    print("  4. get_alert query ✅")
    print("  5. get_new_alerts query ✅")
    print("\n")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
