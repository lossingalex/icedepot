# Proposal

## Why

Three small problems found while using IceDepot on a real account:

1. When the setup stack is in one region and the AWS settings name another as the default, IceDepot says there is no bucket and to deploy the stack. The archive exists; IceDepot only looks in the wrong region.
2. The home page starts a catalog sync, says "Syncing" and then stays like that until the person reloads it.
3. 30 catalog snapshots are more than a recovery needs. Each one is a full copy of the catalog in S3 Standard.

## What Changes

- The bucket check looks at the names of the account's buckets when the expected one is missing or refused. When an archive bucket exists in another region, it names both regions, says where the wrong one comes from, and gives the command that fixes it.
- The home page reloads itself every few seconds while a sync runs, and stops when it ends.
- The newest 10 snapshots are kept instead of 30.

The three are in one pull request because each is a few lines.

## Capabilities

### Modified Capabilities

- `bucket-health`: an archive bucket in another region is found and explained.
- `catalog-sync`: the home page follows a running sync.
- `catalog-snapshots`: 10 snapshots are kept.

## Impact

- `core/health.py`, `core/config.py`, `core/snapshot.py`, `web/templates/home.html`, README, `docs/SPEC.md` (snapshot count).
- One more read: `ListBuckets`, only when the expected bucket cannot be read. The setup stack already allows it for the everyday role. No change to the stack, no new dependency.
- Safety rules unchanged. The next save removes the snapshots older than the newest 10, only under `_catalog/`.
