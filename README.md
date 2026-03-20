# TradingView Webhook MCP Server

This is an MCP (Model Context Protocol) server that provides access to TradingView webhook alerts stored in MongoDB. It enables AI agents and LLMs to retrieve and manage trading alerts from TradingView charts. The server uses the D402 payment protocol for access control.

## Features

- 🔧 **MCP Protocol**: Built on the Model Context Protocol for seamless AI integration
- 📊 **Alert Management**: Store and retrieve TradingView trading alerts
- 💳 **D402 Payment Protocol**: HTTP 402 payment support for tool access
- 🔐 **Multi-Agent Support**: Different agents use different alert secret keys
- 🗄️ **MongoDB Storage**: Persistent storage of alerts with full payload
- 🐳 **Docker Support**: Easy deployment with Docker and Docker Compose
- ⚡ **Async Operations**: Built with FastMCP for efficient async handling

## Architecture

### Fixed Configuration (from environment)
- `MONGODB_CERT_BASE64` - MongoDB X.509 certificate (base64 encoded, fixed)
- `MONGODB_CLUSTER_URI` - MongoDB cluster URI
- `DATABASE_NAME` - Database name (default: tradingview_alerts)
- `ALERTS_COLLECTION_NAME` - Collection name (default: alerts)

### API Key (varies per agent)
- `TRADINGVIEW_ALERT_SECRET_KEY` - The "API key" for D402 protocol
- Each agent/user provides their own secret key
- Used to filter which alerts belong to each agent
- Extracted via `get_active_api_key(context)` in tools

## Available Tools

This server provides the following tools:

- **`get_stored_alerts`**: Get all stored trading alerts with pagination
- **`get_alert`**: Get the latest (most recent) alert for the user
- **`get_new_alerts`**: Get new alerts that haven't been consumed yet (marks as consumed)
- **`get_api_info`**: Get information about the service and authentication status

### Webhook Endpoint

- **`POST /webhook`**: Receive alerts from TradingView servers (no authentication required)
  - Called directly by TradingView
  - Stores alerts in MongoDB with secret_key from payload
  - Uses server's fixed MongoDB certificate

## Installation

### Using Docker (Recommended)

1. Clone this repository:
   ```bash
   git clone https://github.com/Traia-IO/tradingview-webhook-api-mcp-server.git
   cd tradingview-webhook-api-mcp-server
   ```

2. Run with Docker:
   ```bash
   ./run_local_docker.sh
   ```

### Using Docker Compose

1. Create a `.env` file with your configuration:
   ```env
   PORT=8080
   MONGODB_CERT_BASE64=<your-base64-encoded-certificate>
   MONGODB_CLUSTER_URI=traia-iatp-cluster.yzwjvgd.mongodb.net
   DATABASE_NAME=tradingview_alerts
   ALERTS_COLLECTION_NAME=alerts
   TRADINGVIEW_ALERT_SECRET_KEY=<your-alert-secret-key>
   
   # D402 Payment Protocol
   SERVER_ADDRESS=<your-payment-address>
   MCP_OPERATOR_PRIVATE_KEY=<your-private-key>
   D402_TESTING_MODE=true
   ```

2. Start the server:
   ```bash
   docker-compose up
   ```

### Manual Installation

1. Install dependencies using `uv`:
   ```bash
   uv pip install -e .
   ```

2. Run the server:
   ```bash
   uv run python -m server
   ```

## Usage

### Health Check

Test if the server is running:
```bash
python mcp_health_check.py --url http://localhost:8080
```

### Using with CrewAI

```python
from traia_iatp.mcp.traia_mcp_adapter import create_mcp_adapter_with_auth

# Connect with authentication (alert secret key)
with create_mcp_adapter_with_auth(
    url="http://localhost:8080/mcp/",
    api_key="your-alert-secret-key"  # Your TRADINGVIEW_ALERT_SECRET_KEY
) as tools:
    # Use the tools
    for tool in tools:
        print(f"Available tool: {tool.name}")
    
    # Get all stored alerts
    result = await tool.get_stored_alerts(limit=10, offset=0)
    print(f"Total alerts: {result['total_count']}")
    
    # Get latest alert
    latest = await tool.get_alert()
    print(f"Latest alert: {latest['alert']}")
    
    # Get new unconsumed alerts
    new_alerts = await tool.get_new_alerts(limit=5)
    print(f"New alerts: {new_alerts['count']}")
```

### Using with Payment (D402 Protocol)

```python
from traia_iatp.mcp.traia_mcp_adapter import create_mcp_adapter

# Connect without API key - will use payment
with create_mcp_adapter(
    url="http://localhost:8080/mcp/"
) as tools:
    # Tools will trigger HTTP 402 payment flow
    result = await tool.get_stored_alerts(limit=10)
```

## Configuration

### Environment Variables

**MongoDB Configuration (Fixed):**
- `MONGODB_CERT_BASE64`: Base64-encoded MongoDB X.509 certificate (required)
- `MONGODB_CLUSTER_URI`: MongoDB Atlas cluster URI (default: traia-iatp-cluster.yzwjvgd.mongodb.net)
- `DATABASE_NAME`: Database name (default: tradingview_alerts)
- `ALERTS_COLLECTION_NAME`: Collection name (default: alerts)

**API Key (Variable per agent):**
- `TRADINGVIEW_ALERT_SECRET_KEY`: Server's fallback alert secret key (optional)

**D402 Payment Protocol:**
- `SERVER_ADDRESS`: Payment address (IATP wallet contract)
- `MCP_OPERATOR_PRIVATE_KEY`: Operator signing key
- `MCP_OPERATOR_ADDRESS`: Operator's public address
- `D402_FACILITATOR_URL`: Payment facilitator URL (default: https://test-facilitator.d402.net)
- `D402_FACILITATOR_API_KEY`: Facilitator API key
- `D402_TESTING_MODE`: Skip facilitator for local testing (default: true)
- `NETWORK`: Blockchain network (default: sepolia)

**Server Configuration:**
- `PORT`: Server port (default: 8080)
- `STAGE`: Deployment stage (default: MAINNET)
- `LOG_LEVEL`: Logging level (default: INFO)

## TradingView Webhook Setup

1. In TradingView, create an alert
2. In the alert configuration, set the webhook URL to:
   ```
   https://your-server.com/webhook
   ```
3. In the alert message (JSON), include your secret key:
   ```json
   {
     "secret_key": "your-unique-secret-key",
     "symbol": "{{ticker}}",
     "strategy": "My Strategy",
     "action": "{{strategy.order.action}}",
     "price": "{{close}}"
   }
   ```

## D402 Payment Protocol

This server supports the D402 payment protocol for HTTP 402 payment handling:

- Tools are decorated with `@require_payment_for_tool`
- Payment prices are configured per tool
- Supports both API key authentication and payment settlement
- Middleware automatically handles payment verification

### Payment Flow

1. Client calls tool without API key
2. Tool execution fails → raises exception
3. D402 middleware intercepts and returns HTTP 402
4. Client settles payment on blockchain
5. Middleware verifies payment and retries tool call

## Development

### Local Development

1. Install development dependencies:
   ```bash
   uv pip install -e ".[dev]"
   ```

2. Run tests:
   ```bash
   pytest
   ```

3. Run with auto-reload:
   ```bash
   uvicorn server:app --reload --port 8080
   ```

## Troubleshooting

### MongoDB Connection Issues

- Ensure `MONGODB_CERT_BASE64` is correctly base64-encoded
- Check MongoDB Atlas network access settings
- Verify certificate has proper permissions

### Authentication Issues

- Ensure `TRADINGVIEW_ALERT_SECRET_KEY` is provided or payment is configured
- Check that alert secret key matches the one in TradingView alert payload
- Verify D402 payment protocol configuration

### Alert Not Found

- Check that TradingView webhook is configured correctly
- Verify alerts are being stored (check MongoDB)
- Ensure alert secret key matches between TradingView payload and tool calls

## License

MIT License - see LICENSE file for details

## Support

For issues and questions:
- GitHub Issues: https://github.com/Traia-IO/tradingview-webhook-api-mcp-server/issues
- Documentation: https://docs.traia.io/
