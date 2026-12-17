"""Seed and capture only the pinned disposable Subtensor development chain."""

import asyncio
import json
import secrets
import sys
from dataclasses import dataclass
from typing import Any

LOCAL_GENESIS = "0x60dfb36879de4df89fa38213197aef44360b5e33acc76af75268245cb5d04f45"
IMAGE_DIGEST = "sha256:0245f346bbfa60a594a9e550493e70bb8583f134834ed9837491487e3fff5382"
TAO = 10**9
NETUID = 2


@dataclass
class DevWallet:
    coldkey: Any
    hotkey: Any

    @property
    def coldkeypub(self):
        return self.coldkey.public_only()


def capture(port):
    if not 1 <= port <= 65535:
        raise ValueError("RPC port must be in 1–65535")
    try:
        return asyncio.run(asyncio.wait_for(_capture(port), timeout=240))
    except asyncio.TimeoutError as exc:
        raise RuntimeError("localnet timed out; verify the pinned chain is producing blocks") from exc


async def _capture(port):
    import bittensor as bt
    from bittensor import sp_core
    from websockets.asyncio.client import connect
    from websockets.exceptions import InvalidHandshake

    calls = bt.calls
    endpoint = f"ws://127.0.0.1:{port}"
    try:
        async with connect(endpoint, open_timeout=5) as rpc:
            await rpc.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "chain_getBlockHash", "params": [0]}))
            genesis = json.loads(await rpc.recv()).get("result")
    except (OSError, InvalidHandshake) as exc:
        raise RuntimeError("local RPC is not ready; wait for the pinned container to boot") from exc
    if genesis != LOCAL_GENESIS:
        raise ValueError("RPC genesis does not match the pinned development chain; no writes made")
    async with bt.Subtensor(endpoint) as chain:
        alice = sp_core.Keypair.from_uri("//Alice")
        if await chain.query(("Sudo", "Key")) != alice.ss58_address:
            raise ValueError("RPC is not controlled by the expected development account")
        if await chain.query(("SubtensorModule", "NetworksAdded"), [NETUID]):
            raise ValueError("NetUID 2 already exists; restart the disposable container before seeding")

        keys = [sp_core.Keypair.from_seed(secrets.token_bytes(32)) for _ in range(6)]
        wallets = [DevWallet(alice, key) for key in keys]
        validator_roles = ("honest", "honest", "copier")
        receipts = []

        async def submit(label, call, wallet=wallets[0], *, signer="coldkey", legacy_registration=False):
            if legacy_registration:
                unsigned = await chain.prepare_call(call, address=alice.ss58_address)
                if unsigned.genesis_hash != LOCAL_GENESIS:
                    raise RuntimeError("registration signature refused: wrong genesis")
                result = await chain.submit_signature(unsigned, alice.sign(unsigned.payload))
            else:
                result = await chain.submit_call(call, wallet, signer=signer, shielded=False)
            if not result.success:
                raise RuntimeError(f"{label}: {result.error or result.message}")
            print(f"  {label}: {result.extrinsic_id}", file=sys.stderr, flush=True)
            receipts.append({"action": label, "extrinsic_id": result.extrinsic_id,
                             "block_hash": result.block_hash})
            return result

        async def batch(label, entries, *, sudo=False, legacy_registration=False):
            if sudo:
                entries = [calls.Sudo.sudo(await chain.compose(call)) for call in entries]
            return await submit(label, calls.Utility.batch_all([await chain.compose(call) for call in entries]),
                                legacy_registration=legacy_registration)

        await submit("register subnet", calls.SubtensorModule.register_network(keys[0].ss58_address))
        if not await chain.query(("SubtensorModule", "NetworksAdded"), [NETUID]):
            raise RuntimeError("newly registered subnet was not assigned NetUID 2")
        admin = calls.AdminUtils
        await batch("configure local subnet", [
            admin.sudo_set_admin_freeze_window(0),
            admin.sudo_set_max_registrations_per_block(NETUID, 16),
            admin.sudo_set_target_registrations_per_interval(NETUID, 16),
            admin.sudo_set_network_registration_allowed(NETUID, True),
            admin.sudo_set_commit_reveal_weights_enabled(NETUID, False),
            admin.sudo_set_weights_set_rate_limit(NETUID, 0),
            admin.sudo_set_min_allowed_weights(NETUID, 1),
            admin.sudo_set_stake_threshold(0),
            admin.sudo_set_tempo(NETUID, 8),
        ], sudo=True)
        if await chain.query(("SubtensorModule", "CommitRevealWeightsEnabled"), [NETUID]):
            raise RuntimeError("localnet still requires commit-reveal after configuration")
        await submit("activate subnet", calls.SubtensorModule.start_call(NETUID))
        await batch("register participants", [
            calls.SubtensorModule.register_limit(NETUID, key.ss58_address, 50 * TAO) for key in keys[1:]
        ], legacy_registration=True)
        await batch("fund and stake local validators", [
            call for key in keys[:3] for call in (
                calls.Balances.transfer_keep_alive(key.ss58_address, 5 * TAO),
                calls.SubtensorModule.add_stake(key.ss58_address, NETUID, 100 * TAO),
            )
        ])
        uid_by_address = {n.hotkey: n.uid for n in await chain.neurons.all(NETUID)}
        uids = [uid_by_address[k.ss58_address] for k in keys]
        validator_uids = uids[:3]
        miner_uids = uids[3:]
        async def wait_for_permits():
            while True:
                neurons = await chain.neurons.all(NETUID)
                if set(validator_uids) <= {n.uid for n in neurons if n.validator_permit}:
                    return
                await asyncio.sleep(2)

        try:
            await asyncio.wait_for(wait_for_permits(), timeout=60)
        except asyncio.TimeoutError as exc:
            raise RuntimeError("local epoch did not grant all three validator permits") from exc
        snapshots = []
        for vectors in (
            ([65535, 30000, 8000], [65535, 37000, 10000], [65535, 30000, 8000]),
            ([12000, 65535, 27000], [16000, 65535, 32000], [65535, 30000, 8000]),
            ([24000, 12000, 65535], [19000, 17000, 65535], [12000, 65535, 27000]),
        ):
            for uid, wallet, vector in zip(validator_uids, wallets, vectors):
                await submit(f"set weights for UID {uid}", calls.SubtensorModule.set_weights(
                    NETUID, miner_uids, vector, 0
                ), wallet, signer="hotkey")
            block = await chain.block()
            block_info = await chain.block_info(block)
            graph = await chain.subnets.metagraph(NETUID, block=block, commitments=False)
            weights = await chain.weights.weights(NETUID, block=block)
            if graph is None or not all(weights.get(uid) for uid in validator_uids):
                raise RuntimeError("pinned metagraph or validator weight rows were missing")
            snapshots.append({
                "block": block,
                "block_hash": block_info.hash,
                "metagraph": {
                    "netuid": NETUID,
                    "neuron_uids": sorted(n.uid for n in graph.neurons),
                    "permitted_uids": sorted(n.uid for n in graph.neurons if n.validator_permit),
                },
                "weights": {
                    str(uid): {str(m): weights[uid].get(m, 0.0) for m in miner_uids}
                    for uid in validator_uids
                },
            })
        return {"netuid": NETUID, "genesis_hash": LOCAL_GENESIS, "image_digest": IMAGE_DIGEST,
                "miner_uids": miner_uids,
                "validator_roles": dict(zip(map(str, validator_uids), validator_roles)),
                "snapshots": snapshots, "extrinsics": receipts}
