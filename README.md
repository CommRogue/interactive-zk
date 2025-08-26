# ZNode Copier & Sync Tool for ZooKeeper

A powerful Python tool that uses Kazoo to copy zNodes and their children from ZooKeeper to a temporary directory, opens VSCode for editing, and provides real-time bidirectional synchronization between your local changes and ZooKeeper.

## ✨ Features

- 🚀 **Typer-based CLI** - Modern, intuitive command-line interface
- 📁 **Temporary Directory** - Automatic cleanup after usage
- 🔄 **Real-time Sync** - Watchdog-based file monitoring with configurable sync intervals
- 💻 **VSCode Integration** - Automatically opens VSCode on the copied directory
- 🎨 **Rich UI** - Beautiful console output with progress bars and colored text
- 📊 **Metadata Support** - Optional zNode metadata preservation
- 🛡️ **Error Handling** - Comprehensive error handling and recovery
- ⚡ **Performance** - Batched sync operations to reduce ZooKeeper stress

## 🚀 Quick Start

### Interactive Copy & Sync (Recommended)

```bash
# Copy zNode to temp directory, open VSCode, and start syncing
python main.py copy-and-sync /example

# Custom ZooKeeper host
python main.py copy-and-sync /config --hosts "zk-cluster:2181"

# Custom sync interval (10 seconds)
python main.py copy-and-sync /services --sync-interval 10

# Skip metadata files
python main.py copy-and-sync /config --no-metadata
```

### One-time Copy Only

```bash
# Copy zNode to permanent local directory
python main.py copy-only /example ./backup_directory

# Custom options
python main.py copy-only /config ./config_backup --hosts "zk1:2181" --no-data
```

## 📋 Prerequisites

- Python 3.13+
- ZooKeeper server running
- VSCode installed and `code` command available in PATH
- Required Python packages (automatically installed)

## 🛠️ Installation

```bash
# Using uv (recommended)
uv sync

# Or using pip
pip install -e .
```

## 📖 Usage Guide

### Command: `copy-and-sync`

This is the main command that provides the full interactive experience:

```bash
python main.py copy-and-sync <znode-path> [OPTIONS]
```

**Arguments:**
- `znode-path`: Path of the zNode to copy (required)

**Options:**
- `--hosts, -h`: ZooKeeper connection string (default: localhost:2181)
- `--timeout, -t`: Connection timeout in seconds (default: 10)
- `--sync-interval, -s`: Sync interval in seconds (default: 5)
- `--no-data`: Skip copying zNode data
- `--no-metadata`: Skip copying zNode metadata
- `--no-vscode`: Don't open VSCode automatically

**What happens:**
1. Creates a temporary directory
2. Copies the zNode and all children from ZooKeeper
3. Opens VSCode on the temporary directory
4. Starts watching for file changes
5. Syncs changes back to ZooKeeper every N seconds
6. Automatically cleans up when you press Ctrl+C

### Command: `copy-only`

For one-time copying without synchronization:

```bash
python main.py copy-only <znode-path> <local-dir> [OPTIONS]
```

**Arguments:**
- `znode-path`: Path of the zNode to copy (required)
- `local-dir`: Local directory to copy to (required)

**Options:**
- `--hosts, -h`: ZooKeeper connection string (default: localhost:2181)
- `--timeout, -t`: Connection timeout in seconds (default: 10)
- `--no-data`: Skip copying zNode data
- `--no-metadata`: Skip copying zNode metadata

## 🔄 How Synchronization Works

### File Change Detection
The tool uses `watchdog` to monitor the temporary directory for:
- File creation
- File modification
- File deletion
- File moves/renames

### Sync Strategy
- **Batched Operations**: Changes are collected and synced every N seconds (default: 5)
- **Smart Path Mapping**: Local file paths are automatically mapped to ZooKeeper paths
- **Parent Path Creation**: Ensures parent zNodes exist before creating children
- **Metadata Ignored**: `.metadata` files are not synced back to ZooKeeper

### Sync Operations
- **Create/Update**: New or modified files create/update corresponding zNodes
- **Delete**: Deleted files trigger zNode deletion (recursive)
- **Path Management**: Automatically creates missing parent paths

## 📁 Output Structure

The temporary directory mirrors your ZooKeeper zNode hierarchy:

```
temp_directory/
├── znode_name                    # zNode data (if any)
├── znode_name.metadata          # zNode metadata as JSON
├── child1/                      # Child zNode directory
│   ├── child1                   # Child zNode data
│   ├── child1.metadata          # Child zNode metadata
│   └── grandchild1/             # Grandchild zNode directory
│       ├── grandchild1          # Grandchild zNode data
│       └── grandchild1.metadata # Grandchild zNode metadata
└── child2/                      # Another child zNode
    ├── child2                   # Child zNode data
    └── child2.metadata          # Child zNode metadata
```

## 🎯 Use Cases

### Configuration Management
```bash
# Edit configuration in VSCode with real-time sync
python main.py copy-and-sync /config --sync-interval 3
```

### Service Registry Editing
```bash
# Edit service registry with immediate feedback
python main.py copy-and-sync /services --hosts "zk-cluster:2181"
```

### Development & Testing
```bash
# Quick one-time backup
python main.py copy-only /test-data ./test_backup
```

## ⚠️ Important Notes

### Temporary Directory
- **Automatic Cleanup**: The temporary directory is automatically deleted when you exit
- **No Persistence**: Don't rely on the temp directory for long-term storage
- **Cross-Platform**: Works on Windows, macOS, and Linux

### VSCode Integration
- **PATH Requirement**: The `code` command must be available in your system PATH
- **Fallback**: If VSCode can't be opened, the tool continues without it
- **Manual Opening**: You can manually open VSCode on the temp directory if needed

### ZooKeeper Sync
- **Rate Limiting**: Changes are batched every N seconds to avoid overwhelming ZooKeeper
- **Error Handling**: Sync errors are logged but don't stop the watching process
- **Path Validation**: Invalid paths are automatically corrected

## 🚨 Troubleshooting

### VSCode Won't Open
```bash
# Check if code command is available
which code  # Linux/macOS
where code  # Windows

# Install VSCode and add to PATH, or use --no-vscode flag
python main.py copy-and-sync /example --no-vscode
```

### Connection Issues
```bash
# Test ZooKeeper connection
telnet localhost 2181

# Use custom hosts
python main.py copy-and-sync /example --hosts "zk1:2181,zk2:2181"
```

### Permission Issues
- Check ZooKeeper ACLs
- Verify user permissions
- Ensure zNode exists and is accessible

### High CPU Usage
```bash
# Increase sync interval to reduce overhead
python main.py copy-and-sync /example --sync-interval 10
```

## 🔧 Advanced Usage

### Custom Sync Intervals
```bash
# Very frequent sync (1 second)
python main.py copy-and-sync /config --sync-interval 1

# Less frequent sync (30 seconds)
python main.py copy-and-sync /services --sync-interval 30
```

### Skip Data or Metadata
```bash
# Copy structure only
python main.py copy-and-sync /example --no-data

# Copy data without metadata
python main.py copy-and-sync /example --no-metadata
```

### Cluster Connections
```bash
# Connect to ZooKeeper cluster
python main.py copy-and-sync /config --hosts "zk1:2181,zk2:2181,zk3:2181"

# Custom timeout for slow networks
python main.py copy-and-sync /config --timeout 30
```

## 🎨 Rich Console Features

The tool uses Rich for beautiful console output:
- **Progress Bars**: Real-time progress during copying
- **Colored Text**: Different colors for different message types
- **Panels**: Beautiful bordered sections for important information
- **Emojis**: Visual indicators for different operations

## 🔮 Future Enhancements

Potential improvements for future versions:
- **Binary Data Support**: Handle non-text zNode data
- **Compression**: Compress large zNode hierarchies
- **Parallel Processing**: Multi-threaded copying for large datasets
- **Backup Verification**: Verify copied data integrity
- **Restore Functionality**: Restore from local backups to ZooKeeper
- **Web Interface**: Browser-based editing interface
- **Plugin System**: Extensible sync handlers

## 📄 License

This project is open source and available under the MIT License.

## 🤝 Contributing

Contributions are welcome! Please feel free to submit issues, feature requests, or pull requests.
