## Spec Doc - https://hackmd.io/@Ashritha/r1t_-pyebx/edit

The containerization setup consists of:

1. **Dockerfile** - Containerizes the inference service (`serve.py`)
2. **Load Balancer** - Simple Python-based load balancer for routing requests
3. **Docker Compose** - Orchestrates multiple backend versions
4. **Management Scripts** - Tools for deploying and updating containers

#### Components

```
┌─────────────────┐
│  Load Balancer  │  (Port 8082)
│   (Port 8082)   │
└────────┬────────┘
         │
    ┌────┴────┐
    │        │
┌───▼───┐ ┌──▼────┐
│Backend│ │Backend│
│  v1   │ │  v2   │
│:8082  │ │:8082  │
└───────┘ └───────┘
```

#### Quick Start

#### 1. Build Images

```bash
cd movie_recommendation_data
./scripts/manage_containers.sh build
```

Or manually:
```bash
docker build -t recommendation-service:latest -f Dockerfile .
docker build -t recommendation-lb:latest -f Dockerfile.lb .
```

#### 2. Start Services

```bash
./scripts/manage_containers.sh start
```

Or with docker-compose:
```bash
docker-compose up -d
```

#### 3. Check Status

```bash
./scripts/manage_containers.sh status
```

#### 4. Test Service

```bash
# Health check
curl http://localhost:8082/health

# Get recommendations
curl http://localhost:8082/recommend/12345

# Check load balancer status
curl http://localhost:8082/status | python3 -m json.tool
```

## Zero-Downtime Updates

Using Docker Compose:

1. **Update a backend version:**
   ```bash
   # Update backend-v2 to new version
   ./scripts/manage_containers.sh update-backend v2.0.0 backend-v2
   ```

2. **The load balancer automatically:**
   - Routes traffic to healthy backends
   - Removes unhealthy backends from rotation
   - Allows gradual migration

### Load Balancer Endpoints

- `GET /health` - Health check
- `GET /status` - Status of all backends
- `GET /recommend/<user_id>` - Forward to backend
- `POST /admin/backends` - Add a backend
- `DELETE /admin/backends/<url>` - Remove a backend

### Environment Variables

- `MODEL` - Model type ("hybrid" or "mf")
- `MODELS_DIR` - Path to models directory
- `HOST` - Bind host (default: 0.0.0.0)
- `PORT` - Bind port (default: 8082)
- `DB_PATH` - Path to SQLite database 

## Management Scripts

The `scripts/manage_containers.sh` script provides:

```bash
# Build images
./scripts/manage_containers.sh build

# Start services
./scripts/manage_containers.sh start

# Stop services
./scripts/manage_containers.sh stop

# View logs
./scripts/manage_containers.sh logs [service]

# Check status
./scripts/manage_containers.sh status

# Update a backend
./scripts/manage_containers.sh update-backend v2.0.0 backend-v2

# Add/remove backends
./scripts/manage_containers.sh add-backend http://backend-v3:8082 v3.0.0
./scripts/manage_containers.sh remove-backend http://backend-v1:8082

# Health checks
./scripts/manage_containers.sh health

# Test endpoint
./scripts/manage_containers.sh test 12345
```

## Production Deployment

### Prerequisites

1. Models must be trained and available in `./models/`
2. Database must exist in `./data/collected/movie_data.db`
3. Docker and docker-compose installed

### Deployment Steps

1. **Prepare models and data:**
   ```bash
   # Train models (if not already done)
   python -m pipeline.cli run-all
   
   # Ensure database exists
   ls -lh data/collected/movie_data.db
   ```

2. **Build and start:**
   ```bash
   ./scripts/manage_containers.sh build
   ./scripts/manage_containers.sh start
   ```

3. **Verify deployment:**
   ```bash
   ./scripts/manage_containers.sh health
   ./scripts/manage_containers.sh test 12345
   ```

4. **Monitor:**
   ```bash
   ./scripts/manage_containers.sh logs
   ```

## Updating Models Without Downtime

1. **Train new model:**
   ```bash
   python -m pipeline.cli run-all
   ```

2. **Update one backend:**
   ```bash
   # Models are mounted as volumes, so they're automatically available
   # Just restart the backend to pick up new models
   docker-compose restart backend-v2
   ```

3. **Verify new backend is healthy:**
   ```bash
   curl http://localhost:8082/status | python3 -m json.tool
   ```

## Files

- `Dockerfile` - Inference service container
- `Dockerfile.lb` - Load balancer container
- `docker-compose.yml` - Orchestration configuration
- `load_balancer.py` - Load balancer implementation
- `scripts/manage_containers.sh` - Management script
- `.dockerignore` - Files to exclude from build

## Integration with Other Milestones

This containerization infrastructure supports:
- **Milestone 3 - Versioning**: Track model versions via load balancer
- **Milestone 3 - Monitoring**: Health checks and status endpoints
- **Milestone 3 - Automated Updates**: Scripts can be called from cron jobs
- **Milestone 3 - A/B Testing**: Route traffic to different model versions