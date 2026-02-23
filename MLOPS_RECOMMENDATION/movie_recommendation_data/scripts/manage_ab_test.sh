#!/bin/bash
# A/B Testing Management Script
# Provides commands for configuring and managing A/B tests

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_DIR"

LB_URL=${LB_URL:-"http://localhost:8082"}

case "${1:-help}" in
    enable)
        SPLIT=${2:-0.5}
        echo "Enabling A/B testing with ${SPLIT} split..."
        curl -X POST "$LB_URL/admin/ab-test" \
            -H "Content-Type: application/json" \
            -d "{\"enabled\": true, \"split\": $SPLIT}" \
            | python3 -m json.tool
        ;;
    
    disable)
        echo "Disabling A/B testing..."
        curl -X POST "$LB_URL/admin/ab-test" \
            -H "Content-Type: application/json" \
            -d "{\"enabled\": false}" \
            | python3 -m json.tool
        ;;
    
    configure)
        ENABLED=${2:-true}
        SPLIT=${3:-0.5}
        GROUP_A=${4:-control}
        GROUP_B=${5:-treatment}
        echo "Configuring A/B test: enabled=$ENABLED, split=$SPLIT, group_a=$GROUP_A, group_b=$GROUP_B"
        curl -X POST "$LB_URL/admin/ab-test" \
            -H "Content-Type: application/json" \
            -d "{\"enabled\": $ENABLED, \"split\": $SPLIT, \"group_a_tag\": \"$GROUP_A\", \"group_b_tag\": \"$GROUP_B\"}" \
            | python3 -m json.tool
        ;;
    
    status)
        echo "=== A/B Test Status ==="
        curl -s "$LB_URL/status" | python3 -c "
import sys, json
data = json.load(sys.stdin)
ab = data.get('ab_test', {})
print(f\"Enabled: {ab.get('enabled', False)}\")
print(f\"Split: {ab.get('split', 0.5)}\")
print(f\"Group A: {ab.get('group_a_tag', 'control')}\")
print(f\"Group B: {ab.get('group_b_tag', 'treatment')}\")
print(f\"\\nBackends:\")
for b in data.get('backends', []):
    print(f\"  - {b['url']}: version={b['version']}, healthy={b['healthy']}\")
"
        ;;
    
    test-assignment)
        USER_ID=${2:-12345}
        echo "Testing A/B assignment for user $USER_ID..."
        curl -s "$LB_URL/recommend/$USER_ID" -v 2>&1 | grep -i "x-ab-group\|x-model-version" || echo "No A/B headers found"
        ;;
    
    evaluate)
        echo "Running A/B test evaluation..."
        python3 -m ab_testing.evaluate \
            --telemetry-dir data/telemetry/events \
            --log-dir data/telemetry/logs \
            --output ../reports/ab_test_results.json
        ;;
    
    help|*)
        echo "A/B Testing Management Script"
        echo ""
        echo "Usage: $0 <command> [args...]"
        echo ""
        echo "Commands:"
        echo "  enable [split]              - Enable A/B testing (default split: 0.5)"
        echo "  disable                     - Disable A/B testing"
        echo "  configure [enabled] [split] [group_a] [group_b] - Configure A/B test"
        echo "  status                      - Show A/B test status"
        echo "  test-assignment [user_id]   - Test which group a user is assigned to"
        echo "  evaluate                    - Run statistical evaluation of A/B test"
        echo "  help                        - Show this help message"
        echo ""
        echo "Examples:"
        echo "  $0 enable 0.5              # Enable 50/50 split"
        echo "  $0 enable 0.1               # Enable 10/90 split (10% to treatment)"
        echo "  $0 configure true 0.5 control treatment"
        echo "  $0 test-assignment 12345    # Test assignment for user 12345"
        ;;
esac

