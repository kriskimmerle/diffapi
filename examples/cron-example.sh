#!/bin/bash
# Example cron job for monitoring API endpoints
# Add to crontab: 0 */6 * * * /path/to/cron-example.sh

# Set up environment
export PATH="/usr/local/bin:$PATH"
export API_TOKEN="your-api-token-here"

# Change to project directory
cd /path/to/your/project || exit 1

# Run diffapi checks
diffapi diff --check \
  -H "Authorization: Bearer $API_TOKEN" \
  https://api.example.com/v1/users

if [ $? -ne 0 ]; then
  # Breaking changes detected - send alert
  echo "Breaking API changes detected!" | mail -s "API Schema Alert" admin@example.com
  exit 1
fi

echo "API schema check passed"
exit 0
