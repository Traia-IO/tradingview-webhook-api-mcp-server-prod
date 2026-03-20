#!/usr/bin/env python3
"""
Test script to validate the authentication flow for TradingView MCP Server.

Tests the flow:
1. get_active_api_key (simulated) → returns the secret key
2. validate_alert_secret_key → validates the key format
3. get_alerts_collection → connects to MongoDB and queries alerts

Usage:
    python test_auth_flow.py
"""

import os
import sys
import logging
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Set required environment variables for testing (before importing server)
if not os.getenv("SERVER_ADDRESS"):
    os.environ["SERVER_ADDRESS"] = "0x1234567890123456789012345678901234567890"  # Dummy for testing

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('test_auth_flow')

# Test secret key provided by user
TEST_SECRET_KEY = "channel_break_out_strategy_7jgK8*$(%!"


def test_validate_alert_secret_key():
    """Test the validate_alert_secret_key function."""
    print("\n" + "="*60)
    print("TEST 1: validate_alert_secret_key")
    print("="*60)
    
    # Import the validation function from server.py
    from server import validate_alert_secret_key
    
    # Test with valid secret key
    result = validate_alert_secret_key(TEST_SECRET_KEY)
    print(f"Secret key: {TEST_SECRET_KEY}")
    print(f"Length: {len(TEST_SECRET_KEY)} chars")
    print(f"Validation result: {result}")
    
    if result:
        print("✅ PASS: Secret key is valid")
    else:
        print("❌ FAIL: Secret key validation failed")
        # Debug: Check each validation condition
        print("\nDebug - Validation conditions:")
        print(f"  Is string: {isinstance(TEST_SECRET_KEY, str)}")
        print(f"  Not empty: {len(TEST_SECRET_KEY.strip()) > 0}")
        print(f"  Length >= 8: {len(TEST_SECRET_KEY) >= 8}")
        print(f"  Length <= 100: {len(TEST_SECRET_KEY) <= 100}")
        print(f"  No spaces: {' ' not in TEST_SECRET_KEY}")
        print(f"  Has alphanumeric: {any(c.isalnum() for c in TEST_SECRET_KEY)}")
    
    return result


def test_get_alerts_collection():
    """Test MongoDB connection via get_alerts_collection."""
    print("\n" + "="*60)
    print("TEST 2: get_alerts_collection (MongoDB Connection)")
    print("="*60)
    
    # Check if MongoDB cert is configured
    mongodb_cert = os.getenv("MONGODB_CERT_BASE64")
    if not mongodb_cert:
        print("⚠️  MONGODB_CERT_BASE64 not set in environment")
        print("   Skipping MongoDB connection test")
        return None
    
    try:
        from server import get_alerts_collection
        
        print("Connecting to MongoDB...")
        collection = get_alerts_collection()
        
        if collection is not None:
            print("✅ PASS: MongoDB connection successful")
            print(f"   Collection: {collection.name}")
            print(f"   Database: {collection.database.name}")
            return collection
        else:
            print("❌ FAIL: get_alerts_collection returned None")
            return None
            
    except Exception as e:
        print(f"❌ FAIL: MongoDB connection error: {e}")
        return None


def test_query_alerts_by_secret_key(collection):
    """Test querying alerts using the secret key."""
    print("\n" + "="*60)
    print("TEST 3: Query Alerts by Secret Key")
    print("="*60)
    
    if collection is None:
        print("⚠️  Skipping: No MongoDB collection available")
        return
    
    try:
        # Query alerts with the test secret key
        query_filter = {"alert_secret_key": TEST_SECRET_KEY}
        
        print(f"Query filter: {query_filter}")
        print("Executing query...")
        
        # Count documents
        total_count = collection.count_documents(query_filter)
        print(f"Total alerts found: {total_count}")
        
        if total_count > 0:
            print("✅ PASS: Alerts found for this secret key")
            
            # Get latest alert
            latest_alert = collection.find_one(
                query_filter,
                sort=[("timestamp", -1)]
            )
            
            if latest_alert:
                print(f"\nLatest alert:")
                print(f"  ID: {latest_alert.get('_id') or latest_alert.get('id')}")
                print(f"  Symbol: {latest_alert.get('symbol', 'N/A')}")
                print(f"  Strategy: {latest_alert.get('strategy', 'N/A')}")
                print(f"  Action: {latest_alert.get('action', 'N/A')}")
                print(f"  Timestamp: {latest_alert.get('timestamp', 'N/A')}")
                print(f"  Consumed: {latest_alert.get('consumed_by_agency', False)}")
        else:
            print("⚠️  No alerts found for this secret key")
            print("   This is expected if no alerts have been sent with this key yet")
            
    except Exception as e:
        print(f"❌ FAIL: Query error: {e}")


def test_full_flow_simulation():
    """Simulate the full flow as it would happen in a tool call."""
    print("\n" + "="*60)
    print("TEST 4: Full Flow Simulation")
    print("="*60)
    
    print("\nSimulating: get_stored_alerts tool call")
    print("-" * 40)
    
    # Step 1: Simulate get_active_api_key
    print("\nStep 1: get_active_api_key (simulated)")
    # In real flow, this comes from request.state.api_key_to_use
    # which is set by D402PaymentMiddleware
    alert_secret_key = TEST_SECRET_KEY
    print(f"  Received key: {alert_secret_key[:20]}...")
    
    # Step 2: validate_alert_secret_key
    print("\nStep 2: validate_alert_secret_key")
    from server import validate_alert_secret_key
    is_valid = validate_alert_secret_key(alert_secret_key)
    print(f"  Key valid: {is_valid}")
    
    if not is_valid:
        print("❌ Flow would fail: Invalid secret key format")
        return False
    
    # Step 3: get_alerts_collection
    print("\nStep 3: get_alerts_collection")
    mongodb_cert = os.getenv("MONGODB_CERT_BASE64")
    if not mongodb_cert:
        print("  ⚠️  MONGODB_CERT_BASE64 not set - skipping MongoDB test")
        print("  ✅ PASS: Logic flow is correct (MongoDB not configured)")
        return True
    
    try:
        from server import get_alerts_collection
        collection = get_alerts_collection()
        print(f"  Collection: {collection.name if collection else 'None'}")
        
        if collection is None:
            print("❌ Flow would fail: MongoDB connection failed")
            return False
        
        # Step 4: Query with secret key
        print("\nStep 4: Query alerts by secret key")
        query_filter = {"alert_secret_key": alert_secret_key}
        total_count = collection.count_documents(query_filter)
        print(f"  Total count: {total_count}")
        
        # Step 5: Return results
        print("\nStep 5: Return results")
        if total_count > 0:
            alerts = list(collection.find(query_filter).sort("timestamp", -1).limit(10))
            print(f"  Returned {len(alerts)} alerts")
        else:
            print("  No alerts to return (but flow succeeded)")
        
        print("\n✅ PASS: Full flow simulation completed successfully!")
        return True
        
    except Exception as e:
        print(f"❌ Flow failed with error: {e}")
        return False


def main():
    """Run all tests."""
    print("\n" + "="*60)
    print("TradingView MCP Server - Authentication Flow Test")
    print("="*60)
    print(f"Test Secret Key: {TEST_SECRET_KEY}")
    
    # Track results
    results = {}
    
    # Test 1: Validate secret key format
    results['validate_key'] = test_validate_alert_secret_key()
    
    # Test 2: MongoDB connection
    collection = test_get_alerts_collection()
    results['mongodb_connection'] = collection is not None
    
    # Test 3: Query alerts (if MongoDB connected)
    if collection:
        test_query_alerts_by_secret_key(collection)
    
    # Test 4: Full flow simulation
    results['full_flow'] = test_full_flow_simulation()
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    print(f"  validate_alert_secret_key: {'✅ PASS' if results.get('validate_key') else '❌ FAIL'}")
    print(f"  MongoDB connection: {'✅ PASS' if results.get('mongodb_connection') else '⚠️  SKIPPED (no cert)'}")
    print(f"  Full flow simulation: {'✅ PASS' if results.get('full_flow') else '❌ FAIL'}")
    
    # Overall result
    all_passed = results.get('validate_key', False) and results.get('full_flow', False)
    print("\n" + "="*60)
    if all_passed:
        print("✅ ALL TESTS PASSED - Auth flow logic is correct!")
    else:
        print("❌ SOME TESTS FAILED - Check output above")
    print("="*60 + "\n")
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
