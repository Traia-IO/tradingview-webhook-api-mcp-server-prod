# TradingView MCP Server Database Setup

This guide covers setting up MongoDB for the TradingView Webhook MCP Server, including both local MongoDB and MongoDB Atlas configurations.

## Table of Contents

1. [Local MongoDB Setup](#local-mongodb-setup)
2. [MongoDB Atlas Setup](#mongodb-atlas-setup)
3. [Database Setup Script](#database-setup-script)
4. [Testing Connection](#testing-connection)
5. [Troubleshooting](#troubleshooting)

## Local MongoDB Setup

### Prerequisites

- Docker installed and running
- MongoDB Docker image

### Step 1: Start MongoDB Container

```bash
# Start MongoDB container
docker run -d \
  --name mongodb-local \
  -p 27017:27017 \
  -e MONGO_INITDB_ROOT_USERNAME=admin \
  -e MONGO_INITDB_ROOT_PASSWORD=password \
  mongo:latest

# Verify container is running
docker ps | grep mongodb-local
```

### Step 2: Set Environment Variables

```bash
export MONGODB_URI="mongodb://admin:password@localhost:27017"
export DATABASE_NAME="tradingview_alerts"
export ALERTS_COLLECTION_NAME="alerts"
```

### Step 3: Run Database Setup

```bash
python setup_database.py
```

## MongoDB Atlas Setup

### Prerequisites

- MongoDB Atlas account
- X.509 certificate or username/password credentials
- Access to the Traia IATP cluster

### Step 1: Configure Authentication

Choose one of the following authentication methods:

#### Option A: X.509 Certificate Authentication (Recommended)

1. **Set certificate file path:**
   ```bash
   export MONGODB_X509_CERT_FILE="/path/to/your/certificate.pem"
   ```

2. **Set cluster URI:**
   ```bash
   export MONGODB_CLUSTER_URI="traia-iatp-cluster.yzwjvgd.mongodb.net"
   ```

3. **Set database configuration:**
   ```bash
   export DATABASE_NAME="tradingview_alerts"
   export ALERTS_COLLECTION_NAME="alerts"
   ```

#### Option B: Username/Password Authentication

1. **Set credentials:**
   ```bash
   export MONGODB_USER="your_mongodb_user"
   export MONGODB_PASSWORD="your_mongodb_password"
   ```

2. **Set cluster URI:**
   ```bash
   export MONGODB_CLUSTER_URI="traia-iatp-cluster.yzwjvgd.mongodb.net"
   ```

3. **Set database configuration:**
   ```bash
   export DATABASE_NAME="tradingview_alerts"
   export ALERTS_COLLECTION_NAME="alerts"
   ```

### Step 2: Test Atlas Connection

```bash
# Test MongoDB Atlas connection
python test_atlas_connection.py
```

### Step 3: Setup Database Collections

```bash
# Setup collections and indexes
python setup_database.py
```

## Database Setup Script

The `setup_database.py` script automatically detects your MongoDB configuration and sets up the necessary collections and indexes.

### Usage

```bash
# Auto-detect configuration and setup
python setup_database.py

# Specify custom MongoDB URI
python setup_database.py --mongodb-uri "mongodb+srv://..."

# Specify custom database name
python setup_database.py --database-name "custom_db"

# Force recreation of collections
python setup_database.py --force

# Verify existing setup only
python setup_database.py --verify-only
```

### What the Script Does

1. **Connects to MongoDB** using the configured authentication method
2. **Creates collections** if they don't exist
3. **Creates indexes** for optimal query performance:
   - `alert_secret_key` + `timestamp` compound index
   - `timestamp` index for sorting
4. **Verifies setup** by testing basic operations
5. **Provides detailed logging** of all operations

## Testing Connection

### Test Atlas Connection

```bash
python test_atlas_connection.py
```

This script will:
- Test MongoDB Atlas connection
- Create and query test documents
- Verify collection operations
- Test index creation
- Clean up test data

### Test MCP Server

```bash
# Start the MCP server
python server.py

# In another terminal, test the API
python test_simplified_api.py
```

## Environment Variables Reference

### MongoDB Atlas Configuration

| Variable | Description | Example |
|----------|-------------|---------|
| `MONGODB_X509_CERT_FILE` | Path to X.509 certificate file | `/path/to/cert.pem` |
| `MONGODB_CLUSTER_URI` | MongoDB Atlas cluster URI | `traia-iatp-cluster.yzwjvgd.mongodb.net` |
| `MONGODB_USER` | MongoDB username (alternative to X.509) | `myuser` |
| `MONGODB_PASSWORD` | MongoDB password (alternative to X.509) | `mypassword` |
| `DATABASE_NAME` | Database name | `tradingview_alerts` |
| `ALERTS_COLLECTION_NAME` | Collection name | `alerts` |

### Local MongoDB Configuration

| Variable | Description | Example |
|----------|-------------|---------|
| `MONGODB_URI` | Local MongoDB connection string | `mongodb://localhost:27017` |
| `DATABASE_NAME` | Database name | `tradingview_alerts` |
| `ALERTS_COLLECTION_NAME` | Collection name | `alerts` |

## Troubleshooting

### Common Issues

#### 1. Certificate Authentication Failed

**Error:** `Authentication failed`

**Solutions:**
- Verify certificate file exists and has proper permissions (`chmod 600`)
- Ensure certificate user exists in MongoDB's `$external` database
- Check certificate is issued by the same CA as MongoDB server

#### 2. Connection Timeout

**Error:** `ServerSelectionTimeoutError`

**Solutions:**
- Check network connectivity to MongoDB Atlas
- Verify firewall settings
- Ensure MongoDB Atlas cluster is running

#### 3. Collection Not Found

**Error:** `Collection does not exist`

**Solutions:**
- Run `python setup_database.py` to create collections
- Check `DATABASE_NAME` and `ALERTS_COLLECTION_NAME` environment variables

#### 4. Permission Denied

**Error:** `Insufficient permissions`

**Solutions:**
- Verify user has read/write permissions on the database
- Check database user roles in MongoDB Atlas
- Ensure user has access to the specific collection

### Debug Commands

```bash
# Check environment variables
env | grep MONGODB

# Test certificate file
openssl x509 -in /path/to/cert.pem -text -noout

# Test MongoDB connection manually
mongosh "mongodb+srv://cluster.mongodb.net/database" --tls --tlsCertificateKeyFile /path/to/cert.pem

# Check container logs
docker logs mongodb-local
```

### Getting Help

If you encounter issues:

1. Check the logs from `setup_database.py` or `test_atlas_connection.py`
2. Verify all environment variables are set correctly
3. Test MongoDB connection manually using `mongosh`
4. Check MongoDB Atlas cluster status and user permissions

## Security Best Practices

### Certificate Management

1. **Store certificates securely:**
   ```bash
   chmod 600 /path/to/certificate.pem
   ```

2. **Use environment variables:**
   ```bash
   export MONGODB_X509_CERT_FILE="/secure/path/cert.pem"
   ```

3. **Rotate certificates regularly**

### Database Access

1. **Use least privilege principle**
2. **Create dedicated database users**
3. **Enable audit logging**
4. **Monitor access patterns**

### Network Security

1. **Use TLS/SSL connections**
2. **Restrict IP access in MongoDB Atlas**
3. **Use VPC peering for production**
4. **Enable network encryption**