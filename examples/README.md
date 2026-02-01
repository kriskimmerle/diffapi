# diffapi Examples

This directory contains practical examples for using diffapi in various scenarios.

## Files

### `ci-github-actions.yml`
Complete GitHub Actions workflow that:
- Runs on a schedule (every 6 hours)
- Checks multiple API endpoints
- Stores snapshots as artifacts
- Creates issues on breaking changes

### `watch-config.json`
Sample configuration file for `diffapi watch` command.
Monitors multiple endpoints, including GitHub API examples.

### `cron-example.sh`
Bash script for running diffapi as a cron job.
Includes email alerts on breaking changes.

### `docker-example.sh`
Docker usage examples showing:
- Running diffapi in a container
- Multi-stage Dockerfile pattern

## Quick Test

To test diffapi with a public API:

```bash
# Record baseline
diffapi record https://jsonplaceholder.typicode.com/users/1

# Check for changes
diffapi diff https://jsonplaceholder.typicode.com/users/1

# Watch multiple endpoints
diffapi watch examples/watch-config.json
```

## CI Integration Tips

1. **Store snapshots in version control**: Commit `.diffapi/` directory to track schema evolution
2. **Use artifacts**: Store snapshots as CI artifacts for debugging
3. **Set up notifications**: Integrate with Slack, email, or GitHub issues
4. **Run on schedule**: Check external APIs regularly (e.g., every 6 hours)
5. **Use `--check` flag**: Exit with code 1 on breaking changes for CI gates
