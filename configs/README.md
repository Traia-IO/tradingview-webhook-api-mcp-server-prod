# Configuration Files

This directory contains sensitive configuration files that should **NEVER** be committed to version control.

## Directory Structure

### mongodb/
Contains MongoDB X.509 certificates for authentication.

**Files to place here:**
- `*.pem` - Certificate files (certificate + private key)
- `*.crt` - Certificate only files
- `*.key` - Private key only files

**Usage:**
```bash
export MONGODB_X509_CERT_FILE=/path/to/configs/mongodb/your-certificate.pem
```

## Security Best Practices

1. **Never commit credentials** - All files in subdirectories are ignored by git
2. **Set proper permissions** - Restrict access to certificate and key files:
   ```bash
   chmod 600 configs/mongodb/*.pem
   chmod 600 configs/gcp/*.json
   ```
3. **Use environment variables** - Reference files via environment variables
4. **Rotate regularly** - Update certificates and keys periodically
5. **Use different credentials per environment** - Separate dev/staging/prod credentials

## Adding New Configuration Types

1. Create a new subdirectory
2. Add appropriate patterns to `.gitignore`
3. Create a `.gitkeep` file in the directory
4. Document usage in this README 