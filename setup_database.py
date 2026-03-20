#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TradingView MCP Server Database Setup Script

This script creates the MongoDB database, collections, and indexes
for the TradingView Webhook MCP Server.

Usage:
    python setup_database.py [--mongodb-uri URI] [--database-name NAME] [--force]
"""

import argparse
import logging
import os
import sys
from datetime import datetime

try:
    from pymongo import MongoClient
    from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
except ImportError:
    print("Error: pymongo is required. Install it with: pip install pymongo")
    sys.exit(1)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('tradingview-db-setup')


def get_mongodb_connection_string() -> str:
    """
    Get MongoDB connection string with X.509 certificate authentication if available.
    
    Returns:
        MongoDB connection string for Atlas or local MongoDB
    """
    cluster_uri = os.getenv("MONGODB_CLUSTER_URI", "traia-iatp-cluster.yzwjvgd.mongodb.net")
    cluster_host = cluster_uri.split("?")[0]

    # First try base64-encoded certificate from environment variable (for Google Cloud)
    cert_base64 = os.getenv("MONGODB_CERT_BASE64")
    if cert_base64:
        try:
            import base64
            import tempfile

            # Decode the base64 certificate and write to temporary file
            cert_data = base64.b64decode(cert_base64)
            with tempfile.NamedTemporaryFile(mode='wb', suffix=".pem", delete=False, dir="/tmp") as f:
                logger.info("Using base64 X.509 cert, saved to: {}".format(f.name))
                f.write(cert_data)
                cert_file = f.name

            print(f"Using base64 X.509 cert, saved to: {cert_file}")
            return (
                f"mongodb+srv://{cluster_host}"
                f"?authSource=$external"
                f"&authMechanism=MONGODB-X509"
                f"&tls=true"
                f"&tlsCertificateKeyFile={cert_file}"
                f"&retryWrites=true"
                f"&w=majority"
                f"&appName=Traia-IATP-Cluster"
            )

        except Exception as e:
            print(f"Failed to decode base64 certificate: {e}")
            # Continue to try other authentication methods

    # Try X.509 certificate file authentication for MongoDB Atlas
    cert_file = os.getenv("MONGODB_X509_CERT_FILE")
    if cert_file and os.path.exists(cert_file):
        print("Using X.509 certificate file authentication for MongoDB Atlas")
        # Extract just the cluster hostname without query parameters
        cluster_host = cluster_uri.split('?')[0]
        return f"mongodb+srv://{cluster_host}?authSource=$external&authMechanism=MONGODB-X509&tls=true&tlsCertificateKeyFile={cert_file}&retryWrites=true&w=majority&appName=Traia-IATP-Cluster"

    # Try username/password authentication for MongoDB Atlas
    mongodb_user = os.getenv("MONGODB_USER")
    mongodb_password = os.getenv("MONGODB_PASSWORD")

    if mongodb_user and mongodb_password:
        print("Using username/password authentication for MongoDB Atlas")
        return f"mongodb+srv://{mongodb_user}:{mongodb_password}@{cluster_uri}?retryWrites=true&w=majority&appName=Traia-IATP-Cluster"

    # Fallback to local MongoDB
    print("Using local MongoDB connection")
    return os.getenv("MONGODB_URI", "mongodb://localhost:27017")


def get_mongodb_connection(mongodb_uri, timeout=10):
    """
    Establish connection to MongoDB.
    
    Args:
        mongodb_uri: MongoDB connection URI
        timeout: Connection timeout in seconds
        
    Returns:
        MongoClient instance or None if connection failed
    """
    try:
        logger.info("Connecting to MongoDB: {}".format(mongodb_uri))

        # Try different authentication approaches
        auth_sources = ['admin', None]

        for auth_source in auth_sources:
            try:
                if auth_source:
                    # Add authSource to URI
                    if '?' in mongodb_uri:
                        uri_with_auth = "{}&authSource={}".format(mongodb_uri, auth_source)
                    else:
                        uri_with_auth = "{}?authSource={}".format(mongodb_uri, auth_source)
                else:
                    uri_with_auth = mongodb_uri

                logger.info("Trying connection with authSource: {}".format(auth_source or 'default'))
                client = MongoClient(uri_with_auth, serverSelectionTimeoutMS=timeout * 1000)

                # Test connection
                client.admin.command('ping')
                logger.info("✅ Successfully connected to MongoDB")
                return client

            except Exception as auth_error:
                logger.debug("Auth attempt failed with authSource {}: {}".format(auth_source, auth_error))
                continue

        # If all auth attempts failed, try without authentication
        logger.info("Trying connection without authentication...")
        client = MongoClient(mongodb_uri.split('@')[0] + '@' + mongodb_uri.split('@')[1].split('/')[0] + '/',
                             serverSelectionTimeoutMS=timeout * 1000)
        client.admin.command('ping')
        logger.info("✅ Successfully connected to MongoDB without authentication")
        return client

    except ConnectionFailure as e:
        logger.error("❌ Failed to connect to MongoDB: {}".format(e))
        return None
    except ServerSelectionTimeoutError as e:
        logger.error("❌ MongoDB server selection timeout: {}".format(e))
        return None
    except Exception as e:
        logger.error("❌ Unexpected error connecting to MongoDB: {}".format(e))
        return None


def create_database_and_collections(client, database_name, force=False):
    """
    Create the database and collections if they don't exist.
    
    Args:
        client: MongoDB client
        database_name: Name of the database to create
        force: If True, recreate collections even if they exist
        
    Returns:
        True if successful, False otherwise
    """
    try:
        db = client[database_name]

        # Check if database exists
        try:
            existing_dbs = client.list_database_names()
        except AttributeError:
            # Fallback for older pymongo versions
            existing_dbs = [db['name'] for db in client.admin.command('listDatabases')['databases']]
        if database_name in existing_dbs:
            logger.info("📊 Database '{}' already exists".format(database_name))
        else:
            logger.info("📊 Creating database '{}'".format(database_name))

        # Create collections
        collections_to_create = ['alerts']

        for collection_name in collections_to_create:
            try:
                collections = db.list_collection_names()
            except AttributeError:
                # Fallback for older pymongo versions
                collections = db.collection_names()

            if collection_name in collections:
                if force:
                    logger.info("🔄 Dropping existing collection '{}' (force mode)".format(collection_name))
                    db.drop_collection(collection_name)
                else:
                    logger.info("📁 Collection '{}' already exists".format(collection_name))

            if collection_name not in db.list_collection_names():
                logger.info("📁 Creating collection '{}'".format(collection_name))
                db.create_collection(collection_name)
            else:
                logger.info("📁 Collection '{}' ready".format(collection_name))

        return True

    except Exception as e:
        logger.error("❌ Error creating database and collections: {}".format(e))
        return False


def create_indexes(db, force=False):
    """
    Create indexes for better performance.
    
    Args:
        db: MongoDB database instance
        force: If True, recreate indexes even if they exist
        
    Returns:
        True if successful, False otherwise
    """
    try:
        alerts_collection = db['alerts']

        # Define indexes for alerts collection
        alerts_indexes = [
            ("id", {}),
            ("symbol", {}),
            ("timestamp", {}),
            ("alert_secret_key", {}),
            ("consumed_by_agency", {}),
            ("consumed_by_agency_at", {}),
            ([("symbol", 1), ("timestamp", -1)], {}),
        ]

        # Create alerts indexes
        logger.info("🔍 Creating indexes for 'alerts' collection...")
        for index_spec, options in alerts_indexes:
            try:
                if force:
                    # Drop existing index if it exists
                    try:
                        alerts_collection.drop_index(index_spec)
                        logger.info("   Dropped existing index: {}".format(index_spec))
                    except:
                        pass

                alerts_collection.create_index(index_spec, **options)
                logger.info("   ✅ Created index: {}".format(index_spec))

            except Exception as e:
                logger.warning("   ⚠️  Index creation failed for {}: {}".format(index_spec, e))

    except Exception as e:
        logger.error("❌ Error creating indexes: {}".format(e))
        return False


def verify_setup(db):
    """
    Verify that the database setup is correct.
    
    Args:
        db: MongoDB database instance
        
    Returns:
        True if verification successful, False otherwise
    """
    try:
        logger.info("🔍 Verifying database setup...")

        # Check collections exist
        collections = db.list_collection_names()
        required_collections = ['alerts', 'users']

        for collection_name in required_collections:
            if collection_name not in collections:
                logger.error("❌ Required collection '{}' not found".format(collection_name))
                return False
            logger.info("   ✅ Collection '{}' exists".format(collection_name))

        # Check indexes
        alerts_collection = db['alerts']

        alerts_indexes = alerts_collection.list_indexes()

        logger.info("   📊 Alerts collection has {} indexes".format(len(list(alerts_indexes))))

        logger.info("✅ Database setup verification completed successfully")
        return True

    except Exception as e:
        logger.error("❌ Error during verification: {}".format(e))
        return False


def main():
    """Main setup function."""
    parser = argparse.ArgumentParser(description='Setup TradingView MCP Server Database')
    parser.add_argument(
        '--mongodb-uri',
        default=None,
        help='MongoDB connection URI (if not provided, will auto-detect from environment)'
    )
    parser.add_argument(
        '--database-name',
        default=os.getenv('DATABASE_NAME', 'tradingview_alerts'),
        help='Database name (default: tradingview_alerts)'
    )
    parser.add_argument(
        '--force',
        action='store_true',
        help='Force recreation of collections and indexes'
    )
    parser.add_argument(
        '--verify-only',
        action='store_true',
        help='Only verify existing setup without making changes'
    )

    args = parser.parse_args()

    # Get MongoDB connection string
    mongodb_uri = args.mongodb_uri or get_mongodb_connection_string()

    logger.info("🚀 Starting TradingView MCP Server Database Setup")
    logger.info("   MongoDB URI: {}".format(mongodb_uri.split('@')[0] + '@***'))  # Hide credentials
    logger.info("   Database: {}".format(args.database_name))
    logger.info("   Force mode: {}".format(args.force))
    logger.info("   Verify only: {}".format(args.verify_only))

    # Connect to MongoDB
    client = get_mongodb_connection(mongodb_uri)
    if not client:
        logger.error("❌ Cannot proceed without MongoDB connection")
        sys.exit(1)

    try:
        db = client[args.database_name]

        if args.verify_only:
            # Only verify existing setup
            if verify_setup(db):
                logger.info("✅ Database setup verification passed")
                sys.exit(0)
            else:
                logger.error("❌ Database setup verification failed")
                sys.exit(1)

        # Create database and collections
        if not create_database_and_collections(client, args.database_name, args.force):
            logger.error("❌ Failed to create database and collections")
            sys.exit(1)

        # Create indexes
        if not create_indexes(db, args.force):
            logger.error("❌ Failed to create indexes")
            sys.exit(1)

        # Verify setup
        if not verify_setup(db):
            logger.error("❌ Database setup verification failed")
            sys.exit(1)

        logger.info("🎉 Database setup completed successfully!")
        logger.info("   The TradingView MCP Server is ready to use this database.")

    except Exception as e:
        logger.error("❌ Unexpected error during setup: {}".format(e))
        sys.exit(1)

    finally:
        client.close()
        logger.info("🔌 MongoDB connection closed")


if __name__ == "__main__":
    main()
