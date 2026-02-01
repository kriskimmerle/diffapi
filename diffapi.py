#!/usr/bin/env python3
"""
diffapi - API response schema drift detector
Detect breaking changes in API responses over time.
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple, Optional


class SchemaExtractor:
    """Extract JSON schema from API responses."""
    
    @staticmethod
    def extract(data: Any, path: str = "$") -> Dict[str, Any]:
        """
        Recursively extract schema from JSON data.
        Returns a dict describing types, structure, and nullability.
        """
        if data is None:
            return {"type": "null", "path": path, "nullable": True}
        
        if isinstance(data, bool):
            return {"type": "boolean", "path": path, "nullable": False}
        
        if isinstance(data, int):
            return {"type": "integer", "path": path, "nullable": False}
        
        if isinstance(data, float):
            return {"type": "number", "path": path, "nullable": False}
        
        if isinstance(data, str):
            return {"type": "string", "path": path, "nullable": False}
        
        if isinstance(data, list):
            if len(data) == 0:
                return {
                    "type": "array",
                    "path": path,
                    "items": {"type": "unknown"},
                    "nullable": False
                }
            # Sample first item to infer array type
            item_schema = SchemaExtractor.extract(data[0], f"{path}[0]")
            return {
                "type": "array",
                "path": path,
                "items": item_schema,
                "nullable": False
            }
        
        if isinstance(data, dict):
            fields = {}
            for key, value in data.items():
                fields[key] = SchemaExtractor.extract(value, f"{path}.{key}")
            return {
                "type": "object",
                "path": path,
                "fields": fields,
                "nullable": False
            }
        
        return {"type": "unknown", "path": path, "nullable": False}


class SchemaDiffer:
    """Compare two schemas and detect changes."""
    
    def __init__(self):
        self.changes = []
    
    def diff(self, old_schema: Dict, new_schema: Dict, path: str = "$") -> List[Dict]:
        """
        Compare two schemas and return list of changes.
        Each change has: type, severity, path, old_value, new_value
        """
        self.changes = []
        self._diff_recursive(old_schema, new_schema, path)
        return self.changes
    
    def _diff_recursive(self, old: Dict, new: Dict, path: str):
        """Recursively compare schemas."""
        
        # Type changed
        if old.get("type") != new.get("type"):
            self.changes.append({
                "type": "type_changed",
                "severity": "BREAKING",
                "path": path,
                "old_type": old.get("type"),
                "new_type": new.get("type")
            })
            return  # Stop comparing if types differ
        
        # Nullable changed
        if old.get("nullable") != new.get("nullable"):
            severity = "WARNING" if new.get("nullable") else "BREAKING"
            self.changes.append({
                "type": "nullable_changed",
                "severity": severity,
                "path": path,
                "old_nullable": old.get("nullable"),
                "new_nullable": new.get("nullable")
            })
        
        # Object field changes
        if old.get("type") == "object" and new.get("type") == "object":
            old_fields = old.get("fields", {})
            new_fields = new.get("fields", {})
            
            # Removed fields
            for field_name in old_fields:
                if field_name not in new_fields:
                    self.changes.append({
                        "type": "field_removed",
                        "severity": "BREAKING",
                        "path": f"{path}.{field_name}",
                        "field": field_name
                    })
            
            # Added fields
            for field_name in new_fields:
                if field_name not in old_fields:
                    self.changes.append({
                        "type": "field_added",
                        "severity": "INFO",
                        "path": f"{path}.{field_name}",
                        "field": field_name
                    })
            
            # Changed fields
            for field_name in old_fields:
                if field_name in new_fields:
                    self._diff_recursive(
                        old_fields[field_name],
                        new_fields[field_name],
                        f"{path}.{field_name}"
                    )
        
        # Array item changes
        if old.get("type") == "array" and new.get("type") == "array":
            old_items = old.get("items", {})
            new_items = new.get("items", {})
            self._diff_recursive(old_items, new_items, f"{path}[*]")


class SnapshotManager:
    """Manage schema snapshots in .diffapi/ directory."""
    
    def __init__(self, base_dir: str = ".diffapi"):
        self.base_dir = Path(base_dir)
        self.schemas_dir = self.base_dir / "schemas"
        self.schemas_dir.mkdir(parents=True, exist_ok=True)
    
    def _url_to_filename(self, url: str) -> str:
        """Convert URL to safe filename."""
        url_hash = hashlib.sha256(url.encode()).hexdigest()[:12]
        safe_url = url.replace("https://", "").replace("http://", "")
        safe_url = "".join(c if c.isalnum() or c in "-_." else "_" for c in safe_url)
        return f"{safe_url}_{url_hash}"
    
    def save_snapshot(self, url: str, schema: Dict, response_data: Any, max_snapshots: int = 10):
        """Save a schema snapshot with timestamp."""
        filename_base = self._url_to_filename(url)
        timestamp = datetime.utcnow().isoformat().replace(":", "-")
        
        snapshot = {
            "url": url,
            "timestamp": timestamp,
            "schema": schema,
            "sample_response": response_data
        }
        
        # Save current snapshot
        snapshot_file = self.schemas_dir / f"{filename_base}_{timestamp}.json"
        with open(snapshot_file, "w") as f:
            json.dump(snapshot, f, indent=2)
        
        # Update latest symlink
        latest_file = self.schemas_dir / f"{filename_base}_latest.json"
        if latest_file.exists():
            latest_file.unlink()
        with open(latest_file, "w") as f:
            json.dump(snapshot, f, indent=2)
        
        # Clean up old snapshots
        self._cleanup_old_snapshots(filename_base, max_snapshots)
        
        return snapshot_file
    
    def _cleanup_old_snapshots(self, filename_base: str, max_snapshots: int):
        """Keep only the N most recent snapshots."""
        snapshots = sorted(
            self.schemas_dir.glob(f"{filename_base}_*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )
        
        # Skip the _latest.json file
        snapshots = [s for s in snapshots if not s.name.endswith("_latest.json")]
        
        # Delete oldest snapshots
        for old_snapshot in snapshots[max_snapshots:]:
            old_snapshot.unlink()
    
    def get_latest_snapshot(self, url: str) -> Optional[Dict]:
        """Get the latest snapshot for a URL."""
        filename_base = self._url_to_filename(url)
        latest_file = self.schemas_dir / f"{filename_base}_latest.json"
        
        if not latest_file.exists():
            return None
        
        with open(latest_file) as f:
            return json.load(f)
    
    def list_snapshots(self, url: str) -> List[Dict]:
        """List all snapshots for a URL."""
        filename_base = self._url_to_filename(url)
        snapshots = []
        
        for snapshot_file in sorted(self.schemas_dir.glob(f"{filename_base}_*.json")):
            if snapshot_file.name.endswith("_latest.json"):
                continue
            with open(snapshot_file) as f:
                snapshots.append(json.load(f))
        
        return sorted(snapshots, key=lambda s: s["timestamp"], reverse=True)


class APIFetcher:
    """Fetch API responses."""
    
    @staticmethod
    def fetch(url: str, headers: Optional[Dict[str, str]] = None) -> Tuple[Any, int]:
        """
        Fetch JSON from URL.
        Returns (data, status_code)
        """
        req = urllib.request.Request(url)
        
        if headers:
            for key, value in headers.items():
                req.add_header(key, value)
        
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                data = json.loads(response.read().decode())
                return data, response.status
        except urllib.error.HTTPError as e:
            return None, e.code
        except urllib.error.URLError as e:
            print(f"Error fetching URL: {e}", file=sys.stderr)
            return None, 0
        except json.JSONDecodeError as e:
            print(f"Error parsing JSON: {e}", file=sys.stderr)
            return None, 0


class Reporter:
    """Format and display diff results."""
    
    @staticmethod
    def print_changes(changes: List[Dict], output_format: str = "text"):
        """Print changes in specified format."""
        if output_format == "json":
            print(json.dumps(changes, indent=2))
            return
        
        if not changes:
            print("✅ No changes detected")
            return
        
        breaking = [c for c in changes if c["severity"] == "BREAKING"]
        warnings = [c for c in changes if c["severity"] == "WARNING"]
        info = [c for c in changes if c["severity"] == "INFO"]
        
        if breaking:
            print(f"\n🚨 BREAKING CHANGES ({len(breaking)}):")
            for change in breaking:
                Reporter._print_change(change)
        
        if warnings:
            print(f"\n⚠️  WARNINGS ({len(warnings)}):")
            for change in warnings:
                Reporter._print_change(change)
        
        if info:
            print(f"\nℹ️  INFO ({len(info)}):")
            for change in info:
                Reporter._print_change(change)
        
        return len(breaking) > 0
    
    @staticmethod
    def _print_change(change: Dict):
        """Print a single change."""
        change_type = change["type"]
        path = change["path"]
        
        if change_type == "field_removed":
            print(f"  - Field removed: {path}")
        elif change_type == "field_added":
            print(f"  + Field added: {path}")
        elif change_type == "type_changed":
            print(f"  ~ Type changed at {path}: {change['old_type']} → {change['new_type']}")
        elif change_type == "nullable_changed":
            old_null = change['old_nullable']
            new_null = change['new_nullable']
            print(f"  ~ Nullable changed at {path}: {old_null} → {new_null}")


def cmd_record(args):
    """Record a schema snapshot."""
    headers = {}
    if args.header:
        for header in args.header:
            key, value = header.split(":", 1)
            headers[key.strip()] = value.strip()
    
    print(f"Fetching {args.url}...")
    data, status_code = APIFetcher.fetch(args.url, headers)
    
    if data is None:
        print(f"❌ Failed to fetch (HTTP {status_code})", file=sys.stderr)
        return 1
    
    print(f"✅ Response received (HTTP {status_code})")
    
    schema = SchemaExtractor.extract(data)
    
    manager = SnapshotManager(args.base_dir)
    snapshot_file = manager.save_snapshot(args.url, schema, data, args.max_snapshots)
    
    print(f"📸 Snapshot saved: {snapshot_file}")
    return 0


def cmd_diff(args):
    """Compare current response against latest snapshot."""
    headers = {}
    if args.header:
        for header in args.header:
            key, value = header.split(":", 1)
            headers[key.strip()] = value.strip()
    
    manager = SnapshotManager(args.base_dir)
    latest = manager.get_latest_snapshot(args.url)
    
    if not latest:
        print(f"❌ No snapshot found for {args.url}", file=sys.stderr)
        print(f"   Run: diffapi record {args.url}", file=sys.stderr)
        return 1
    
    print(f"Fetching {args.url}...")
    data, status_code = APIFetcher.fetch(args.url, headers)
    
    if data is None:
        print(f"❌ Failed to fetch (HTTP {status_code})", file=sys.stderr)
        return 1
    
    print(f"✅ Response received (HTTP {status_code})")
    
    new_schema = SchemaExtractor.extract(data)
    
    differ = SchemaDiffer()
    changes = differ.diff(latest["schema"], new_schema)
    
    print(f"\n📊 Comparing against snapshot from {latest['timestamp']}")
    
    has_breaking = Reporter.print_changes(changes, args.format)
    
    # Save new snapshot if requested
    if args.save:
        snapshot_file = manager.save_snapshot(args.url, new_schema, data, args.max_snapshots)
        print(f"\n📸 New snapshot saved: {snapshot_file}")
    
    # Exit with error if breaking changes and --check mode
    if args.check and has_breaking:
        return 1
    
    return 0


def cmd_history(args):
    """Show snapshot history for a URL."""
    manager = SnapshotManager(args.base_dir)
    snapshots = manager.list_snapshots(args.url)
    
    if not snapshots:
        print(f"No snapshots found for {args.url}")
        return 0
    
    print(f"📚 Snapshot history for {args.url}:\n")
    for snapshot in snapshots:
        print(f"  {snapshot['timestamp']}")
    
    print(f"\nTotal: {len(snapshots)} snapshots")
    return 0


def cmd_watch(args):
    """Monitor multiple endpoints from config file."""
    if not os.path.exists(args.config):
        print(f"❌ Config file not found: {args.config}", file=sys.stderr)
        return 1
    
    with open(args.config) as f:
        config = json.load(f)
    
    endpoints = config.get("endpoints", [])
    
    if not endpoints:
        print("❌ No endpoints defined in config", file=sys.stderr)
        return 1
    
    print(f"🔍 Watching {len(endpoints)} endpoints...\n")
    
    has_breaking = False
    
    for endpoint in endpoints:
        url = endpoint.get("url")
        headers = endpoint.get("headers", {})
        
        print(f"Checking {url}...")
        
        manager = SnapshotManager(args.base_dir)
        latest = manager.get_latest_snapshot(url)
        
        if not latest:
            print(f"  ⚠️  No baseline snapshot - recording...")
            data, status_code = APIFetcher.fetch(url, headers)
            if data:
                schema = SchemaExtractor.extract(data)
                manager.save_snapshot(url, schema, data)
                print(f"  ✅ Baseline recorded")
            continue
        
        data, status_code = APIFetcher.fetch(url, headers)
        
        if data is None:
            print(f"  ❌ Failed to fetch (HTTP {status_code})")
            continue
        
        new_schema = SchemaExtractor.extract(data)
        differ = SchemaDiffer()
        changes = differ.diff(latest["schema"], new_schema)
        
        if not changes:
            print(f"  ✅ No changes")
        else:
            breaking = [c for c in changes if c["severity"] == "BREAKING"]
            if breaking:
                has_breaking = True
                print(f"  🚨 {len(breaking)} BREAKING changes detected")
            Reporter.print_changes(changes, "text")
            
            if args.save:
                manager.save_snapshot(url, new_schema, data)
        
        print()
    
    if args.check and has_breaking:
        return 1
    
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="diffapi - Detect API response schema drift",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Record a baseline schema
  diffapi record https://api.example.com/users

  # Check for changes
  diffapi diff https://api.example.com/users

  # Check and save if changed
  diffapi diff --save https://api.example.com/users

  # CI mode (exit 1 on breaking changes)
  diffapi diff --check https://api.example.com/users

  # With authentication
  diffapi record -H "Authorization: Bearer token123" https://api.example.com/users

  # Watch multiple endpoints
  diffapi watch config.yaml
        """
    )
    
    parser.add_argument(
        "--base-dir",
        default=".diffapi",
        help="Base directory for snapshots (default: .diffapi)"
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # Record command
    record_parser = subparsers.add_parser("record", help="Record a schema snapshot")
    record_parser.add_argument("url", help="API endpoint URL")
    record_parser.add_argument(
        "-H", "--header",
        action="append",
        help="HTTP header (can be used multiple times)"
    )
    record_parser.add_argument(
        "--max-snapshots",
        type=int,
        default=10,
        help="Maximum snapshots to keep per endpoint (default: 10)"
    )
    
    # Diff command
    diff_parser = subparsers.add_parser("diff", help="Compare against latest snapshot")
    diff_parser.add_argument("url", help="API endpoint URL")
    diff_parser.add_argument(
        "-H", "--header",
        action="append",
        help="HTTP header (can be used multiple times)"
    )
    diff_parser.add_argument(
        "--save",
        action="store_true",
        help="Save new snapshot after comparison"
    )
    diff_parser.add_argument(
        "--check",
        action="store_true",
        help="Exit with code 1 if breaking changes detected (CI mode)"
    )
    diff_parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format (default: text)"
    )
    diff_parser.add_argument(
        "--max-snapshots",
        type=int,
        default=10,
        help="Maximum snapshots to keep per endpoint (default: 10)"
    )
    
    # History command
    history_parser = subparsers.add_parser("history", help="Show snapshot history")
    history_parser.add_argument("url", help="API endpoint URL")
    
    # Watch command
    watch_parser = subparsers.add_parser("watch", help="Monitor endpoints from config")
    watch_parser.add_argument("config", help="Config file path (YAML or JSON)")
    watch_parser.add_argument(
        "--save",
        action="store_true",
        help="Save new snapshots when changes detected"
    )
    watch_parser.add_argument(
        "--check",
        action="store_true",
        help="Exit with code 1 if breaking changes detected (CI mode)"
    )
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 1
    
    if args.command == "record":
        return cmd_record(args)
    elif args.command == "diff":
        return cmd_diff(args)
    elif args.command == "history":
        return cmd_history(args)
    elif args.command == "watch":
        return cmd_watch(args)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
