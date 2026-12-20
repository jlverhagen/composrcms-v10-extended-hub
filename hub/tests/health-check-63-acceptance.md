# Health Check distribution candidate | 2026-12-19

[Core #63](https://github.com/jlverhagen/composrcms-v10-extended/issues/63) · [Core source](https://github.com/jlverhagen/composrcms-v10-extended/commit/650d31f18397c4d477f97fc17d6fa5f8c0bad6c8) · [Hub build inputs](https://github.com/jlverhagen/composrcms-v10-extended-hub/commit/689ca695569a825235976b83004f8584acf6d5d4)

## Release scope

The candidate uses the reviewed 101-addon selection. The private label addons-2026.12.1-alpha.139 is provisional. No release tag, production signature or shared installation was created. Health Check still reports version 10. Its candidate health_check-10.x.tar SHA-256 is `1072cb7ad62d6d06de0bf87c8c2655a15083e4e631c3a8fa2a141d0ac7f3de17`.

The alpha.138 canonical catalogue signature verified with the Hub public key. The downloaded prior Health Check archive matched `8b635d59a57f16bffeec0e2fadf4e2692cf3bdf1ed4daf76b372f5421fd0a4af`. A clean rebuild of the prior pin reproduced all 101 signed digests. Use fresh checkouts with umask 022. The first restricted checkout used 0600 source files, which changed tar modes even when the build itself ran with umask 022. Acceptance was repeated with the runner-equivalent archives.

All archive hashes change with the new source timestamp. Comparing regular member paths and bytes against the reproduced baseline found three affected archives.

- Health Check changes only sources_custom/hooks/systems/health_checks/integrity.php. Only confirmed MyISAM tables qualify for automatic repair. The hook checks the actual final repair result.
- OpenID and Facebook Support both carry the same themes/default/templates_custom/LOGIN_SCREEN.tpl change from [62444fc0e](https://github.com/jlverhagen/composrcms-v10-extended/commit/62444fc0e). It makes Facebook settings optional. Review both packages together before publication. External provider login was outside these tests.

## Private verification

Each PHP runtime from 8.2 to 8.5 built the same 101 archive hashes. All 404 archive checks passed. Each candidate catalogue was signed and verified in memory with an ephemeral test key. No production credentials were used. The Hub reviewed-addon and signing suites passed six tests each. The Hub Health Check audit passed in both offline and package modes on each runtime, with 348 engine checks, 65 focused checks, 72 payloads and 101 release archives per version.

The first CGI harness omitted the Core file base and stopped during bootstrap. After correcting it, both the preliminary runs and the final runner-mode matrix passed. The final matrix used separate copies of the published alpha.41 MyISAM installation, private MariaDB sockets and network-isolated PHP CGI. Each PHP version ran three fresh requests and five upgrade requests.

| PHP | Fresh | From signed alpha.138 | Requests |
| --- | --- | --- | --- |
| 8.2 | Pass | Pass | 8 |
| 8.3 | Pass | Pass | 8 |
| 8.4 | Pass | Pass | 8 |
| 8.5 | Pass | Pass | 8 |

Native install_addon loaded the specific local archive. The upgrade ran in place without uninstalling the old addon. Follow-up and repeat requests checked 72 registered file hashes, 22 categories, the integrity hook and an empty cron selection. Upgrades preserved stored hc_ options including a page speed threshold set to 37. All eight final database instances shut down cleanly. No PHP diagnostics appeared in the final run logs. No scheduler, live repair, external provider or shared-site installation was exercised.

## Before rollout

Confirm approval for the full three-archive payload scope. After production signing, verify the canonical and pilot catalogues and downloaded assets, then check same-version update discovery separately. The private install tests did not exercise a remote refresh or automatic update offer. Keep unattended repair disabled on mixed or InnoDB installations until the verified addon is deployed.
