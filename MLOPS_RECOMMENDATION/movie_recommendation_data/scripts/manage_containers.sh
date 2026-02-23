#!/bin/bash
# Container management script for recommendation service
# Provides commands for building, starting, stopping, and updating containers

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

LB_URL=${LB_URL:-"http://localhost:8082"}

case "${1:-help}" in
    build)
        echo "Building Docker images..."
        docker build -t recommendation-service:latest -f Dockerfile .
        docker build -t recommendation-lb:latest -f Dockerfile.lb .
        echo "Build complete!"
        ;;
    
    start)
        echo "Starting containers with docker-compose..."
        docker-compose up -d
        echo "Waiting for services to be healthy..."
        sleep 10
        echo "Load balancer status:"
        curl -s "$LB_URL/status" | python3 -m json.tool || echo "Load balancer not ready yet"
        ;;
    
    stop)
        echo "Stopping containers..."
        docker-compose down
        ;;
    
    restart)
        echo "Restarting containers..."
        docker-compose restart
        ;;
    
    logs)
        SERVICE=${2:-""}
        if [ -z "$SERVICE" ]; then
            docker-compose logs -f
        else
            docker-compose logs -f "$SERVICE"
        fi
        ;;
    
    status)
        echo "=== Container Status ==="
        docker-compose ps
        echo ""
        echo "=== Load Balancer Status ==="
        curl -s "$LB_URL/status" | python3 -m json.tool || echo "Load balancer not responding"
        ;;
    
    update-backend)
        VERSION=${2:-"v$(date +%Y%m%d-%H%M%S)"}
        BACKEND_NAME=${3:-"backend-v2"}
        echo "Updating $BACKEND_NAME to version $VERSION..."
        
        # Build new image
        docker build -t recommendation-service:$VERSION -f Dockerfile .
        
        # Update the specific backend service
        docker-compose up -d --no-deps --build "$BACKEND_NAME"
        
        echo "Waiting for backend to be healthy..."
        sleep 15
        
        echo "Status:"
        docker-compose ps "$BACKEND_NAME"
        ;;
    
    add-backend)
        BACKEND_URL=${2}
        VERSION=${3:-"v$(date +%Y%m%d-%H%M%S)"}
        if [ -z "$BACKEND_URL" ]; then
            echo "Usage: $0 add-backend <backend-url> [version]"
            exit 1
        fi
        echo "Adding backend $BACKEND_URL (version: $VERSION)..."
        curl -X POST "$LB_URL/admin/backends" \
            -H "Content-Type: application/json" \
            -d "{\"url\": \"$BACKEND_URL\", \"version\": \"$VERSION\"}"
        echo ""
        ;;
    
    remove-backend)
        BACKEND_URL=${2}
        if [ -z "$BACKEND_URL" ]; then
            echo "Usage: $0 remove-backend <backend-url>"
            exit 1
        fi
        echo "Removing backend $BACKEND_URL..."
        curl -X DELETE "$LB_URL/admin/backends/$BACKEND_URL"
        echo ""
        ;;
    
    health)
        echo "=== Health Checks ==="
        echo "Load Balancer:"
        curl -s "$LB_URL/health" && echo "" || echo "FAILED"
        echo ""
        echo "Backend v1:"
        docker-compose exec -T backend-v1 curl -s http://localhost:8082/health || echo "FAILED"
        echo ""
        echo "Backend v2:"
        docker-compose exec -T backend-v2 curl -s http://localhost:8082/health || echo "FAILED"
        ;;
    
    test)
        USER_ID=${2:-"12345"}
        echo "Testing recommendation for user $USER_ID..."
        curl -s "$LB_URL/recommend/$USER_ID" | head -c 200
        echo ""
        ;;
    
    help|*)
        echo "Container Management Script"
        echo ""
        echo "Usage: $0 <command> [args...]"
        echo ""
        echo "Commands:"
        echo "  build              - Build Docker images"
        echo "  start              - Start all containers"
        echo "  stop               - Stop all containers"
        echo "  restart            - Restart all containers"
        echo "  logs [service]     - Show logs (optionally for specific service)"
        echo "  status             - Show container and load balancer status"
        echo "  update-backend [version] [name] - Update a backend to new version"
        echo "  add-backend <url> [version] - Add a backend to load balancer"
        echo "  remove-backend <url> - Remove a backend from load balancer"
        echo "  health             - Check health of all services"
        echo "  test [user_id]     - Test recommendation endpoint"
        echo "  help               - Show this help message"
        ;;
esac

