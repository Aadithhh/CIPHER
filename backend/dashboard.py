import os
from pathlib import Path
import requests
from dotenv import find_dotenv, load_dotenv
from flask import Flask, redirect, render_template, request, url_for
from web3 import Web3

env_file = find_dotenv()
if not env_file:
    candidate = Path(__file__).resolve().parent / "blockchain" / ".env"
    if candidate.exists():
        env_file = str(candidate)
load_dotenv(env_file)

app = Flask(__name__)

ETHERSCAN_V2_URL = "https://api.etherscan.io/v2/api"
AMOY_CHAIN_ID = 80002

AMOY_RPC = os.getenv("AMOY_RPC") or os.getenv("RPC_URL", "")
PRIVATE_KEY = os.getenv("PRIVATE_KEY", "")
CONTRACT_ADDRESS = os.getenv("CONTRACT_ADDRESS", "")
PINATA_JWT = os.getenv("PINATA_JWT", "")
POLYGONSCAN_API_KEY = os.getenv("POLYGONSCAN_API_KEY") or os.getenv("ETHERSCAN_API_KEY", "")
PINATA_GATEWAY = os.getenv("PINATA_GATEWAY", "https://gateway.pinata.cloud/ipfs").rstrip("/")

# Tracks whether the admin wallet is actively connected in the dashboard session
WALLET_SESSION_CONNECTED = True


def get_web3_and_wallet(session_connected: bool):
    if not session_connected:
        return None, ""
    w3 = Web3(Web3.HTTPProvider(AMOY_RPC)) if AMOY_RPC else None
    wallet_address = ""
    if PRIVATE_KEY:
        try:
            key = PRIVATE_KEY if PRIVATE_KEY.startswith("0x") else f"0x{PRIVATE_KEY}"
            wallet_address = Web3().eth.account.from_key(key).address
        except Exception:
            wallet_address = ""
    return w3, wallet_address


def fetch_amoy_receipt_via_api(tx_hash: str) -> dict:
    if not tx_hash.startswith("0x"):
        tx_hash = f"0x{tx_hash}"

    params = {
        "chainid": AMOY_CHAIN_ID,
        "module": "proxy",
        "action": "eth_getTransactionReceipt",
        "txhash": tx_hash,
    }
    if POLYGONSCAN_API_KEY:
        params["apikey"] = POLYGONSCAN_API_KEY

    resp = requests.get(ETHERSCAN_V2_URL, params=params, timeout=15)
    resp.raise_for_status()
    payload = resp.json()
    receipt = payload.get("result")

    if not receipt or isinstance(receipt, str):
        raise ValueError(f"Polygon Amoy API returned no receipt yet for {tx_hash}")

    block_number = int(receipt["blockNumber"], 16) if receipt.get("blockNumber") else None
    gas_used = int(receipt["gasUsed"], 16) if receipt.get("gasUsed") else None
    status_code = int(receipt["status"], 16) if receipt.get("status") else None

    return {
        "tx_hash": tx_hash,
        "status": "Confirmed (Success)" if status_code == 1 else "Failed / Pending",
        "block_number": block_number,
        "gas_used": gas_used,
        "from_address": receipt.get("from"),
        "contract_address": receipt.get("to"),
        "explorer_url": f"https://amoy.polygonscan.com/tx/{tx_hash}",
    }


def get_admin_telemetry(w3, wallet_address: str, session_connected: bool) -> dict:
    if not session_connected:
        return {
            "connected": False,
            "rpc_url": "Disconnected",
            "wallet_id": "Disconnected",
            "contract_address": CONTRACT_ADDRESS or "Not configured",
            "balance": "Unavailable",
            "tx_count": 0,
            "total_gas_fee_pol": "0.00000000",
            "transactions": [],
            "api_error": None,
        }

    connected = bool(w3 and w3.is_connected())
    balance_pol = "Unavailable"
    if connected and wallet_address:
        try:
            wei_bal = w3.eth.get_balance(Web3.to_checksum_address(wallet_address))
            balance_pol = f"{float(w3.from_wei(wei_bal, 'ether')):.6f} POL"
        except Exception:
            balance_pol = "Error fetching balance"

    tx_history = []
    total_gas_fee_pol = 0.0
    api_error = None

    if wallet_address:
        if POLYGONSCAN_API_KEY:
            params = {
                "chainid": AMOY_CHAIN_ID,
                "module": "account",
                "action": "txlist",
                "address": wallet_address,
                "page": 1,
                "offset": 20,
                "sort": "desc",
                "apikey": POLYGONSCAN_API_KEY,
            }
            try:
                resp = requests.get(ETHERSCAN_V2_URL, params=params, timeout=15)
                resp.raise_for_status()
                data = resp.json()
                if isinstance(data.get("result"), list):
                    for tx in data["result"]:
                        gas_used = int(tx.get("gasUsed") or 0)
                        gas_price_wei = int(tx.get("gasPrice") or 0)
                        fee_wei = gas_used * gas_price_wei
                        fee_pol = float(Web3.from_wei(fee_wei, "ether"))
                        total_gas_fee_pol += fee_pol
                        tx_hash = tx.get("hash", "")
                        tx_history.append({
                            "hash": tx_hash,
                            "block_number": str(tx.get("blockNumber") or ""),
                            "to": tx.get("to") or "",
                            "status": "Success" if tx.get("txreceipt_status") == "1" else "Failed",
                            "gas_used": gas_used,
                            "gas_price_gwei": f"{gas_price_wei / 1e9:.2f}",
                            "gas_fee_pol": f"{fee_pol:.8f}",
                            "explorer_url": f"https://amoy.polygonscan.com/tx/{tx_hash}",
                        })
                else:
                    msg = data.get("message") or ""
                    res_txt = data.get("result") or ""
                    if "No transactions found" not in f"{msg} {res_txt}":
                        api_error = f"{msg}: {res_txt}".strip(": ")
            except Exception as exc:
                api_error = str(exc)

        if not tx_history and AMOY_RPC and "alchemy.com" in AMOY_RPC:
            try:
                rpc_payload = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "alchemy_getAssetTransfers",
                    "params": [{
                        "fromBlock": "0x0",
                        "toBlock": "latest",
                        "fromAddress": wallet_address,
                        "category": ["external"],
                        "order": "desc",
                        "maxCount": "0x14",
                    }],
                }
                r = requests.post(AMOY_RPC, json=rpc_payload, timeout=15).json()
                transfers = r.get("result", {}).get("transfers", [])
                for item in transfers:
                    tx_hash = item.get("hash")
                    if not tx_hash or not w3:
                        continue
                    receipt = w3.eth.get_transaction_receipt(tx_hash)
                    gas_used = receipt.get("gasUsed", 0)
                    gas_price_wei = receipt.get("effectiveGasPrice", 0)
                    fee_pol = float(Web3.from_wei(gas_used * gas_price_wei, "ether"))
                    total_gas_fee_pol += fee_pol
                    tx_history.append({
                        "hash": tx_hash,
                        "block_number": str(receipt.get("blockNumber") or ""),
                        "to": receipt.get("to") or "",
                        "status": "Success" if receipt.get("status") == 1 else "Failed",
                        "gas_used": gas_used,
                        "gas_price_gwei": f"{gas_price_wei / 1e9:.2f}",
                        "gas_fee_pol": f"{fee_pol:.8f}",
                        "explorer_url": f"https://amoy.polygonscan.com/tx/{tx_hash}",
                    })
                if tx_history:
                    api_error = None
            except Exception as exc:
                if not api_error:
                    api_error = str(exc)

    return {
        "connected": connected,
        "rpc_url": AMOY_RPC or "Not set",
        "wallet_id": wallet_address or "Not configured",
        "contract_address": CONTRACT_ADDRESS or "Not configured",
        "balance": balance_pol,
        "tx_count": len(tx_history),
        "total_gas_fee_pol": f"{total_gas_fee_pol:.8f}",
        "transactions": tx_history,
        "api_error": api_error,
    }


def filter_admin_transactions(transactions: list, query: str) -> list:
    q = query.strip().lower()
    if not q:
        return transactions
    return [
        tx for tx in transactions
        if q in str(tx.get("hash", "")).lower()
        or q in str(tx.get("block_number", "")).lower()
        or q in str(tx.get("to", "")).lower()
        or q in str(tx.get("status", "")).lower()
    ]


def get_client_evidence_records(tx_history: list) -> list:
    records = []
    if PINATA_JWT:
        try:
            headers = {"Authorization": f"Bearer {PINATA_JWT}"}
            resp = requests.get(
                "https://api.pinata.cloud/data/pinList?status=pinned&pageLimit=20",
                headers=headers,
                timeout=15,
            )
            resp.raise_for_status()
            rows = resp.json().get("rows", [])
            for idx, row in enumerate(rows):
                meta = row.get("metadata") or {}
                keyvalues = meta.get("keyvalues") or {}
                matched_tx = (
                    keyvalues.get("tx_hash")
                    or (tx_history[idx]["hash"] if idx < len(tx_history) else "")
                )
                records.append({
                    "name": meta.get("name") or row.get("ipfs_pin_hash", "Evidence File"),
                    "tx_hash": matched_tx,
                    "date_pinned": row.get("date_pinned", ""),
                    "explorer_url": f"https://amoy.polygonscan.com/tx/{matched_tx}" if matched_tx else "",
                })
            return records
        except Exception:
            pass

    for tx in tx_history:
        tx_hash = tx.get("hash", "")
        records.append({
            "name": "Anchored Incident Record",
            "tx_hash": tx_hash,
            "date_pinned": f"Block #{tx.get('block_number')}",
            "explorer_url": f"https://amoy.polygonscan.com/tx/{tx_hash}" if tx_hash else "",
        })
    return records


@app.route("/", methods=["GET", "POST"])
def client_view():
    result = None
    error = None

    if request.method == "POST":
        try:
            tx_hash = request.form.get("tx_hash", "").strip()
            if not tx_hash:
                raise ValueError("Please enter a transaction hash.")

            api_receipt = fetch_amoy_receipt_via_api(tx_hash)
            result = {
                "mode": "Polygon Amoy API Receipt Lookup",
                "file_name": "Archived Evidence Record",
                "blockchain": api_receipt,
            }
        except Exception as exc:
            error = str(exc)

    w3, wallet_address = get_web3_and_wallet(WALLET_SESSION_CONNECTED)
    admin_data = get_admin_telemetry(w3, wallet_address, WALLET_SESSION_CONNECTED)
    evidence_records = get_client_evidence_records(admin_data["transactions"])

    return render_template(
        "client.html",
        result=result,
        error=error,
        evidence_records=evidence_records,
    )


@app.route("/admin", methods=["GET", "POST"])
def admin_view():
    global WALLET_SESSION_CONNECTED

    admin_search = request.form.get("admin_search", request.args.get("admin_search", "")).strip()

    if request.method == "POST":
        action = request.form.get("action", "search")
        if action == "toggle_wallet":
            desired_state = request.form.get("target_state", "connect")
            WALLET_SESSION_CONNECTED = (desired_state == "connect")
            return redirect(url_for("admin_view", admin_search=admin_search))

    w3, wallet_address = get_web3_and_wallet(WALLET_SESSION_CONNECTED)
    admin_data = get_admin_telemetry(w3, wallet_address, WALLET_SESSION_CONNECTED)
    filtered_txs = filter_admin_transactions(admin_data["transactions"], admin_search)

    return render_template(
        "admin.html",
        admin=admin_data,
        filtered_txs=filtered_txs,
        admin_search=admin_search,
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)