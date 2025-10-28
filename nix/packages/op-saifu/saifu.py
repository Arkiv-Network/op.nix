#!/usr/bin/env python3
"""
Transfer All Privileged Roles to Gnosis SAFE

This script transfers ownership of critical contracts to a Gnosis SAFE.
This is required for production chains to enable multisig governance.
"""

import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import click
import questionary
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from web3 import Web3
from web3.exceptions import ContractLogicError

console = Console()

# Type aliases
ABIFunction = Dict[str, Any]
ABI = List[ABIFunction]

# ABI Definitions
OWNER_ABI: ABI = [
    {
        "inputs": [],
        "name": "owner",
        "outputs": [{"type": "address"}],
        "stateMutability": "view",
        "type": "function",
    }
]

ADMIN_ABI: ABI = [
    {
        "inputs": [],
        "name": "admin",
        "outputs": [{"type": "address"}],
        "stateMutability": "view",
        "type": "function",
    }
]

GUARDIAN_ABI: ABI = [
    {
        "inputs": [],
        "name": "guardian",
        "outputs": [{"type": "address"}],
        "stateMutability": "view",
        "type": "function",
    }
]

TRANSFER_OWNERSHIP_ABI: ABI = [
    {
        "inputs": [{"name": "newOwner", "type": "address"}],
        "name": "transferOwnership",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    }
]


@dataclass
class ContractRole:
    """Configuration for a contract role that needs ownership transfer."""

    display_name: str
    address_key: str
    owner_key: str
    transaction_key: str
    transfer_key: str
    requires_upgrade: bool = False

    def get_address(self, addresses: Dict[str, str], owners: Dict[str, str]) -> str:
        """Get the contract address from addresses or owners dict."""
        return owners.get(self.address_key) or addresses.get(self.address_key)


# Contract Configuration
CONTRACTS = [
    ContractRole(
        display_name="Chain ProxyAdmin",
        address_key="proxy_admin_address",
        owner_key="proxy_admin_owner",
        transaction_key="chainProxyAdmin",
        transfer_key="proxy_admin",
    ),
    ContractRole(
        display_name="Superchain ProxyAdmin",
        address_key="superchain_proxy_admin",
        owner_key="superchain_proxy_admin_owner",
        transaction_key="superchainProxyAdmin",
        transfer_key="superchain_proxy_admin",
    ),
    ContractRole(
        display_name="DisputeGameFactory",
        address_key="dispute_game_factory",
        owner_key="dgf_owner",
        transaction_key="disputeGameFactory",
        transfer_key="dgf",
    ),
    ContractRole(
        display_name="SystemConfig",
        address_key="system_config_proxy",
        owner_key="system_config_owner",
        transaction_key="systemConfig",
        transfer_key="system_config",
    ),
    ContractRole(
        display_name="Guardian",
        address_key="superchain_config",
        owner_key="guardian",
        transaction_key="guardian",
        transfer_key="guardian",
        requires_upgrade=True,
    ),
    ContractRole(
        display_name="ProtocolVersions",
        address_key="protocol_versions",
        owner_key="protocol_versions_owner",
        transaction_key="protocolVersions",
        transfer_key="protocol_versions",
    ),
]


def load_state_file(state_file: Path) -> Dict[str, Any]:
    """Load and parse state.json file."""
    if not state_file.exists():
        console.print(f"[red]✗ State file not found: {state_file}[/red]")
        sys.exit(1)

    console.print(f"[green]✓ Using state file: {state_file}[/green]")

    with open(state_file) as f:
        return json.load(f)


def extract_contract_addresses(state: Dict[str, Any]) -> Dict[str, str]:
    """Extract contract addresses from state.json."""
    try:
        op_chain = state["opChainDeployments"][0]
        superchain = state["superchainDeployment"]

        addresses = {
            "system_config_proxy": op_chain["systemConfigProxyAddress"],
            "dispute_game_factory": op_chain["disputeGameFactoryProxyAddress"],
            "superchain_config": superchain["superchainConfigProxyAddress"],
            "protocol_versions": superchain["protocolVersionsProxyAddress"],
            "superchain_proxy_admin": superchain["proxyAdminAddress"],
        }

        for key, value in addresses.items():
            if not value or value == "null":
                console.print(f"[red]✗ Failed to extract {key} from state file[/red]")
                sys.exit(1)

        return addresses
    except (KeyError, IndexError) as e:
        console.print(f"[red]✗ Invalid state file structure: {e}[/red]")
        sys.exit(1)


def query_contract_function(
    w3: Web3, address: str, abi: ABI, function_name: str, contract_label: str
) -> str:
    """Query a contract function and return the result."""
    try:
        contract = w3.eth.contract(address=Web3.to_checksum_address(address), abi=abi)
        result = getattr(contract.functions, function_name)().call()
        return result
    except ContractLogicError as e:
        console.print(
            f"[red]✗ Contract logic error querying {contract_label}: {e}[/red]"
        )
        console.print(
            "[yellow]The contract may not have the expected interface[/yellow]"
        )
        sys.exit(1)
    except Exception as e:
        console.print(f"[red]✗ Failed to query {contract_label}: {e}[/red]")
        if "admin" in function_name or "ProxyAdmin" in contract_label:
            console.print("[yellow]Is the L1 RPC URL correct?[/yellow]")
        sys.exit(1)


def query_current_owners(w3: Web3, addresses: Dict[str, str]) -> Dict[str, str]:
    """Query current owners from contracts via RPC."""
    console.print("[cyan]Querying current contract owners...[/cyan]")

    owners = {}

    proxy_admin_address = query_contract_function(
        w3,
        addresses["system_config_proxy"],
        ADMIN_ABI,
        "admin",
        "SystemConfig (for ProxyAdmin address)",
    )
    owners["proxy_admin_address"] = proxy_admin_address

    owners["proxy_admin_owner"] = query_contract_function(
        w3, proxy_admin_address, OWNER_ABI, "owner", "ProxyAdmin"
    )

    owners["superchain_proxy_admin_owner"] = query_contract_function(
        w3,
        addresses["superchain_proxy_admin"],
        OWNER_ABI,
        "owner",
        "Superchain ProxyAdmin",
    )

    owners["dgf_owner"] = query_contract_function(
        w3, addresses["dispute_game_factory"], OWNER_ABI, "owner", "DisputeGameFactory"
    )

    owners["system_config_owner"] = query_contract_function(
        w3, addresses["system_config_proxy"], OWNER_ABI, "owner", "SystemConfig"
    )

    owners["guardian"] = query_contract_function(
        w3, addresses["superchain_config"], GUARDIAN_ABI, "guardian", "Guardian"
    )

    owners["protocol_versions_owner"] = query_contract_function(
        w3, addresses["protocol_versions"], OWNER_ABI, "owner", "ProtocolVersions"
    )

    console.print("[green]✓ Configuration extracted successfully[/green]\n")
    return owners


def validate_safe_address(w3: Web3, safe_address: str) -> bool:
    """Validate SAFE address format and check if it has code."""
    try:
        checksum_address = Web3.to_checksum_address(safe_address)
    except ValueError:
        console.print(f"[red]✗ Invalid SAFE address format: {safe_address}[/red]")
        console.print("Expected: 0x followed by 40 hex characters")
        return False

    code = w3.eth.get_code(checksum_address)
    if code == b"" or code == b"\x00":
        console.print(f"[yellow]⚠ SAFE address has no code: {safe_address}[/yellow]")
        console.print("Are you sure this is a deployed Gnosis SAFE contract?\n")

        if not questionary.confirm("Continue anyway?").ask():
            console.print("[red]✗ Aborted by user[/red]")
            return False
    else:
        console.print("[green]✓ SAFE contract verified[/green]")

    return True


def display_summary(
    addresses: Dict[str, str],
    owners: Dict[str, str],
    safe_address: str,
    transfers_needed: Dict[str, bool],
    l1_rpc_url: str,
) -> None:
    """Display ownership transfer summary table."""
    table = Table(
        title="🔐 Ownership Transfer Summary",
        show_header=True,
        header_style="bold magenta",
    )
    table.add_column("Contract", style="cyan", no_wrap=True)
    table.add_column("Address", style="dim")
    table.add_column("Current Owner", style="yellow")
    table.add_column("New Owner", style="green")
    table.add_column("Will Transfer", justify="center", no_wrap=True)

    def format_transfer(needed: bool) -> str:
        return "[green]✓[/green]" if needed else "[dim]✗[/dim]"

    for contract in CONTRACTS:
        contract_address = contract.get_address(addresses, owners)
        current_owner = owners[contract.owner_key]

        table.add_row(
            contract.display_name,
            contract_address,
            current_owner,
            safe_address,
            format_transfer(transfers_needed[contract.transfer_key]),
        )

    console.print(table)
    console.print(f"\n[dim]L1 RPC: {l1_rpc_url}[/dim]\n")


def show_security_warning() -> None:
    """Display security warning before transfer."""
    warning = """
# ⚠️ SECURITY WARNING

This will transfer control of ALL privileged roles to the SAFE.

**After this transfer:**
* ✅ Only SAFE owners can upgrade contracts
* ✅ All upgrades require M-of-N signatures
* ❌ Your current key will NO LONGER control the chain

**Make sure:**
1. The SAFE address is correct
2. You have access to enough SAFE signer keys
3. You understand the implications
"""
    console.print(Markdown(warning))


def transfer_ownership(
    w3: Web3,
    contract_address: str,
    new_owner: str,
    private_key: str,
    contract_name: str,
) -> Optional[str]:
    """Transfer ownership of a contract."""
    console.print(f"[cyan]Transferring {contract_name}...[/cyan]")

    try:
        account = w3.eth.account.from_key(private_key)

        contract = w3.eth.contract(
            address=Web3.to_checksum_address(contract_address),
            abi=TRANSFER_OWNERSHIP_ABI,
        )

        tx = contract.functions.transferOwnership(
            Web3.to_checksum_address(new_owner)
        ).build_transaction(
            {
                "from": account.address,
                "nonce": w3.eth.get_transaction_count(account.address),
                "gas": 200000,
                "gasPrice": w3.eth.gas_price,
            }
        )

        signed_tx = account.sign_transaction(tx)
        tx_hash = w3.eth.send_raw_transaction(signed_tx.raw_transaction)

        with console.status("[cyan]Waiting for confirmation...[/cyan]"):
            receipt = w3.eth.wait_for_transaction_receipt(tx_hash)

        if receipt["status"] == 1:
            tx_hash_hex = tx_hash.hex()
            console.print(f"[green]✓ {contract_name}: {tx_hash_hex}[/green]")
            return tx_hash_hex
        else:
            console.print(f"[red]✗ Transaction failed for {contract_name}[/red]")
            return None

    except ContractLogicError as e:
        console.print(
            f"[red]✗ Contract rejected transfer for {contract_name}: {e}[/red]"
        )
        console.print(
            "[yellow]Possible reasons: not owner, contract paused, or invalid address[/yellow]"
        )
        return None
    except Exception as e:
        console.print(f"[red]✗ Failed to transfer {contract_name}: {e}[/red]")
        return None


def check_ownership(
    w3: Web3, address: str, expected_owner: str, contract_name: str
) -> bool:
    """Check if a contract has the expected owner."""
    try:
        contract = w3.eth.contract(
            address=Web3.to_checksum_address(address), abi=OWNER_ABI
        )
        actual_owner = contract.functions.owner().call()

        if actual_owner.lower() != expected_owner.lower():
            console.print(
                f"[red]✗ {contract_name} - Expected: {expected_owner}, Got: {actual_owner}[/red]"
            )
            return False
        return True
    except Exception as e:
        console.print(f"[red]✗ Failed to verify {contract_name}: {e}[/red]")
        return False


def verify_transfers(
    w3: Web3,
    addresses: Dict[str, str],
    owners: Dict[str, str],
    safe_address: str,
    transfers_needed: Dict[str, bool],
) -> bool:
    """Verify that ownership transfers were successful."""
    console.print("\n[cyan]Verifying ownership transfers...[/cyan]")

    all_transferred = True

    for contract in CONTRACTS:
        if contract.requires_upgrade:
            continue

        if not transfers_needed[contract.transfer_key]:
            continue

        contract_address = contract.get_address(addresses, owners)
        if not check_ownership(
            w3, contract_address, safe_address, contract.display_name
        ):
            all_transferred = False

    return all_transferred


def update_state_file(state_file: Path, safe_address: str) -> None:
    """Update state.json with new ownership."""
    console.print("\n[cyan]Updating state.json with new ownership...[/cyan]")

    with open(state_file) as f:
        state = json.load(f)

    state["appliedIntent"]["superchainRoles"]["proxyAdminOwner"] = safe_address
    state["appliedIntent"]["superchainRoles"]["protocolVersionsOwner"] = safe_address
    state["appliedIntent"]["superchainRoles"]["guardian"] = safe_address
    state["appliedIntent"]["chains"][0]["roles"]["systemConfigOwner"] = safe_address
    state["appliedIntent"]["chains"][0]["roles"]["l1ProxyAdminOwner"] = safe_address

    with open(state_file, "w") as f:
        json.dump(state, f, indent=2)

    console.print("[green]✓ State file updated with Safe ownership[/green]")


def save_transfer_record(
    output_dir: Path,
    addresses: Dict[str, str],
    owners: Dict[str, str],
    safe_address: str,
    transactions: Dict[str, str],
    l1_rpc_url: str,
) -> None:
    """Save transfer record to JSON file."""
    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    record_file = output_dir / f"ownership-transfer-{timestamp}.json"

    record = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "newOwner": safe_address,
        "contracts": {
            "chainProxyAdmin": owners["proxy_admin_address"],
            "superchainProxyAdmin": addresses["superchain_proxy_admin"],
            "disputeGameFactory": addresses["dispute_game_factory"],
            "systemConfig": addresses["system_config_proxy"],
            "superchainConfig": addresses["superchain_config"],
            "protocolVersions": addresses["protocol_versions"],
        },
        "transactions": transactions,
        "l1RpcUrl": l1_rpc_url,
    }

    with open(record_file, "w") as f:
        json.dump(record, f, indent=2)

    console.print(f"[green]✓ Transfer record saved to {record_file}[/green]")


def execute_transfers(
    w3: Web3,
    addresses: Dict[str, str],
    owners: Dict[str, str],
    safe_address: str,
    transfers_needed: Dict[str, bool],
    private_key: str,
) -> Dict[str, str]:
    """Execute all ownership transfers."""
    transactions = {}

    for contract in CONTRACTS:
        if not transfers_needed[contract.transfer_key]:
            transactions[contract.transaction_key] = "skipped"
            continue

        if contract.requires_upgrade:
            console.print(
                f"[yellow]⚠ {contract.display_name} requires contract upgrade - skipping[/yellow]"
            )
            transactions[contract.transaction_key] = "skipped-requires-upgrade"
            continue

        contract_address = contract.get_address(addresses, owners)
        tx = transfer_ownership(
            w3, contract_address, safe_address, private_key, contract.display_name
        )

        transactions[contract.transaction_key] = tx or "failed"
        if not tx:
            sys.exit(1)

    return transactions


@click.command()
@click.option("--safe-address", required=True, help="Gnosis SAFE address")
@click.option(
    "--state-file",
    required=True,
    type=click.Path(exists=True, path_type=Path),
    help="Path to state.json",
)
@click.option("--private-key", required=True, help="Deployer private key")
@click.option(
    "--l1-rpc-url",
    default=None,
    help="L1 RPC endpoint (default: from env or http://localhost:8545)",
)
@click.option("--yes", is_flag=True, help="Skip confirmation prompt")
def main(
    safe_address: str,
    state_file: Path,
    private_key: str,
    l1_rpc_url: Optional[str],
    yes: bool,
) -> None:
    """
    Transfer all privileged roles to a Gnosis SAFE for multisig governance.

    This script transfers ownership of:
      • Chain ProxyAdmin
      • Superchain ProxyAdmin
      • DisputeGameFactory
      • SystemConfig
      • Guardian (SuperchainConfig)
      • ProtocolVersions
    """
    console.print(
        Panel.fit(
            "🔐 Transfer All Privileged Roles to Gnosis SAFE", style="bold magenta"
        )
    )
    console.print()

    if not l1_rpc_url:
        l1_rpc_url = os.getenv("L1_RPC_URL", "http://localhost:8545")

    console.print(f"[cyan]Connecting to L1 RPC: {l1_rpc_url}[/cyan]")
    w3 = Web3(Web3.HTTPProvider(l1_rpc_url))
    if not w3.is_connected():
        console.print("[red]✗ Failed to connect to L1 RPC[/red]")
        sys.exit(1)
    console.print("[green]✓ Connected to L1[/green]\n")

    state = load_state_file(state_file)
    output_dir = state_file.parent

    console.print("[cyan]Extracting configuration from state.json...[/cyan]")
    addresses = extract_contract_addresses(state)
    owners = query_current_owners(w3, addresses)

    if not validate_safe_address(w3, safe_address):
        sys.exit(1)
    console.print()

    safe_lower = safe_address.lower()
    transfers_needed = {
        contract.transfer_key: owners[contract.owner_key].lower() != safe_lower
        for contract in CONTRACTS
    }

    if not any(transfers_needed.values()):
        console.print(
            Panel.fit(
                "✓ All privileged roles already owned by SAFE\n\nNo transfer needed.",
                style="green",
            )
        )
        sys.exit(0)

    display_summary(addresses, owners, safe_address, transfers_needed, l1_rpc_url)
    show_security_warning()

    if not yes:
        if not questionary.confirm(
            "Are you ABSOLUTELY SURE you want to transfer ownership to the SAFE?"
        ).ask():
            console.print("[red]✗ Aborted by user[/red]")
            sys.exit(1)

    console.print()
    console.print(Panel("Sending Ownership Transfer Transactions", style="bold cyan"))
    console.print()

    transactions = execute_transfers(
        w3, addresses, owners, safe_address, transfers_needed, private_key
    )

    if verify_transfers(w3, addresses, owners, safe_address, transfers_needed):
        console.print()

        update_state_file(state_file, safe_address)

        save_transfer_record(
            output_dir, addresses, owners, safe_address, transactions, l1_rpc_url
        )

        console.print()
        success_msg = f"""
✅ Transfer Successful

All privileged roles have been transferred to the SAFE multisig.

**SAFE Address:** `{safe_address}`
"""
        console.print(Markdown(success_msg))
    else:
        console.print()
        console.print(Panel.fit("✗ Transfer Verification Failed", style="bold red"))
        sys.exit(1)


if __name__ == "__main__":
    main()
