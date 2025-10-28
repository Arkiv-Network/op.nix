#!/usr/bin/env python3
"""
Optimism Contract Releases Scraper

This script identifies all op-contracts tags in the repository,
calculates their artifact checksums using isolated git worktrees,
and generates the corresponding artifact locator URLs for Google Cloud Storage.
"""

import csv
import io
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import List, Optional, TypedDict, Union

import click
from diskcache import Cache
from natsort import natsorted
from platformdirs import user_cache_dir
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table


# Type definitions
class CachedTag(TypedDict):
    """Structure for cached tag information."""

    checksum: str
    locator: str
    commit: str


class ArtifactResult(TypedDict):
    """Structure for artifact locator results."""

    version: str
    tag: str
    checksum: str
    locator: str
    exists: Optional[bool]


# Constants
GCS_BUCKET_URL = "https://storage.googleapis.com/oplabs-contract-artifacts"
ARTIFACT_FORMAT = "artifacts-v1-{checksum}.tar.gz"
NETWORK_TIMEOUT_SECONDS = 10
CHECKSUM_DISPLAY_LENGTH = 16
DEFAULT_SUBPROCESS_TIMEOUT = 300  # 5 minutes

# Initialize rich console and logger
console = Console()
logger = logging.getLogger("op-releases")


def setup_logging(verbose: bool = False, quiet: bool = False) -> None:
    """Configure logging based on verbosity flags."""
    if quiet:
        level = logging.ERROR
    elif verbose:
        level = logging.DEBUG
    else:
        level = logging.INFO

    logging.basicConfig(
        level=level,
        format="%(levelname)s: %(message)s",
        stream=sys.stderr,
    )


class ChecksumCache:
    """Thread-safe and process-safe cache for tag checksums using diskcache."""

    def __init__(self, cache_dir: Optional[Path] = None):
        """Initialize the cache."""
        if cache_dir:
            self.cache_path = cache_dir
        else:
            self.cache_path = Path(user_cache_dir("op-releases", "optimism"))

        self.cache_path.mkdir(parents=True, exist_ok=True)
        self.cache = Cache(str(self.cache_path))

    def get(self, tag: str, commit_hash: str) -> Optional[str]:
        """
        Get cached checksum for a tag if it exists and is still valid.

        Validates that the cached commit hash matches the provided commit hash.
        Returns None if not cached or if commit hash has changed.

        Args:
            tag: The git tag name
            commit_hash: The current commit hash for the tag

        Returns:
            The cached checksum if valid, None otherwise
        """
        cached = self.cache.get(tag)
        if cached is None:
            return None

        # Verify the commit hash matches (in case tag was force-updated)
        if cached.get("commit") == commit_hash:
            return cached.get("checksum")

        return None

    def set(self, tag: str, commit_hash: str, checksum: str, locator: str) -> None:
        """
        Cache a checksum for a tag.

        Args:
            tag: The git tag name
            commit_hash: The commit hash for the tag
            checksum: The artifact checksum
            locator: The GCS URL for the artifact
        """
        cached_tag: CachedTag = {
            "checksum": checksum,
            "locator": locator,
            "commit": commit_hash,
        }
        self.cache.set(tag, cached_tag)

    def get_path(self) -> Path:
        """Get the cache directory path."""
        return self.cache_path

    def close(self) -> None:
        """Close the cache."""
        self.cache.close()

    def __enter__(self) -> "ChecksumCache":
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit."""
        self.close()


def run_command(
    cmd: List[str],
    cwd: Optional[Path] = None,
    check: bool = True,
    timeout: Optional[int] = DEFAULT_SUBPROCESS_TIMEOUT,
) -> subprocess.CompletedProcess:
    """Run a shell command and return the result."""
    return subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, check=check, timeout=timeout
    )


def run_command_with_progress(
    cmd: List[str],
    cwd: Path,
    action: str,
    progress: Optional[Progress] = None,
    task_id: Optional[int] = None,
) -> Optional[subprocess.CompletedProcess]:
    """Run a command with optional progress updates."""
    if progress and task_id is not None:
        progress.update(task_id, description=f"[cyan]{action}[/cyan]")

    try:
        return run_command(cmd, cwd=cwd)
    except subprocess.TimeoutExpired as e:
        logger.error("Command timeout %s after %ds", action.lower(), e.timeout)
        console.print(f"[red]Timeout {action.lower()} after {e.timeout}s[/red]")
        return None
    except subprocess.CalledProcessError as e:
        logger.error("Command failed %s: %s", action.lower(), e.stderr)
        console.print(f"[red]Error {action.lower()}: {e.stderr}[/red]")
        return None


def git_tag_get_commit(tag: str, repo_path: Path) -> Optional[str]:
    """Get the commit hash for a given tag."""
    try:
        return run_command(["git", "rev-parse", tag], cwd=repo_path).stdout.strip()
    except subprocess.CalledProcessError:
        return None


def git_tag_list(repo_path: Path, pattern: str = "op-contracts/v*") -> List[str]:
    """Get all git tags matching the pattern, sorted by version."""
    result = run_command(["git", "tag", "--list", pattern], cwd=repo_path)
    tags = [line.strip() for line in result.stdout.strip().split("\n") if line.strip()]

    # Sort tags by version using natural sort
    return natsorted(tags)


def validate_checksum(checksum: str) -> bool:
    """
    Validate that a checksum is a valid hexadecimal string.

    Returns True if the checksum is valid, False otherwise.
    """
    if not checksum:
        return False
    # Check if it's a valid hex string (allows any length for flexibility)
    try:
        int(checksum, 16)
        return True
    except ValueError:
        return False


def build_artifact_url(checksum: str) -> str:
    """Build the artifact URL from a checksum."""
    if not validate_checksum(checksum):
        raise ValueError(f"Invalid checksum format: {checksum}")
    return f"{GCS_BUCKET_URL}/{ARTIFACT_FORMAT.format(checksum=checksum)}"


def check_artifact_exists(checksum: str) -> bool:
    """Check if an artifact exists in Google Cloud Storage."""
    url = build_artifact_url(checksum)
    try:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=NETWORK_TIMEOUT_SECONDS) as response:
            return response.status == 200
    except urllib.error.HTTPError as e:
        if e.code == 404:
            logger.debug("Artifact not found (404): %s", url)
            return False
        logger.warning("HTTP error %d when checking artifact: %s", e.code, url)
        console.print(
            f"[yellow]Warning: HTTP error {e.code} when checking {url}[/yellow]"
        )
        return False
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        logger.warning("Error checking artifact %s: %s", url, e)
        console.print(f"[yellow]Warning: Error checking {url}: {e}[/yellow]")
        return False


def calculate_checksum_for_tag(
    repo_path: Path,
    tag: str,
    cache: Optional[ChecksumCache] = None,
    progress: Optional[Progress] = None,
    task_id: Optional[int] = None,
) -> Optional[str]:
    """
    Calculate the checksum for a specific tag by using the official calculate-checksum.sh script.

    This ensures we use the exact same checksum calculation as the Optimism team.
    Checks cache first if enabled.
    """
    # Get commit hash for validation
    commit_hash = git_tag_get_commit(tag, repo_path)
    if not commit_hash:
        logger.error("Could not get commit hash for tag: %s", tag)
        return None

    # Check cache first
    if cache:
        cached_checksum = cache.get(tag, commit_hash)
        if cached_checksum:
            logger.debug("Using cached checksum for tag: %s", tag)
            if progress and task_id is not None:
                progress.update(
                    task_id,
                    description=f"[green][{tag}] ✓ Using cached checksum[/green]",
                )
            return cached_checksum

    contracts_dir = repo_path / "packages" / "contracts-bedrock"

    if not contracts_dir.exists():
        logger.error("contracts-bedrock directory not found for tag: %s", tag)
        console.print(
            f"[yellow]Warning: contracts-bedrock directory not found for tag {tag}[/yellow]"
        )
        return None

    # Initialize submodules
    if not run_command_with_progress(
        ["git", "submodule", "update", "--init", "--recursive"],
        repo_path,
        f"[{tag}] Initializing submodules",
        progress,
        task_id,
    ):
        return None

    # Compile contracts (skip tests and scripts to match official artifact generation)
    # This reduces build time and ensures checksums match the official Optimism artifacts
    if not run_command_with_progress(
        ["forge", "build", "--skip", "/**/test/**", "--skip", "/**/scripts/**"],
        contracts_dir,
        f"[{tag}] Compiling contracts",
        progress,
        task_id,
    ):
        return None

    # Calculate checksum
    result = run_command_with_progress(
        ["bash", "scripts/ops/calculate-checksum.sh"],
        contracts_dir,
        f"[{tag}] Calculating checksum",
        progress,
        task_id,
    )

    if result:
        checksum = result.stdout.strip()
        logger.debug("Calculated checksum for tag %s: %s", tag, checksum)
        # Cache the newly calculated checksum
        if cache and checksum:
            try:
                locator = build_artifact_url(checksum)
                cache.set(tag, commit_hash, checksum, locator)
                logger.debug("Cached checksum for tag: %s", tag)
            except ValueError as e:
                logger.error("Invalid checksum calculated for tag %s: %s", tag, e)
                console.print(f"[red]Invalid checksum for {tag}: {e}[/red]")
                return None
        return checksum

    return None


def git_worktree_cleanup(worktree_path: Path, repo_path: Path, tag: str) -> None:
    """Clean up a git worktree, suppressing errors."""
    try:
        run_command(
            ["git", "worktree", "remove", "--force", str(worktree_path)],
            cwd=repo_path,
            check=False,
        )
        logger.debug("Cleaned up worktree for tag: %s", tag)
    except (subprocess.SubprocessError, OSError) as e:
        logger.error("Failed to remove worktree for tag %s: %s", tag, e)
        console.print(
            f"[yellow]Warning: Failed to remove worktree for {tag}: {e}[/yellow]"
        )


def scrape_artifacts(
    repo_path: Path,
    check_existence: bool = True,
    worktree_base: Optional[Path] = None,
    specific_tag: Optional[str] = None,
    use_cache: bool = True,
    cache_dir: Optional[Path] = None,
    quiet_output: bool = False,
) -> List[ArtifactResult]:
    """
    Scrape all artifact locators for op-contracts tags using git worktrees.

    All worktrees are created in a single temporary directory (platform-specific).
    """
    results = []

    # Initialize cache if enabled
    cache = ChecksumCache(cache_dir) if use_cache else None

    if not quiet_output:
        if specific_tag:
            tags = [specific_tag]
            console.print(
                f"[bold cyan]Processing specific tag:[/bold cyan] {specific_tag}"
            )
        else:
            tags = git_tag_list(repo_path)
            console.print(f"[bold cyan]Found {len(tags)} op-contracts tags[/bold cyan]")

        if cache:
            logger.debug("Using cache at: %s", cache.get_path())
            console.print(f"[dim]Cache location: {cache.get_path()}[/dim]")
    else:
        # Quiet mode: no console output
        if specific_tag:
            tags = [specific_tag]
        else:
            tags = git_tag_list(repo_path)

    # Create a single temporary directory for all worktrees
    if worktree_base is None:
        tmpdir = tempfile.mkdtemp(prefix="op-releases-", dir=tempfile.gettempdir())
        worktree_base_path = Path(tmpdir)
        cleanup_tmpdir = True
    else:
        worktree_base_path = worktree_base
        worktree_base_path.mkdir(parents=True, exist_ok=True)
        cleanup_tmpdir = False

    if not quiet_output:
        console.print(f"[dim]Using worktree base directory: {worktree_base_path}[/dim]")

    try:
        # Only show progress if not in quiet mode
        progress_ctx = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TimeElapsedColumn(),
            console=console,
            disable=quiet_output,  # Disable progress in quiet mode
        )

        with progress_ctx as progress:
            overall_task = progress.add_task(
                "[cyan]Processing tags...", total=len(tags)
            )

            for idx, tag in enumerate(tags, 1):
                # Check cache FIRST before creating worktree
                commit_hash = git_tag_get_commit(tag, repo_path)
                if not commit_hash:
                    logger.error("Could not get commit hash for tag: %s", tag)
                    progress.update(overall_task, advance=1)
                    continue

                # Try cache first
                checksum = None
                if cache:
                    checksum = cache.get(tag, commit_hash)
                    if checksum:
                        logger.debug("Using cached checksum for tag: %s", tag)
                        progress.update(
                            overall_task,
                            description=f"[green][{idx}/{len(tags)}] {tag}: ✓ Cached[/green]",
                        )

                # If not cached, calculate it
                if not checksum:
                    safe_tag_name = tag.replace("/", "-").replace(".", "_")
                    worktree_path = worktree_base_path / safe_tag_name

                    try:
                        # Update progress: Creating worktree
                        progress.update(
                            overall_task,
                            description=f"[cyan][{idx}/{len(tags)}] {tag}: Creating worktree[/cyan]",
                        )

                        # Create worktree (force in case of previous incomplete cleanup)
                        run_command(
                            [
                                "git",
                                "worktree",
                                "add",
                                "--force",
                                "--detach",
                                str(worktree_path),
                                tag,
                            ],
                            cwd=repo_path,
                        )
                        logger.debug(
                            "Created worktree for tag %s at %s", tag, worktree_path
                        )

                        # Calculate checksum (and cache it)
                        checksum = calculate_checksum_for_tag(
                            worktree_path, tag, cache, progress, overall_task
                        )
                    except subprocess.CalledProcessError as e:
                        logger.error(
                            "Subprocess failed for tag %s: %s",
                            tag,
                            e.stderr if e.stderr else e,
                        )
                        progress.update(
                            overall_task,
                            description=f"[red][{idx}/{len(tags)}] {tag}: Error[/red]",
                        )
                        progress.update(overall_task, advance=1)
                        continue
                    finally:
                        # Only cleanup worktree if we created one
                        if "worktree_path" in locals():
                            git_worktree_cleanup(worktree_path, repo_path, tag)

                # Process the checksum (whether from cache or newly calculated)
                if checksum:
                    try:
                        locator = build_artifact_url(checksum)
                    except ValueError as e:
                        logger.error("Invalid checksum for tag %s: %s", tag, e)
                        progress.update(
                            overall_task,
                            description=f"[red][{idx}/{len(tags)}] {tag}: Invalid checksum[/red]",
                        )
                        progress.update(overall_task, advance=1)
                        continue

                    exists = None
                    if check_existence:
                        progress.update(
                            overall_task,
                            description=f"[cyan][{idx}/{len(tags)}] {tag}: Checking GCS[/cyan]",
                        )
                        exists = check_artifact_exists(checksum)
                        status = "✓" if exists else "✗"
                    else:
                        status = "-"

                    progress.update(
                        overall_task,
                        description=f"[green][{idx}/{len(tags)}] {tag}: {checksum[:CHECKSUM_DISPLAY_LENGTH]}... {status}[/green]",
                    )

                    results.append(
                        {
                            "version": tag.replace("op-contracts/", ""),
                            "tag": tag,
                            "checksum": checksum,
                            "locator": locator,
                            "exists": exists,
                        }
                    )
                else:
                    progress.update(
                        overall_task,
                        description=f"[red][{idx}/{len(tags)}] {tag}: Failed[/red]",
                    )

                progress.update(overall_task, advance=1)

    finally:
        if cleanup_tmpdir:
            try:
                logger.debug(
                    "Cleaning up worktree base directory: %s", worktree_base_path
                )
                if not quiet_output:
                    console.print(
                        f"[dim]Cleaning up worktree base directory: {worktree_base_path}[/dim]"
                    )
                shutil.rmtree(worktree_base_path, ignore_errors=True)
            except (OSError, PermissionError) as e:
                logger.error("Failed to clean up %s: %s", worktree_base_path, e)
                if not quiet_output:
                    console.print(
                        f"[yellow]Warning: Failed to clean up {worktree_base_path}: {e}[/yellow]"
                    )

        # Close cache to ensure all writes are flushed
        if cache:
            cache.close()

    return results


def format_output(
    data: Union[List[str], List[ArtifactResult]], format_type: str, pretty: bool
) -> str:
    """Format data according to specified format."""
    if format_type == "json":
        return json.dumps(data, indent=2 if pretty else None)
    elif format_type == "jsonl":
        # Only works with list of dicts
        return "\n".join(json.dumps(item) for item in data)
    elif format_type == "csv":
        output_io = io.StringIO()
        if data and isinstance(data[0], dict):
            writer = csv.DictWriter(output_io, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)
        else:
            writer = csv.writer(output_io)
            writer.writerow(["value"])
            for item in data:
                writer.writerow([item])
        return output_io.getvalue()
    elif format_type == "plain":
        # Handle both list of strings and list of dicts
        if data and isinstance(data[0], dict):
            return "\n".join(str(item) for item in data)
        return "\n".join(data)
    else:
        raise ValueError(f"Unknown format: {format_type}")


def write_output(content: str, output_path: Optional[Path], success_msg: str) -> None:
    """Write output to file or stdout."""
    if output_path:
        output_path.write_text(content)
        console.print(f"[green]{success_msg}[/green]")
    else:
        # Print to stdout directly (not via console) for clean output
        print(content)


@click.group()
@click.option(
    "--repo-path",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=Path.cwd(),
    help="Path to the Optimism repository",
)
@click.option(
    "--verbose", "-v", is_flag=True, help="Enable verbose logging (DEBUG level)"
)
@click.option("--quiet", "-q", is_flag=True, help="Quiet mode, only show errors")
@click.pass_context
def cli(ctx: click.Context, repo_path: Path, verbose: bool, quiet: bool) -> None:
    """Optimism contract releases tool - list tags and calculate artifact checksums."""
    # Setup logging
    setup_logging(verbose=verbose, quiet=quiet)

    # Verify we're in a git repository
    try:
        run_command(["git", "rev-parse", "--git-dir"], cwd=repo_path)
    except subprocess.CalledProcessError:
        console.print(f"[red]Error: {repo_path} is not a git repository[/red]")
        sys.exit(1)

    ctx.ensure_object(dict)
    ctx.obj["repo_path"] = repo_path


@cli.command()
@click.option(
    "--output",
    "-o",
    type=click.Path(path_type=Path),
    help="Output file path (default: print to stdout)",
)
@click.option(
    "--format",
    type=click.Choice(["json", "plain", "csv"]),
    default="plain",
    help="Output format",
)
@click.option("--pretty", is_flag=True, help="Pretty-print JSON output")
@click.pass_context
def list(ctx: click.Context, output: Optional[Path], format: str, pretty: bool) -> None:
    """List all op-contracts tags."""
    repo_path = ctx.obj["repo_path"]

    with console.status("[cyan]Fetching tags...[/cyan]"):
        tags = git_tag_list(repo_path)

    formatted_output = format_output(tags, format, pretty)
    write_output(
        formatted_output, output, f"Found {len(tags)} tags, written to {output}"
    )

    if not output and format != "plain":
        console.print(f"\n[cyan]Found {len(tags)} tags[/cyan]")


@cli.command()
@click.option(
    "--tag",
    type=str,
    help="Process a specific tag only (e.g., op-contracts/v3.0.0) instead of all tags",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(path_type=Path),
    help="Output file path (default: print to stdout)",
)
@click.option(
    "--format",
    type=click.Choice(["json", "jsonl", "csv", "table"]),
    default="json",
    help="Output format",
)
@click.option(
    "--no-check-existence",
    is_flag=True,
    help="Skip checking if artifacts exist in GCS (faster)",
)
@click.option("--pretty", is_flag=True, help="Pretty-print JSON output")
@click.option(
    "--worktree-base",
    type=click.Path(path_type=Path),
    help="Base directory for worktrees (default: system temp directory)",
)
@click.option(
    "--no-cache",
    is_flag=True,
    help="Disable cache and force recalculation",
)
@click.option(
    "--cache-dir",
    type=click.Path(path_type=Path),
    help="Custom cache directory (default: XDG cache dir ~/.cache/op-releases)",
)
@click.pass_context
def locator(
    ctx: click.Context,
    tag: Optional[str],
    output: Optional[Path],
    format: str,
    no_check_existence: bool,
    pretty: bool,
    worktree_base: Optional[Path],
    no_cache: bool,
    cache_dir: Optional[Path],
) -> None:
    """Calculate artifact checksums and locator URLs."""
    repo_path = ctx.obj["repo_path"]

    # Verify the tag exists if specified
    if tag:
        commit = git_tag_get_commit(tag, repo_path)
        if not commit:
            logger.error("Tag '%s' does not exist in the repository", tag)
            # Print errors to stderr, not stdout
            console.print(
                f"[red]Error: Tag '{tag}' does not exist in the repository[/red]",
                file=sys.stderr,
            )
            sys.exit(1)

    # Determine if we should suppress console output (quiet mode for machine-readable formats)
    quiet_mode = format in ["json", "jsonl", "csv"] and not output

    # Scrape artifacts
    results = scrape_artifacts(
        repo_path,
        check_existence=not no_check_existence,
        worktree_base=worktree_base,
        specific_tag=tag,
        use_cache=not no_cache,
        cache_dir=cache_dir,
        quiet_output=quiet_mode,
    )

    # Display results
    if format == "table":
        display_table(results)
        if output:
            output.write_text(json.dumps(results, indent=2 if pretty else None))
            console.print(f"[green]Results written to {output}[/green]")
    else:
        formatted_output = format_output(results, format, pretty)
        write_output(formatted_output, output, f"Results written to {output}")

    # Summary (only if not in quiet mode)
    if not quiet_mode and results and results[0].get("exists") is not None:
        exists_count = sum(1 for r in results if r["exists"])
        console.print(
            f"\n[bold cyan]Summary:[/bold cyan] {exists_count}/{len(results)} artifacts found in GCS"
        )


def display_table(results: List[ArtifactResult]) -> None:
    """Display results as a rich table."""
    table = Table(title="Artifact Locators", show_lines=True)
    table.add_column("Version", style="cyan")
    table.add_column("Checksum", style="yellow", overflow="fold")
    table.add_column("Locator URL", style="blue", overflow="fold")
    table.add_column("Exists", style="bold", justify="center")

    for r in results:
        exists_display = (
            "[green]✓[/green]"
            if r["exists"] is True
            else "[red]✗[/red]"
            if r["exists"] is False
            else "[dim]?[/dim]"
        )
        table.add_row(
            r["version"],
            r["checksum"],
            r["locator"],
            exists_display,
        )

    console.print(table)


if __name__ == "__main__":
    cli(obj={})
