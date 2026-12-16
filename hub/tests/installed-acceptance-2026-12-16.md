# Consolidated Hub candidate installed acceptance, 2026-12-16

[Core source](https://github.com/jlverhagen/composrcms-v10-extended/commit/2a9189a2380a68b1378fd0ee455f18b886b5205f) and [Hub build inputs](https://github.com/jlverhagen/composrcms-v10-extended-hub/commit/8068e2053be77eb766e91e6449a385eb67acffb7). These results cover locally built unsigned packages. The local alpha.112 label was provisional. The publishing workflow assigns the release number.

## Build and installation

Each of PHP 8.2.36, 8.3.37, 8.4.28 and 8.5.13 built and read 101 archives containing 4,690 payload files. The native W16 reader used a local expected-count adjustment from 4,689 for the additional CSV directory protection file. The four fixed-time builds shared SHA256SUMS digest `f8b593bf4727ade919067f1408f4319a439e5888c51a26a3541d02c2fec1a089`. This comparison covers one source checkout. The banner correction left the other 100 candidate archives byte-identical.

Tests used fresh private Core alpha.32 baselines with isolated networking and private database sockets. The alpha.33 shared site stayed closed and unchanged. Each runtime ran eight native installs plus first and repeat checks, then two three-step banner upgrade sequences from a locally built prior v2 package. All 96 fresh-install requests and 24 upgrade requests passed. The final check matched 66 installed files per runtime against the candidate TARs. The corrected banner package was installed afresh and the other seven were checked against the rebuilt archives.

All 12 targeted Pointstore, Shoutr and NuSearch script runs passed. Catalogue and package identity checks passed on all four runtimes. The final batch check found no remaining PID files, sockets or nonempty PHP logs in the 47 retained test directories, including preliminary runs.

## Results by Core issue

- [#80](https://github.com/jlverhagen/composrcms-v10-extended/issues/80) Top Posters passed the installed member and post eligibility checks, including members without posts, guest and private content, and the one-result limit. The shared fixture retest and cleanup remain separate.
- [#81](https://github.com/jlverhagen/composrcms-v10-extended/issues/81) Related Members passed 204 additional requests across four runtimes, covering setup, profile changes, privacy, friendships, group membership, cache refresh and the AJAX snippet. Shared fixtures were untouched.
- [#84](https://github.com/jlverhagen/composrcms-v10-extended/issues/84) User Simple CSV Sync passed nine requests per runtime through the installed endpoint. Disabled, guest and unchecked submissions returned 401. The super-admin form returned 200. A separate session and a replay returned 409. The confirmed POST returned 200 with two deliberately skipped rows. Input and configuration were restored. Account creation and interactive browser testing remain outside this run.
- [#151](https://github.com/jlverhagen/composrcms-v10-extended/issues/151) External Database Login declined null and empty credentials and the tested cookie path. Live provider identity matching and the password bridge remain unverified.
- [#184](https://github.com/jlverhagen/composrcms-v10-extended/issues/184) NuSearch loaded the engine and exercised the empty-query fallback. Indexing stayed paused. Permissions and the full indexing lifecycle remain open.
- [#193](https://github.com/jlverhagen/composrcms-v10-extended/issues/193) Pointstore to eCommerce passed product discovery and six non-completion statuses across both callbacks. No payment or grant was made. Successful fulfillment and duplicate delivery still need end-to-end checks.
- [#204](https://github.com/jlverhagen/composrcms-v10-extended/issues/204) Shoutr rendered the block and returned polling results for limits 0, 1 and 5 in a seeded non-IM room. Browser animation and live multi-client chat remain open.
- [#123](https://github.com/jlverhagen/composrcms-v10-extended/issues/123) Charity Banners passed valid and invalid height cases in the installed block. All 17 seeded image paths resolved.
- [#262](https://github.com/jlverhagen/composrcms-v10-extended/issues/262) The first native upgrade copied the new code but left block metadata at v2. Core 2a9189a2 enables the required block upgrade. All four stock upgrades corrected only the GNU.gif reference. Four customized upgrades preserved the edited title and disabled state. All eight retained 17 rows.

## Release checks still due

Verify the signed catalogue and published TARs against the pinned source, then repeat installed checks on private alpha.33 copies using published packages. Keep site-specific data and customizations intact during upgrade checks. No shared addon changes, external provider requests, payments or index rebuilds were part of this run.
