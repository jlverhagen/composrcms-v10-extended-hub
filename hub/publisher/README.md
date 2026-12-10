# Publisher prototype

`build_catalogue.py` validates local uncompressed addon TAR packages, checks the package ID against a single `addon.inf` name assignment, computes SHA-256 and emits deterministic unsigned JSON. The TAR scanner requires aligned blocks, an intact two-block end marker and zero-only trailing padding. It checks basic header fields, paths, entry types, duplicates and file/directory conflicts against the PHP preflight rules.

Build from a stable directory containing only the intended packages. Real exports still need comparison against the stock Composr exporter and importer. The publisher preserves the explicit Unix UTC `issued_at` and `expires_at` values, validates freshness against the current clock, and checks the output against the addon catalogue schema. It needs Python and `jsonschema`. Copy `hub/examples/catalogue-source.json` and update both example timestamps for the intended publication window. Set the expiry in the future and within 30 days of issuance. The builder keeps the supplied timestamps so identical inputs produce identical unsigned bytes during that window.

Build and sign locally from the checkpoint root. Set the catalogue key file and key ID separately from the core release key.

```sh
python3 hub/publisher/build_catalogue.py \
    --input "$catalogue_source" --package-root "$package_dir" --output "$catalogue_output"
python3 hub/publisher/sign_manifest.py \
    --manifest "$catalogue_output" --private-key "$CATALOGUE_KEY_FILE" \
    --key-id "$CATALOGUE_KEY_ID" --signature-output "$catalogue_signature"
```

Review package provenance and licensing before publication. For verified catalogues passed to the offline merger, source identity and priority come from the registry. Unspecified registry priority is zero. See [component tests](../tests/README.md).

The offline addon TAR builder requires a core checkout whose `create_addon` supports a generated metadata timestamp. It fixes the generated `addon.inf` timestamp to zero; normal CMS exports retain their existing current-time behavior. Repeated builds from the same tree and filesystem metadata can therefore match byte for byte. Source file mtimes, permissions, ownership and the exporter/runtime still affect the archive, so this does not guarantee identical output across different checkouts or systems.

## Core releases

`build_release_package.py` creates a repeatable TAR.GZ from a staged core tree and writes an inventory and checksum list. `build_release_manifest.py` generates unsigned core metadata using the archive's SHA-256, the Extended version, the upstream release and exact baseline commit, and the intended HTTPS URL. See the [offline release workflow](../../cms/docs/extended/release-process.md#offline-prototype) for commands and key handling.

`check_release_staging.py` reports the staged tree and flags common accidental inclusions. `verify_release.py` checks the signed manifest, archive digest, and packaged files against the inventory using a pinned core public key.


## Verify Composr installer formats

After building a trusted local bundle with `build_composr_installers.py`, run:

```sh
python3 hub/publisher/verify_composr_packages.py --package-dir /path/to/bundle --version "$version" --php /path/to/php
python3 hub/tests/test_composr_packages.py
```

The verifier checks the four archive payloads against each other, quick installer index offsets and stock installer bytes, regenerated integrity CRCs, enforcement checksums, version stamp, excluded paths and SHA256SUMS. It executes the generated quick-index PHP declaration; use only reviewed local builds. A successful result establishes archive consistency, not installation, upgrade or CMS workflow acceptance. The regression tests build small real packages and reject digest corruption, rehashed payload changes and excluded members. The builder/test runner uses `php` on PATH.

## Reviewed PHP 8.2–8.5 addon catalogue

The Core installer builder also regenerates `imports/addons/newsletter.tar`
from the reviewed Core Newsletter registry and source (#266). Its 57 payloads
include the two declared custom-directory guard defaults. The generated archive
is included in all four Core formats, the integrity inventory and the generated
Core ownership list. A retained archive from an older installation is never used
as build input. This refreshes an installable archive; it does not install the
Newsletter addon or update its database. Before an installed addon refresh,
back up existing files and preserve any customized guard files explicitly.
Archive generation/consistency tests do not accept CSV import or mail workflows.

The release workflow must pin a Hub commit containing this builder change.
Updating the audit branch alone does not activate the previously pinned builder
or publish a Core/Hub release.

`hub/manifests/reviewed-addons.json` is the explicit selection for the addon
GitHub workflow. Leaving `addon_ids` blank builds all 52 reviewed entries.
An optional subset must come from that selection; excluded or unreviewed IDs
are rejected before export. PHP compatibility evidence and known provider,
security and tooling limits stay attached to the selection and build record.

The TAR payloads remain sourced from the pinned Core commit. Do not duplicate
the addon source tree or commit generated TARs into Hub. The workflow builds
TARs, checks identities and metadata, and generates `catalogue-source.json`,
`catalogue.json`, `build-info.json` and checksums. Download URLs point to that
Hub release's immutable assets.

`catalogue.json` is an **unsigned candidate**, not an automatically trusted
catalogue. Use the existing offline Ed25519 publisher to sign the exact final
bytes, verify the archive URLs/hashes, and retain the established source
identity and trust review before publishing/approving signed metadata. Signing
keys stay outside git and GitHub workflow logs. Draft release creation does
not change the live site, its trusted sources, or its approval/high-water state.

Run locally:

```sh
python3 hub/publisher/build_reviewed_addons.py --core /path/to/core \
  --output /path/to/new-packages --tag addons-2026.11.1-alpha.26
python3 hub/tests/test_reviewed_addons.py
```

## Current maintained catalogue

The canonical `extended-hub` catalogue and both test-site pilots contain104 reviewed addons /4,772 source-matching payloads from [addons-2026.12.1-alpha.101](https://github.com/jlverhagen/composrcms-v10-extended-hub/releases/tag/addons-2026.12.1-alpha.101). The canonical pair uses the existing publisher key and renews automatically through the VPS signed snapshot and independently verified GitHub workflow. See [renewal and verification](canonical-catalogue-renewal.md). All13 owner exclusions remain absent; installed addon/provider acceptance is separate.

The following alpha.26 and selection-queue notes are historical checkpoints, superseded by the104-entry publication. Immutable alpha.26 release assets remain unchanged.

## Published alpha.26 catalogue

The 25 reviewed TARs are available in [addons-2026.11.1-alpha.26](https://github.com/jlverhagen/composrcms-v10-extended-hub/releases/tag/addons-2026.11.1-alpha.26). The exact release catalogue bytes are now signed offline:

- [Historical25-entry catalogue](https://github.com/jlverhagen/composrcms-v10-extended-hub/blob/c1831d5e6f5c8bbd7a3815c6707855294bd0abaa/hub/manifests/addons.json)
- [Historical detached signature](https://github.com/jlverhagen/composrcms-v10-extended-hub/blob/c1831d5e6f5c8bbd7a3815c6707855294bd0abaa/hub/manifests/addons.sig.json)
- [Public key metadata](../manifests/catalogue-public-key.json)
- [Download and PHP verification evidence](../manifests/alpha26-publication-verification.json)

The existing publisher key was reused without publishing private material. A public key served beside its signature does not establish trust; review the key through an independent trusted channel before approving a new source. This publication does not change the live site's sources, trust store or approval/high-water state. The registry remains a prototype.

This historical signed catalogue had expiry2026-12-06T03:20:12Z; it was superseded before expiry by the renewed102-entry canonical feed. The historical release assets remain immutable. Provider, security and tooling limitations remain in reviewed-addons.json. PHP compatibility coverage does not establish full provider interoperability or a full security audit.


Activity Feed was added to the next-build selection after PHP 8.2–8.5 testing
and the updater cursor security correction in Core `2fb0842cd26e23eda918e4ef230ded89fd451cc9`.
The selection's minimum reviewed Core ancestry now requires that correction.
The published alpha.26 release and its signed 25-entry catalogue remain immutable;
this selection update queues entry 26 for the next consolidated build and signing pass.

The unchanged `ad_success` administrator utility also passed PHP 8.2–8.5 and is queued as entry 27; see the current Core reconciliation. No new release is implied by this selection update.

`addon_publish` is queued as entry 28 after bounded isolated PHP 8.2–8.5 execution and three source fixes in Core `3816a87a91fbae6fd7cc07599fd3abdd3f740861` (#104). The minimum Core ancestry requires those corrections. No unrestricted live publishing or master-password action was performed. The published 25-entry alpha.26 catalogue is unchanged.

`alternate_emoticons` is queued as entry 29 with unchanged source after its PHP 8.2–8.5 hook and native image checks (#105). Native libpng interlace warnings are retained in the evidence; live theme replacement/rendering was not exercised.

`amazon_affiliate_sales` is queued as entry 30 after installed CMS/Tempcode checks on native CLI PHP 8.2–8.5 and PHP 8.2 FPM (#106). Source is unchanged. The external Amazon widget was not loaded; provider availability is unverified. No new release is implied by this update.

`analysr` is queued as entry 31 after PHP 8.2–8.5 cache/fallback/Tempcode checks (#107). Minimum Core ancestry now requires `fe1d043f820a04a3b9fba44647cd3c1e8fa8b728`, containing the verified cache validation correction. External Alexa availability remains unverified; published alpha.26 assets are unchanged.

`antispam_question` is queued as entry 32 after unchanged-source PHP 8.2–8.5 adapter/native CMS SQL checks and installed PHP8.2 FPM checks (#109). It is a site-customized example; no live join/probation policy claim. See the pinned Core reconciliation. Published alpha.26 assets and signed25 catalogue remain unchanged.

`bankr` is queued as entry33 after strict isolated PHP8.2–8.5 regression checks and package validation (#110). Minimum Core ancestry requires `00ae4a23515582bdee0f6d9c12446d7a4cfaece4`, with positive-amount validation (#111). No installed/FPM or live points acceptance is claimed; see the pinned evidence. Alpha.26 remains immutable.

`banner_click_points` is queued as unchanged entry34 after direct-source isolated PHP8.2–8.5 checks (#112). No real banner requests, point transfers, installation or FPM workflow claim. See pinned Core evidence; published alpha.26 assets remain unchanged.

`bantr` is queued as corrected entry35 after direct-source isolated PHP8.2–8.5 checks (#113). Minimum Core ancestry requires `772b121170ea14508a916011bdaa6f4df523bf84` for empty-file/first-post guards. No actual private messages, notifications, point transfers, installation or FPM workflow claim. Published alpha.26 remains unchanged.

`booking` is queued as unchanged demo entry36 after bounded isolated PHP8.2–8.5 helpers, all19 PHP payload syntax checks and43-file package verification (#114). It remains incomplete; this is no production-readiness or installed/FPM/reservation/payment acceptance claim. Published alpha.26 assets remain unchanged.

`browser_bookmarks` is queued as unchanged entry37 after ten direct-source export scenarios per PHP8.2–8.5 runtime, all three PHP payload syntax checks and package verification (#115). Sitemap/URL/Tempcode adapters; no installed CMS/FPM/attachment-header, real authorization or browser-import acceptance. Published alpha.26 remains unchanged.

`browser_detect` is queued as corrected entry38 after native parser and adapted miniblock PHP8.2–8.5 checks (#117). Minimum Core ancestry requires `55aa36da9961c2c97a934a1e6a3bb5ff9701f10f` for missing-version fallbacks. No installed CMS/FPM or modern recognition/advice accuracy claim. HTML summary follow-up #116 remains separate; published alpha.26 unchanged.

`buildr` is queued as unchanged entry39 after bounded direct-source helper/action/module/hook and native GD map checks on PHP8.2–8.5 (#118). All13 PHP payloads lint and113-file packages match source. CMS services are adapters; no installed/FPM/full gameplay/economy/concurrency claim. Published alpha.26 remains unchanged.

`calculatr` is queued as corrected entry40 after direct-source renderer PHP8.2–8.5 checks (#119). Minimum Core ancestry requires `6153e3e1caa89212559a01f4c33e7c21ba6bad5b` for missing/null configuration guard. Generated JavaScript inspected as text only; no installed CMS/FPM/browser-arithmetic acceptance. Output-encoding follow-up #120 remains separate; alpha.26 assets unchanged.

`calendar_from_6am` is queued as unchanged entry41 after real CMS Tempcode CLI PHP8.2–8.5 checks (#121):108 synthetic template cases, boundary/overnight/span/reset/escaping paths, and five-payload packages. Calendar dependency is absent; no override installation, events, installed/FPM/page workflow claim. Published alpha.26 remains unchanged.

`challengr` is queued as unchanged entry42 after360 isolated transformed-module cases and48 actual CMS Tempcode fixtures across PHP8.2–8.5 (#122). Five-payload packages match source. In-memory scoring/points/notifications; stock template include expanded in memory. No installed/FPM/real balance/scoring/concurrency or economy-policy claim. Published alpha.26 unchanged.

`charity_banners` is queued as unchanged entry43 after isolated install/block, native GIF and actual CMS Tempcode PHP8.2–8.5 checks (#124). Known GNU image path case mismatch remains outside PHP scope; height output follow-up #123 is separate. No installed/FPM/live banner/cache/provider claim. Published alpha.26 remains unchanged.

`classified_ads` is queued as corrected incomplete-demo entry44 (#125). Minimum Core ancestry requires `7593b66b1ecb0609d9a6712ebccd124ea931dbe7` for advert dedup id correction. Bounded PHP8.2–8.5 helper/guard and limited native template smoke checks pass; no installed/FPM/payment/provider security, populated template or production-readiness claim. Published alpha.26 unchanged.

`columns` is queued as unchanged entry45 after68 direct-source startup/registry assertions across PHP8.2–8.5,12 syntax checks and four4-payload packages (#126). Named asset-registration adapters; no installed CMS/FPM/real asset queue/browser layout acceptance. Published alpha.26 unchanged.

`comcode_flip_tag` is queued as unchanged entry46 (#127):140 direct-source hook/registry assertions and48 native CMS Tempcode cases across PHP8.2–8.5,16 syntax checks and five-payload packages. No installed/FPM/browser animation or full parser acceptance. Registry's existing third-party license caveat remains unresolved. Published alpha.26 unchanged.

`comcode_html_whitelist` is queued as unchanged entry47 (#128):424 isolated assertions and48 native CMS filter cases/168 assertions PHP8.2–8.5,32 syntax checks including full transformed modules and six-payload package checks. Named in-memory whitelist adapter; live whitelist/privileges unchanged. No full-parser/installed/FPM/browser/security certification. Published alpha.26 unchanged.

`composr_release_build` is excluded by the Extended scope decision in Core #130. The current GitHub/Hub release pipeline replaces its legacy installed-tree/compo.sr publication process. Addon export rejects its ID; installer builder/verifier reject its eight legacy PHP payloads. Historical source and shared installer SQL/templates/build readme/execute_temp bundle are retained. The reviewed selection stays at47. An optional read-only Extended release dashboard is specified in #130; a replacement build engine is not required. Existing alpha.26 assets remain immutable.

Addon TAR/download/preflight allowance is200MiB, user-authorized after offline boundary and32MiB-memory preflight/stock-preview checks on PHP8.2–8.5 (#134). Aggregate extracted-content cap remains200MiB, entry cap10,000, addon metadata64KiB and catalogue document2MiB. Package SHA256 hashing streams. HTTP30-second timeout is unchanged; adequate bandwidth/disk is still required. Existing alpha.26 clients retain50MiB cap until upgraded.

`composr_tutorials` is queued as unchanged entry48 after bounded PHP8.2–8.5 checks (#132). Its97,283,584-byte TAR now fits the reviewed200MiB policy; minimum Core ancestry requires `7c33fcce8804219837ebf56f9567950148883e4f`. Original Hub #37 blocker is resolved only after full candidate verification, with no archive splitting or immutable alpha.26 replacement. Content/installed/FPM/full documentation workflow limits and source follow-up #133 remain.

`content_oop_api` is queued as unchanged entry49 (#136).220 isolated library checks plus20 native CMS database-object checks/four temporary-table workflows across PHP8.2–8.5,16 syntax checks/four two-payload packages pass. No addon installation/FPM/full catalogue SQL/translation/consumer/security acceptance. PHP developer library, not REST endpoint; alpha.26 unchanged.

`crosswordr` is queued as corrected entry50 (#137). Minimum Core ancestry requires `a6e174197091cb75cbbd7ae6dbd953ad0764abd7` for generator/grid/reference guards.140 isolated assertions/56 cases on PHP8.2–8.5,32 syntax checks and four11-payload packages pass. No installed CMS/FPM/browser/full puzzle-quality acceptance. Unused legacy client remains incomplete (#138); retained, not excluded. Alpha.26 unchanged.

`custom_ratings` is queued as unchanged demo configuration entry51 (#139). Core minimum ancestry requires `5497a5db5b867923ef9fc8eab7d935c0ed216216` for shared ratings null-template cache-key normalization on PHP8.5.460 isolated assertions plus72 native CMS template cases/172 assertions across PHP8.2–8.5 pass;20 syntax checks/four two-payload packages. Existing loader-order configuration reset #140 remains; no actual override installation/FPM/submission/review-write or production-readiness claim. Alpha.26 unchanged.

`data_mappr` is queued as unchanged entry52 (#142):464 isolated assertions/60 block cases plus88 actual CMS Tempcode cases/328 assertions PHP8.2–8.5,32 syntax checks and four10-payload packages pass. Named catalogue/database/field adapters; no installed/FPM/browser/Google provider/real CRUD/privacy-policy acceptance. Source-only query grouping/privacy follow-up #141 remains, no live exposure established. Existing legacy external scripts retained/unrequested; alpha.26 unchanged.


## Git status, 2026-12-01

Owner-authorized Core #155 excludes the legacy `git_status` addon from maintained export and all six addon-specific installer payloads. It has no hardcoded GitHub/GitLab/compo.sr target, but assumes a local CMS checkout and origin/same-branch tracking, fails slash/hyphen branch names, and combines web shell commands with delete/revert/export operations requiring a redesign. Optional read-only Extended-aware Git viewer requirements are in #155. Historical source and installed sites remain untouched; reviewed selection stays at60. No PHP compatibility pass or live Git operation is claimed.


Owner-authorized Core #192 excludes `performance_compile` (2026-12-02): its override compiler explicitly supports Hip Hop PHP compilation. Both addon-specific payloads are rejected by addon export, reviewed selection, installer building/verification and staged release packaging. Skip compatibility testing. Historical source and existing installations/data remain unchanged; no alpha.26 replacement. Reviewed selection stays79.

Owner-authorized Core #214 excludes `stress_test` (2026-12-03): the explicitly unmaintained bulk loader has native range/missing-field failures, partial mutations and schema/value assumptions. Block both addon payloads from export, reviewed selection, installers and staged releases. Historical source and existing installations/data remain; no alpha.26 replacement. Reviewed selection stays90. A future disposable-instance generator requires separate work.

Owner-authorized Core #219 excludes `transcoder` (2026-12-03). Legacy queue input loss, broken callbacks and unverified receiver/job authentication require replacement. Block the complete transcoder/ server directory, standalone CMS callback and addon registry from maintained exports, selection, installers, staging and release verification. Retain historical source and existing installations/data. No alpha.26 replacement. Reviewed selection stays92.

Owner-authorized Core #220 excludes `transifex` (2026-12-03), pending a supported APIv3/tx CLI replacement. Block all six legacy integration payloads from addon export, reviewed selection, installers, staging/release packaging and verification. Existing translations, language addons, installations/data and historical source are preserved. No alpha.26 asset replacement. Reviewed selection stays92.
