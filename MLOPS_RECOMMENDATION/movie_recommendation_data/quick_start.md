# Quick Start: Containerization

## Prerequisites
- Docker and Docker Compose installed
- Models trained (in `./models/` directory)
- Database available (in `./data/collected/` directory)

## Quick Commands

```bash
# Build images
./scripts/manage_containers.sh build

# Start all services
./scripts/manage_containers.sh start

# Check status
./scripts/manage_containers.sh status

# Test the service
./scripts/manage_containers.sh test 12345

# View logs
./scripts/manage_containers.sh logs

# Stop services
./scripts/manage_containers.sh stop
```

## Zero-Downtime Update

```bash
# Update backend-v2 to new version
./scripts/manage_containers.sh update-backend v2.0.0 backend-v2

# Or manually add a new backend
curl -X POST http://localhost:8082/admin/backends \
  -H "Content-Type: application/json" \
  -d '{"url": "http://backend-v3:8082", "version": "v3.0.0"}'
```

## Verify It Works

```bash
# Health check
curl http://localhost:8082/health

# Get recommendations
curl http://localhost:8082/recommend/12345

# Check backend status
curl http://localhost:8082/status | python3 -m json.tool
```


