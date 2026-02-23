# A/B Testing - Testing Guide

This guide walks you through testing your A/B testing implementation step by step.

## Prerequisites

1. **Docker and Docker Compose installed**
   ```bash
   docker --version
   docker-compose --version
   ```

2. **Models trained** (at least one model file)
   ```bash
   ls -lh models/*.pkl
   ```

3. **Database available** (for cold-start)
   ```bash
   ls -lh data/collected/movie_data.db
   ```

## Step 1: Start Services

```bash
cd movie_recommendation_data

# Build and start containers
docker-compose up -d --build

# Wait for services to be healthy (30-60 seconds)
sleep 30

# Check status
docker-compose ps
```

Expected output: All services should show "Up" and "healthy".

## Step 2: Verify Services Are Running

```bash
# Check load balancer health
curl http://localhost:8082/health

# Check load balancer status
curl http://localhost:8082/status | python3 -m json.tool
```

Expected: Should return status with backends listed.

## Step 3: Run Automated Test Suite

```bash
# Run comprehensive test suite
./scripts/test_ab_testing.sh
```

This will test:
- ✅ Load balancer connectivity
- ✅ Backend registration
- ✅ A/B test enabling/disabling
- ✅ Consistent user assignment
- ✅ Traffic split accuracy
- ✅ Response headers
- ✅ Recommendation endpoint

## Step 4: Manual Testing

### 4.1 Configure Backends

```bash
# Tag backend-v1 as control group
curl -X POST http://localhost:8082/admin/backends \
  -H "Content-Type: application/json" \
  -d '{"url": "http://backend-v1:8082", "version": "control"}'

# Tag backend-v2 as treatment group
curl -X POST http://localhost:8082/admin/backends \
  -H "Content-Type: application/json" \
  -d '{"url": "http://backend-v2:8082", "version": "treatment"}'
```

### 4.2 Enable A/B Testing

```bash
# Enable with 50/50 split
./scripts/manage_ab_test.sh enable 0.5

# Or via API
curl -X POST http://localhost:8082/admin/ab-test \
  -H "Content-Type: application/json" \
  -d '{"enabled": true, "split": 0.5}'
```

### 4.3 Test User Assignment

```bash
# Test same user multiple times (should get same group)
for i in {1..5}; do
  echo "Request $i:"
  curl -s -I http://localhost:8082/recommend/user_12345 | grep -i "x-ab-group"
done
```

**Expected**: All requests should return the same `X-AB-Group` header value.

### 4.4 Test Traffic Split

```bash
# Test 20 different users
control=0
treatment=0

for i in {1..20}; do
  group=$(curl -s -I http://localhost:8082/recommend/user_$i | grep -i "x-ab-group" | cut -d' ' -f2 | tr -d '\r')
  if [ "$group" = "control" ]; then
    ((control++))
  elif [ "$group" = "treatment" ]; then
    ((treatment++))
  fi
done

echo "Control: $control, Treatment: $treatment"
```

**Expected**: Approximately 50/50 split (e.g., 8-12 users in each group).

### 4.5 Test Recommendations

```bash
# Get recommendations for a user
curl http://localhost:8082/recommend/12345

# Check response headers
curl -I http://localhost:8082/recommend/12345 | grep -i "x-ab-group\|x-model-version"
```

**Expected**: 
- Returns comma-separated movie IDs
- Headers include `X-AB-Group` and `X-Model-Version`

### 4.6 Check Status

```bash
# View A/B test configuration
./scripts/manage_ab_test.sh status

# Or via API
curl http://localhost:8082/status | python3 -m json.tool
```

**Expected**: Shows A/B test enabled with current split configuration.

## Step 5: Test Different Configurations

### 5.1 Test 90/10 Split

```bash
./scripts/manage_ab_test.sh configure true 0.1 control treatment

# Test assignment
for i in {1..50}; do
  curl -s -I http://localhost:8082/recommend/split_test_$i | grep -i "x-ab-group"
done | sort | uniq -c
```

**Expected**: ~90% control, ~10% treatment.

### 5.2 Test Disable/Enable

```bash
# Disable
./scripts/manage_ab_test.sh disable

# Make a request (should not have A/B headers)
curl -I http://localhost:8082/recommend/test_user | grep -i "x-ab-group"

# Re-enable
./scripts/manage_ab_test.sh enable 0.5
```

## Step 6: Test Evaluation Script

### 6.1 Create Sample Telemetry Data (if needed)

If you don't have telemetry data yet, you can create a minimal test:

```bash
# Ensure telemetry directory exists
mkdir -p data/telemetry/events

# Create a sample event file (optional - for testing evaluation script)
cat > data/telemetry/events/$(date +%Y-%m-%d).jsonl << EOF
{"type": "recommendation", "ts": "2025-01-15T10:00:00Z", "user_id": "user1", "status": 200, "movies": ["movie1", "movie2"], "response_time_ms": 120, "model_id": "control"}
{"type": "recommendation", "ts": "2025-01-15T10:01:00Z", "user_id": "user2", "status": 200, "movies": ["movie3", "movie4"], "response_time_ms": 115, "model_id": "treatment"}
{"type": "watch", "ts": "2025-01-15T10:05:00Z", "user_id": "user1", "movie_id": "movie1", "minute": 1}
{"type": "rating", "ts": "2025-01-15T10:10:00Z", "user_id": "user2", "movie_id": "movie3", "rating": 4}
EOF
```

### 6.2 Run Evaluation

```bash
# Run evaluation script
python3 -m ab_testing.evaluate \
  --telemetry-dir data/telemetry/events \
  --output ../reports/ab_test_results.json

# View results
cat ../reports/ab_test_results.json | python3 -m json.tool
```

**Expected**: JSON report with metrics and statistical tests.

## Step 7: Check Logs

```bash
# View load balancer logs
docker-compose logs load-balancer | grep -i "a/b\|ab test"

# View backend logs
docker-compose logs backend-v1 | tail -20
docker-compose logs backend-v2 | tail -20
```

**Expected**: Logs should show A/B test assignments and routing decisions.

## Troubleshooting

### Issue: Load balancer not responding

```bash
# Check if containers are running
docker-compose ps

# Check logs
docker-compose logs load-balancer

# Restart if needed
docker-compose restart load-balancer
```

### Issue: Users not getting assigned consistently

1. Check A/B testing is enabled:
   ```bash
   curl http://localhost:8082/status | python3 -m json.tool | grep -A 5 "ab_test"
   ```

2. Verify backend tags:
   ```bash
   curl http://localhost:8082/status | python3 -m json.tool | grep -A 2 "backends"
   ```

3. Check load balancer logs for assignment messages

### Issue: Traffic split not working

1. Verify split configuration:
   ```bash
   ./scripts/manage_ab_test.sh status
   ```

2. Test with more users (hash-based splits need larger samples)

3. Check that both backends are healthy

### Issue: Evaluation script fails

1. Check telemetry directory exists:
   ```bash
   ls -la data/telemetry/events/
   ```

2. Verify JSONL files are valid:
   ```bash
   head -1 data/telemetry/events/*.jsonl | python3 -m json.tool
   ```

3. Install scipy if needed:
   ```bash
   pip install scipy
   ```

## Quick Test Checklist

- [ ] Services start successfully
- [ ] Load balancer health check passes
- [ ] Backends can be added with version tags
- [ ] A/B testing can be enabled/disabled
- [ ] Same user gets same group consistently
- [ ] Traffic split is approximately correct
- [ ] Response headers include A/B group info
- [ ] Recommendations are returned correctly
- [ ] Status endpoint shows A/B configuration
- [ ] Evaluation script runs without errors

## Next Steps

After testing passes:

1. **Deploy different models** to backend-v1 and backend-v2
2. **Run a real experiment** with production traffic
3. **Collect telemetry** for sufficient duration
4. **Run evaluation** to get statistical results
5. **Make decision** based on results

## Support

If tests fail:
1. Check the error messages in the test output
2. Review logs: `docker-compose logs`
3. Verify configuration: `./scripts/manage_ab_test.sh status`
4. Check this guide's troubleshooting section

