# GitHub release checksums and archive replication (Core #288)

Use these commands privately before rollout. The canonical workflow now shares the release verification helpers. Do not point them at existing pilot roots or schedule them as part of testing.

## Release preparation

Use the publisher Python environment with cryptography and jsonschema. Keep the trusted public pin outside the candidate files. Start from the independently reviewed release selection, build-info and Core commit. Retain the canonical workflow's signature, membership, build provenance and previous-snapshot checks. In a private staging checkout with the exact signed pair and complete flat directory of release TARs run

```sh
python hub/publisher/github_authority.py --pin /private/pin.json prepare /stage/hub/manifests /stage/archives
```

The output is `releases/<tag>/SHA256SUMS` inside the manifests directory. Each ASCII line is a lowercase SHA-256 digest, two spaces, the release tag, slash, exact archive basename and LF. Sort full lines bytewise. The Ed25519-signed catalogue binds the URL, ID, version and digest. Core reconstructs every line before trusting the file. No additional signing key is needed. Never overwrite a changed inventory under the same tag. For a future approved rollout, review the inventory and signed pair as one GitHub change after verifying the release assets. Keep old inventory paths. This utility does not publish or replace the canonical workflow.

## Mirror operator

Use an empty dedicated directory on a local POSIX filesystem with atomic rename, symlinks, hard links and flock. Restrict writes to the operator. Supply only the independently provisioned public pin. After GitHub rollout and separate approval the pull command is

```sh
python hub/publisher/github_authority.py --pin /private/pin.json sync /private/replica
```

Only the fixed GitHub main manifest endpoints and exact GitHub release asset URLs are used. A single GitHub asset redirect is allowed. The worker verifies signature, freshness, inventory, archive hashes and internal identities before replacing the current symlink. It rechecks expiry after staging. Unchanged generations are reverified locally. Renewals may share immutable archive inodes. Never edit generation contents in place. Failed attempts leave the previous link intact and stage material available for review.

Expose only `current/archives/` through a read-only HTTPS alias with directory listing disabled. Arrange read and traversal access for the serving process before deployment (new staging directories use mode 0700). Never expose the root, stage directories or approval state. Preserve old generations and monitor disk usage. A missing current link with prior generations requires operator review. On failure disable mirror routing and keep the last verified state. Never regenerate metadata or lower the approval history. Review key rotation, concurrency and retention before scheduling.

## Private tests

Run `python hub/publisher/test_github_authority.py -v`. Nine offline tests exercise preparation, signature and inventory failures, exact replica copies, stale and equal-time changes, bad versions, unexpected origins, mid-sync expiry, interrupted release replacement and recovery. For Core interoperation run the following from hub/publisher with a new private destination, then pass that destination to Core's hub-replica-288.php probe. The private key exists only in memory.

```python
import json, shutil
from test_github_authority import Replica
case = Replica('test_atomic')
case.setUp()
case.pull()
(case.root / 'fixture-pin.json').write_text(json.dumps(case.pin))
shutil.copytree(case.root, '/private/replica-fixture', symlinks=True)
case.doCleanups()
```

## Canonical workflow rollout

The canonical workflow validates pull requests and relevant main pushes without running its publication job. The existing scheduled and manually dispatched main runs keep their signature, expiry, reviewed selection, release pin, rollback and branch-head checks. The signing source and schedule are unchanged. Initial inventory creation requires separate release approval. Until then leave the repository variable `EXTENDED_GITHUB_INVENTORY` unset and do not manually populate the releases directory.

After approval, set that variable to the literal string `true` for the first inventory-enabled canonical run. On first promotion the updater verifies every release archive against the signed catalogue and internal metadata before writing the new inventory. Existing inventories must match byte for byte. The presence of the releases directory keeps subsequent releases subject to the same gate even if the variable is cleared. A failed download or conflicting checksum stops promotion. Retain the previous Git commit and retry after correcting the source. Never rewrite an immutable inventory to fix a changed asset.

The job stages only the verified pair and its exact release inventory. An initially missing inventory is committed even when the pair is unchanged. Once the inventory is present, identical renewals skip redundant archive downloads. Confirm all three GitHub paths and the Git tree before enabling pull mirrors or opting clients into enforcement. Keep former pilots available pending live testing.

Private validation at 7f478d71 passed 7 canonical tests, 10 pilot tests and 9 publisher/replica tests. A disposable Git index confirmed both the single new inventory and the three-file change without staging unrelated files. Core's https-288.py probe exercised the mirror and client over private TLS with synthetic assets. No live dispatch, production variable change or publication was part of acceptance.
