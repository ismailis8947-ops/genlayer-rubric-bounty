#!/usr/bin/env python3
"""Deploy RubricBounty to GenLayer Studio (studionet) and exercise it.

Uses the dedicated agent wallet as sponsor and an ephemeral account as
worker. Test GEN only. Never prints private keys.

Usage: ~/workspace/genlayer-portal/.venv/bin/python scripts/deploy_and_test.py
Writes deployment.json next to this script's parent directory.
"""
import json
import os
import time

from eth_account import Account
from eth_utils import to_checksum_address
from genlayer_py import create_client
from genlayer_py.chains import studionet

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WALLET_FILE = os.path.expanduser(
    os.environ.get("GENLAYER_WALLET_FILE", "~/.genlayer-wallet.json")
)
CONTRACT_FILE = os.path.join(ROOT, "contracts", "rubric_bounty.py")
OUT_FILE = os.path.join(ROOT, "deployment.json")
EXPLORER = "https://explorer-studio.genlayer.com/tx/"


def log(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


def tx_hash(tx) -> str:
    h = tx.hex() if hasattr(tx, "hex") else str(tx)
    return h if h.startswith("0x") else "0x" + h


def fees_for_write(client, account, address, method, args, value=0):
    estimate = client.estimate_transaction_fees_for_write(
        address=to_checksum_address(address),
        function_name=method,
        account=account,
        args=args,
        value=value,
    )
    fees = {"distribution": estimate["distribution"], "feeValue": estimate["feeValue"]}
    if estimate.get("messageAllocations"):
        fees["messageAllocations"] = estimate["messageAllocations"]
    return fees


def wait_decided(client, h, label):
    deadline = time.time() + 1200
    last = None
    while time.time() < deadline:
        tx = client.get_transaction(h)
        lifecycle = tx.get("lifecycle", {}) if isinstance(tx, dict) else {}
        status = f"{lifecycle.get('state')}/{lifecycle.get('outcome')}"
        if status != last:
            last = status
            log("tx_status", label=label, tx=h, status=last)
        if lifecycle.get("state") in ("decided", "finalized") and lifecycle.get(
            "outcome"
        ) in ("accepted", "majority_agree", None):
            return tx
        if lifecycle.get("outcome") in ("undetermined", "failed", "canceled", "cancelled"):
            raise RuntimeError(f"{label} tx {h} ended {last}")
        time.sleep(10)
    raise TimeoutError(f"{label} tx {h} not decided, last={last}")


def main():
    with open(WALLET_FILE) as f:
        sponsor = Account.from_key(json.load(f)["private_key"])
    worker = Account.create()
    client = create_client(chain=studionet, account=sponsor)
    log("accounts", sponsor=sponsor.address, worker=worker.address)
    log("sponsor_balance_wei", balance=str(client.get_balance(sponsor.address)))

    # Fund sponsor + worker with test GEN if low.
    for acct, amount in ((sponsor, 10**18), (worker, 10**17)):
        if client.get_balance(acct.address) < amount // 2:
            h = tx_hash(client.fund_account(acct.address, amount))
            log("funded", address=acct.address, tx=h)
            time.sleep(5)

    with open(CONTRACT_FILE) as f:
        code = f.read()

    estimate = client.estimate_transaction_fees()
    log("deploy_fee_estimate", keys=list(estimate.keys()) if isinstance(estimate, dict) else str(type(estimate)))
    fees = None
    if isinstance(estimate, dict) and "distribution" in estimate:
        fees = {"distribution": estimate["distribution"], "feeValue": estimate["feeValue"]}
        if estimate.get("messageAllocations"):
            fees["messageAllocations"] = estimate["messageAllocations"]

    existing = os.environ.get("RUBRIC_BOUNTY_ADDRESS")
    existing_tx = os.environ.get("RUBRIC_BOUNTY_DEPLOY_TX")
    if existing and existing_tx:
        address = to_checksum_address(existing)
        deploy_tx = existing_tx
        log("reusing_deployment", address=address, tx=deploy_tx)
    else:
        deploy_tx = tx_hash(client.deploy_contract(code=code, account=sponsor, fees=fees))
        log("deploy_sent", tx=deploy_tx, explorer=EXPLORER + deploy_tx)
        receipt = wait_decided(client, deploy_tx, "deploy")
        address = None
        if isinstance(receipt, dict):
            for key in ("contract_address", "recipient", "to_address", "address"):
                if receipt.get(key):
                    address = to_checksum_address(str(receipt[key]))
                    break
        if not address:
            raise RuntimeError("could not determine deployed contract address from receipt")
    log("deployed", address=address)

    record = {
        "network": "GenLayer Studio (studionet, chain 61999)",
        "contract_address": address,
        "deploy_tx": deploy_tx,
        "deploy_explorer": EXPLORER + deploy_tx,
        "sponsor": sponsor.address,
        "worker_test_account": worker.address,
        "transactions": {},
    }

    rubric = json.dumps([
        {"name": "Accuracy", "description": "The summary correctly states what the evidence page is and what it is for, with no invented claims.", "weight": 50},
        {"name": "Completeness", "description": "The summary covers the page's main points: its purpose, who maintains it, and how it may be used.", "weight": 30},
        {"name": "Clarity", "description": "The summary is concise, well-structured and easy to understand.", "weight": 20},
    ])
    reward = 10**16  # 0.01 test GEN
    args = [
        "Summarize the example.org page",
        "Write a short summary of https://example.org: what it is, who maintains it, and how it may be used. Submit the page URL as evidence with your summary.",
        rubric,
    ]
    fees = fees_for_write(client, sponsor, address, "create_bounty", args, value=reward)
    h = tx_hash(client.write_contract(address=address, function_name="create_bounty", account=sponsor, args=args, value=reward, fees=fees))
    log("create_bounty_sent", tx=h)
    wait_decided(client, h, "create_bounty")
    record["transactions"]["create_bounty"] = h

    count = client.read_contract(address=address, function_name="get_bounty_count", args=[])
    log("bounty_count", count=str(count))
    bounty_id = int(count)

    summary = (
        "example.org is a reserved example domain maintained by IANA for use in "
        "documentation and illustrative examples. The page explains the domain may "
        "be used in examples without prior coordination or asking for permission, "
        "and it is not intended for operational use."
    )
    args = [bounty_id, "https://example.org", summary]
    fees = fees_for_write(client, worker, address, "submit_work", args)
    h = tx_hash(client.write_contract(address=address, function_name="submit_work", account=worker, args=args, fees=fees))
    log("submit_work_sent", tx=h)
    wait_decided(client, h, "submit_work")
    record["transactions"]["submit_work"] = h

    args = [bounty_id]
    fees = fees_for_write(client, sponsor, address, "evaluate", args)
    h = tx_hash(client.write_contract(address=address, function_name="evaluate", account=sponsor, args=args, fees=fees))
    log("evaluate_sent", tx=h)
    wait_decided(client, h, "evaluate")
    record["transactions"]["evaluate"] = h

    state = client.read_contract(address=address, function_name="get_bounty", args=[bounty_id])
    log("bounty_after_evaluate", state=str(state)[:1000])
    record["bounty_after_evaluate"] = json.loads(state) if isinstance(state, str) else str(state)

    fees = fees_for_write(client, sponsor, address, "finalize", args)
    h = tx_hash(client.write_contract(address=address, function_name="finalize", account=sponsor, args=args, fees=fees))
    log("finalize_sent", tx=h)
    wait_decided(client, h, "finalize")
    record["transactions"]["finalize"] = h

    state = client.read_contract(address=address, function_name="get_bounty", args=[bounty_id])
    log("bounty_final", state=str(state)[:1000])
    record["bounty_final"] = json.loads(state) if isinstance(state, str) else str(state)
    record["explorer_links"] = {k: EXPLORER + v for k, v in record["transactions"].items()}

    with open(OUT_FILE, "w") as f:
        json.dump(record, f, indent=2)
    log("done", out=OUT_FILE, address=address)


if __name__ == "__main__":
    main()
