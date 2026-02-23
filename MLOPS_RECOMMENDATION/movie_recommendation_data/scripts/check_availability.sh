#!/bin/bash
LOGFILE="availability_log.txt"
URL="http://localhost:8082/health"
while true; do
  ts=$(date '+%Y-%m-%d %H:%M:%S')
  code=$(curl -s -o /dev/null -w "%{http_code}" $URL)
  echo "$ts,$code" >> $LOGFILE
  sleep 60
done
