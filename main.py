import hashlib
import os
import json
import shutil
import threading
import time
import tempfile
import subprocess
import platform
from pathlib import Path
from typing import Optional
from kazoo.client import KazooClient
from kazoo.exceptions import NoNodeError, ZookeeperError
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import typer
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.panel import Panel
from rich.text import Text

app = typer.Typer()
console = Console()


class ZNodeCopier:
    def __init__(self, hosts='localhost:2181', timeout=10):
        """Initialize the ZNode copier with ZooKeeper connection details."""
        self.hosts = hosts
        self.timeout = timeout
        self.zk = None
        
    def connect(self):
        """Connect to ZooKeeper."""
        try:
            self.zk = KazooClient(hosts=self.hosts, timeout=self.timeout)
            self.zk.start()
            console.print(f"✅ Connected to ZooKeeper at {self.hosts}", style="green")
            return True
        except Exception as e:
            console.print(f"❌ Failed to connect to ZooKeeper: {e}", style="red")
            return False
    
    def disconnect(self):
        """Disconnect from ZooKeeper."""
        if self.zk:
            self.zk.stop()
            self.zk.close()
            console.print("🔌 Disconnected from ZooKeeper", style="yellow")
    
    def copy_znode_to_local(self, znode_path: str, local_dir: str, include_data: bool = True):
        """
        Copy a parent zNode and all its children to a local directory.
        
        Args:
            znode_path: Path of the zNode to copy
            local_dir: Local directory to copy to
            include_data: Whether to include zNode data
        """
        if not self.zk:
            console.print("❌ Not connected to ZooKeeper", style="red")
            return False
        
        
        # Copy the zNode and its children
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console
        ) as progress:
            task = progress.add_task(f"Copying zNode {znode_path}...", total=None)
            success = self._copy_znode_recursive(znode_path, local_dir, include_data, progress, task)
        
        if success:
            console.print(f"✅ Successfully copied zNode {znode_path} to {local_dir}", style="green")
        else:
            console.print(f"❌ Failed to copy zNode {znode_path}", style="red")
        
        return success
    
    def _copy_znode_recursive(self, znode_path: str, local_dir: str, include_data: bool, progress, task):
        """Recursively copy a zNode and its children."""
        try:
            children = self.zk.get_children(znode_path)

            if not children:
                data, _ = self.zk.get(znode_path)
                
                local_file_path = os.path.join(local_dir, os.path.basename(znode_path))
                with open(local_file_path, 'w', encoding='utf-8') as f:
                    if data:
                        f.write(data.decode('utf-8'))
                progress.update(task, description=f"Copied data zNode: {znode_path}")
            else: 
                for child in children:
                    child_path = f"{znode_path}/{child}" if znode_path != '/' else f"/{child}"
                    child_local_dir = os.path.join(local_dir, os.path.basename(znode_path))
                    
                    # Create child directory if it doesn't exist
                    Path(child_local_dir).mkdir(parents=True, exist_ok=True)
                    
                    # Recursively copy child
                    self._copy_znode_recursive(child_path, child_local_dir, include_data, progress, task)
            
            return True
            
        except NoNodeError:
            console.print(f"⚠️ zNode {znode_path} does not exist", style="yellow")
            return False
        except Exception as e:
            console.print(f"❌ Error copying zNode {znode_path}: {e}", style="red")
            return False


class ZooKeeperSyncHandler(FileSystemEventHandler):
    """Watchdog handler for syncing local changes back to ZooKeeper."""
    
    def __init__(self, zk_copier: ZNodeCopier, temp_dir: str, znode_path: str, sync_interval: int = 5):
        self.zk_copier = zk_copier
        self.temp_dir = temp_dir
        self.znode_path = znode_path
        self.sync_interval = sync_interval
        self.last_sync = 0
        self.pending_changes = dict()
        self.modification_hashes = dict()
        self.scheduled_sync = None
        
    def on_created(self, event):
        if not event.is_directory:
            self._schedule_sync(event.src_path, "created")
    
    def on_modified(self, event):
        if not event.is_directory:
            editHash = hashlib.md5(open(event.src_path, 'rb').read()).hexdigest()

            if self.modification_hashes.get(event.src_path) != editHash:
                self._schedule_sync(event.src_path, "modified")
                self.modification_hashes[event.src_path] = editHash
    
    def on_deleted(self, event):
        if not event.is_directory:
            self._schedule_sync(event.src_path, "deleted")
    
    def _schedule_sync(self, file_path: str, change_type: str):
        """Schedule a sync operation."""
        console.print(f"🔄 [yellow]{change_type}: [green] {file_path}")
        current_time = time.time()
        self.pending_changes[file_path] = change_type
        lastSyncDelta = current_time - self.last_sync

        if lastSyncDelta >= self.sync_interval:
            self._sync_changes()
        else: 
            if not self.scheduled_sync or not self.scheduled_sync.is_alive():
                self.scheduled_sync = threading.Timer(self.sync_interval - lastSyncDelta, self._sync_changes)
                console.print(f"🔄 Scheduling sync in {self.sync_interval - lastSyncDelta} seconds", style="blue")
                self.scheduled_sync.start()
    
    def _sync_changes(self):
        """Sync pending changes to ZooKeeper."""
        if not self.pending_changes:
            return
        
        console.print(f"🔄 Syncing {len(self.pending_changes)} changes to ZooKeeper...", style="blue")
        
        for file_path, change_type in self.pending_changes.items():
            try:
                self._sync_file_change(file_path, change_type)
            except Exception as e:
                console.print(f"❌ Error syncing {file_path}: {e}", style="red")
        
        self.pending_changes.clear()
        self.modification_hashes.clear()
        self.last_sync = time.time()
        console.print("✅ Sync completed", style="green")
    
    def _sync_file_change(self, file_path: str, change_type: str):
        """Sync a single file change to ZooKeeper."""
        # Calculate relative path from temp directory
        rel_path = os.path.relpath(file_path, self.temp_dir)
        
        # Convert to ZooKeeper path
        zk_path = os.path.join(self.znode_path, rel_path).replace('\\', '/')
        
        if change_type == "created" or change_type == "modified":
            # Create or update zNode
            if os.path.exists(file_path):
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                # Ensure parent path exists
                parent_path = os.path.dirname(zk_path)
                if parent_path != self.znode_path:
                    self._ensure_path_exists(parent_path)
                
                # Create or set data
                if self.zk_copier.zk.exists(zk_path):
                    self.zk_copier.zk.set(zk_path, content.encode('utf-8'))
                    console.print(f"📝 Updated: {zk_path}", style="blue")
                else:
                    self.zk_copier.zk.create(zk_path, content.encode('utf-8'), makepath=True)
                    console.print(f"➕ Created: {zk_path}", style="green")
        
        elif change_type == "deleted":
            # Delete zNode if it exists
            if self.zk_copier.zk.exists(zk_path):
                self.zk_copier.zk.delete(zk_path, recursive=True)
                console.print(f"🗑️ Deleted: {zk_path}", style="red")
    
    def _ensure_path_exists(self, path: str):
        """Ensure a ZooKeeper path exists."""
        if path == self.znode_path:
            return
        
        if not self.zk_copier.zk.exists(path):
            self.zk_copier.zk.create(path, b"", makepath=True)


def open_vscode(directory: str):
    """Open VSCode on the specified directory and return the process."""
    try:
        # Start VSCode as a subprocess and return it
        process = subprocess.Popen([shutil.which("code"), "--new-window", "--wait",directory], env=os.environ.copy())
        console.print(f"🚀 Opened VSCode on {directory} (PID: {process.pid})", style="green")
        return process
    except subprocess.CalledProcessError:
        console.print("❌ Failed to open VSCode. Make sure 'code' command is available in PATH", style="red")
        return None
    except FileNotFoundError as e:
        console.print("❌ VSCode command 'code' not found. Please install VSCode and add it to PATH", style="red")
        return None


@app.command()
def copy_and_sync(
    znode_path: str = typer.Argument(..., help="Path of the zNode to copy"),
    hosts: str = typer.Option("localhost:2181", "--hosts", "-h", help="ZooKeeper connection string"),
    timeout: int = typer.Option(10, "--timeout", "-t", help="Connection timeout in seconds"),
    sync_interval: int = typer.Option(5, "--sync-interval", "-s", help="Sync interval in seconds"),
    no_data: bool = typer.Option(False, "--no-data", help="Skip copying zNode data"),
    no_vscode: bool = typer.Option(False, "--no-vscode", help="Don't open VSCode automatically")
):
    """Copy a zNode and its children to a temporary directory, open VSCode, and sync changes back to ZooKeeper."""
    
    console.print(Panel.fit(
        Text("ZNode Copier & Sync Tool", style="bold blue"),
        title="🚀 ZooKeeper Integration"
    ))
    
    # Create temporary directory
    with tempfile.TemporaryDirectory() as temp_dir:
        console.print(f"📁 Created temporary directory: {temp_dir}", style="blue")
        
        # Initialize ZooKeeper copier
        copier = ZNodeCopier(hosts=hosts, timeout=timeout)
        
        try:
            # Connect to ZooKeeper
            if not copier.connect():
                raise typer.Exit(1)
            
            # Copy zNode to temporary directory
            console.print(f"📋 Copying zNode {znode_path} to temporary directory...", style="blue")
            if not copier.copy_znode_to_local(
                znode_path=znode_path,
                local_dir=temp_dir,
                include_data=not no_data
            ):
                raise typer.Exit(1)
            
            # Open VSCode if requested
            vscode_process = None
            if not no_vscode:
                vscode_process = open_vscode(temp_dir)
                if not vscode_process:
                    console.print("⚠️ Continuing without VSCode...", style="yellow")
            
            # Set up file watching and syncing
            console.print(f"👀 Watching for changes in {temp_dir}...", style="blue")
            console.print(f"🔄 Changes will be synced to ZooKeeper every {sync_interval} seconds", style="blue")
            if not no_vscode:
                console.print("💡 Make your changes in VSCode. Changes will be synced automatically. Close VSCode when you're done.", style="yellow")
            else:
                console.print("💡 Press Ctrl+C to stop watching.", style="yellow")
            
            # Create watchdog observer
            event_handler = ZooKeeperSyncHandler(copier, temp_dir, znode_path, sync_interval)
            observer = Observer()
            observer.schedule(event_handler, temp_dir, recursive=True)
            observer.start()
            
            try:
                # Keep the script running and monitor VSCode process
                while True:
                    time.sleep(1)
                    
                    # Check if VSCode process has exited
                    if vscode_process and vscode_process.poll() is not None:
                        console.print("🚪 VSCode has been closed. Exiting...", style="yellow")
                        # Final sync before exiting
                        if event_handler.pending_changes:
                            console.print("🔄 Final sync before exit...", style="blue")
                            event_handler._sync_changes()
                        break
                        
            except KeyboardInterrupt:
                console.print("\n🛑 Stopping file watcher...", style="yellow")
            finally:
                # Clean up
                if vscode_process and vscode_process.poll() is None:
                    console.print("🔄 Closing VSCode...", style="blue")
                    vscode_process.terminate()
                    try:
                        vscode_process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        console.print("⚠️ Force killing VSCode...", style="yellow")
                        vscode_process.kill()
                
                observer.stop()
                observer.join()
                
        except Exception as e:
            console.print(f"❌ Unexpected error: {e}", style="red")
            raise typer.Exit(1)
        finally:
            copier.disconnect()
            console.print("🧹 Temporary directory will be automatically cleaned up", style="green")


@app.command()
def copy_only(
    znode_path: str = typer.Argument(..., help="Path of the zNode to copy"),
    local_dir: str = typer.Argument(..., help="Local directory to copy to"),
    hosts: str = typer.Option("localhost:2181", "--hosts", "-h", help="ZooKeeper connection string"),
    timeout: int = typer.Option(10, "--timeout", "-t", help="Connection timeout in seconds"),
    no_data: bool = typer.Option(False, "--no-data", help="Skip copying zNode data")
):
    """Copy a zNode and its children to a local directory without syncing."""
    
    console.print(Panel.fit(
        Text("ZNode Copy Tool", style="bold blue"),
        title="📋 One-time Copy"
    ))
    
    # Initialize ZooKeeper copier
    copier = ZNodeCopier(hosts=hosts, timeout=timeout)
    
    try:
        # Connect to ZooKeeper
        if not copier.connect():
            raise typer.Exit(1)
        
        # Copy zNode
        if not copier.copy_znode_to_local(
            znode_path=znode_path,
            local_dir=local_dir,
            include_data=not no_data
        ):
            raise typer.Exit(1)
        
        console.print(f"✅ Successfully copied zNode {znode_path} to {local_dir}", style="green")
        
    except Exception as e:
        console.print(f"❌ Unexpected error: {e}", style="red")
        raise typer.Exit(1)
    finally:
        copier.disconnect()


if __name__ == "__main__":
    # You can modify these values for direct execution
    ZOOKEEPER_HOSTS = "localhost:2181"
    ZNODE_PATH = "/"  # Change this to your zNode path
    SYNC_INTERVAL = 5  # Sync every 5 seconds
    
    # Uncomment the line below to run copy_and_sync directly instead of the CLI
    copy_and_sync(ZNODE_PATH, hosts=ZOOKEEPER_HOSTS, sync_interval=SYNC_INTERVAL, timeout=10, no_data=False, no_vscode=False)