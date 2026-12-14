# Maintained publication scope

Approved by the project owner on 2026-11-20; see core audit issue #36.

The retained `composr_homesite_support_credits` registry and its MantisBT tracker dependencies are outside maintained addon publication. `build_addon_tars.php` omits this ID during automatic enumeration and rejects any explicit request containing it before loading source modules or creating partial outputs. Other addon selection remains unchanged.

Source retention is not a compatibility claim. GitHub source archives can still contain the tracker tree; this change does not remove existing installations, database records or previously published artifacts. Validate final release/catalogue inventories separately before publication. The mirror will not use tracker/support-credits; eventual source removal is a separate cleanup task.

Run `PHP_BINARY=/path/to/php python3 hub/tests/test_addon_maintenance_policy.py` to check selection. The four tests use inert registry/archive adapters to prove exclusion and normal selection; they do not validate real TAR payloads or catalogue synchronization. They passed using PHP 8.2.35, 8.3.36, 8.4.27 and 8.5.12 on techie75. The builder also passed lint on each.


## Spreadsheet support, 2026-11-26

The owner excluded `excel_support` from Extended releases until it is rewritten and reviewed (core issue #72). The offline addon builder skips it during enumeration and rejects explicit or mixed requests. Installer construction and verification reject its known core payload paths; staged source-release preflight and packaging also reject those paths. The source repository and GitHub-generated source snapshots retain upstream reference code. Existing installations, data and historical releases are not deleted. Catalogue creation accepts arbitrary locally provided third-party packages, so the publisher must also check that an Extended catalogue does not list the excluded addon before signing or publishing. This is a publication policy, not a restriction on other addon sources.

The policy tests cover automatic and explicit selection, mixed requests, and unrelated addon selection. A reviewed local run also built the 20 remaining historical candidate addon TARs without the spreadsheet payload. Final signed catalogue, published artifacts and web lifecycle acceptance require separate verification.

## Nested CSV profile fields, 2026-11-26

The owner excluded `nested_cpf_csv_lists` from Extended releases pending a rewrite (core issue #74). Offline and site-side addon builders omit it. Installer building, package verification, release staging, and source-release packaging reject its four addon-specific payload paths. The shared `custom_globals.js` is not excluded. Upstream reference source, existing installations, historical packages, and third-party addon sources are unchanged. Before publishing, separately verify the signed catalogue and final release inventory.


## Git status, 2026-12-01

Owner-authorized Core #155 excludes the legacy `git_status` addon from maintained export and all six addon-specific installer payloads. It has no hardcoded GitHub/GitLab/compo.sr target, but assumes a local CMS checkout and origin/same-branch tracking, fails slash/hyphen branch names, and combines web shell commands with delete/revert/export operations requiring a redesign. Optional read-only Extended-aware Git viewer requirements are in #155. Historical source and installed sites remain untouched; reviewed selection stays at60. No PHP compatibility pass or live Git operation is claimed.


Owner-authorized Core #192 excludes `performance_compile` (2026-12-02): its override compiler explicitly supports Hip Hop PHP compilation. Both addon-specific payloads are rejected by addon export, reviewed selection, installer building/verification and staged release packaging. Skip compatibility testing. Historical source and existing installations/data remain unchanged; no alpha.26 replacement. Reviewed selection stays79.

Owner-authorized Core #214 excludes `stress_test` (2026-12-03): the explicitly unmaintained bulk loader has native range/missing-field failures, partial mutations and schema/value assumptions. Block both addon payloads from export, reviewed selection, installers and staged releases. Historical source and existing installations/data remain; no alpha.26 replacement. Reviewed selection stays90. A future disposable-instance generator requires separate work.

Owner-authorized Core #219 excludes `transcoder` (2026-12-03). Legacy queue input loss, broken callbacks and unverified receiver/job authentication require replacement. Block the complete transcoder/ server directory, standalone CMS callback and addon registry from maintained exports, selection, installers, staging and release verification. Retain historical source and existing installations/data. No alpha.26 replacement. Reviewed selection stays92.

Owner-authorized Core #220 excludes `transifex` (2026-12-03), pending a supported APIv3/tx CLI replacement. Block all six legacy integration payloads from addon export, reviewed selection, installers, staging/release packaging and verification. Existing translations, language addons, installations/data and historical source are preserved. No alpha.26 asset replacement. Reviewed selection stays92.

## Legacy Addon Publishing Tools, 2026-12-14

The owner excluded `addon_publish` from future Extended catalogues (Core #104 and #36). Retain the six source files. The legacy tool exports TARs and manages local CMS Downloads entries. Extended already uses reviewed GitHub packages and signed catalogue synchronization. Do not redirect the legacy scripts to the test site.

The audit selection contains 103 addons, 14 exclusions and one separate deferral (#129). Against pinned Core c903de81 the offline PHP 8.5 build produced 103 TARs with 4,766 payloads matching source. The PHP builder skips the registry during enumeration and rejects explicit and mixed requests. The reviewed builder rejects attempts to put it back into the selection. Five policy tests passed per runtime on PHP 8.2–8.5. Six selection, seven pilot and seven canonical tests passed separately.

Keep published alpha.108 and its signatures intact. Promote the selection with the next consolidated publication, then verify both pilots and canonical membership before reporting the removal as live. Existing installs, third-party feeds and historical packages remain untouched.

## Cloudinary, 2026-12-14

The owner requested removal if the service could not be verified without an account. Even in test mode the addon needs a configured cloud name, API key and API secret. The actual transfer requires a provider response. Exclude cloudinary from the next maintained catalogue and both addon builders. Retain the historical source, packages and existing site data. The private disabled-hook check is not service acceptance.

The next selection contains 102 addons, 4,752 payloads, 15 exclusions and one deferral. The full PHP 8.5 offline build matched the corrected Core payloads. Better Mail is included with the two [installed SMTP fixes](https://github.com/jlverhagen/composrcms-v10-extended/blob/81753f0441e6b0869c183c0bf0f66a0f7fcac5f1/docs/extended/php-w15-better-mail-cloudinary-2026-12-14.md). The five builder policy checks passed per version on PHP 8.2–8.5. Verify the new selection on both pilots and canonical feed after consolidated publication. Published alpha.108 remains unchanged.

## Legacy compo.sr Homesite, 2026-12-14

The owner excluded composr_homesite from future catalogues. Retain source and existing installations. GitHub and Extended Hub already cover release distribution. Legacy compo.sr hosting, download, sponsor and error services are outside the maintained catalogue. Tutorials recommends Homesite but does not require it. Two optional Testing Platform suites expect the old environment. See [Core evidence](https://github.com/jlverhagen/composrcms-v10-extended/blob/52dff5acfe1a51a9cd29108b2d53477c58c6600e/docs/extended/php-w15-homesite-articles-2026-12-14.md).

The next selection contains 101 addons and 4,689 source-matching payload files, with 16 exclusions and one deferral. The PHP builder skips Homesite during enumeration and rejects explicit and mixed requests. The reviewed builder rejects reintroduction. Five builder policy checks passed per PHP version. Retain signed alpha.108 until the next consolidated publication and verify both pilots and the canonical feed afterwards.
