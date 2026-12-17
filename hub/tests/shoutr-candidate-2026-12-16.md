# Shoutr package candidate, December 16, 2026

[Core revision and full-page results](https://github.com/jlverhagen/composrcms-v10-extended/blob/638698c76a8efe2764777db632c9513f4fd58ae9/docs/extended/shoutr-full-page-2026-12-16.md) for Core #204. The reviewed list stays at 101 addons. The only non-documentation changes since the prior pin are five Shoutr payloads. The historical audit also expects the earlier shake.js change.

The private Hub runner used the revised PHP fixture and candidate files over the existing checkout. It passed PHP 8.2.36, 8.3.37, 8.4.28 and 8.5.13, including historical comparison, the bounded negative-limit test and seven-file archive readback. Each version passed 145 current cases and 2,407 assertions.

After pushing Core, all seven file blob IDs and the probe matched the pinned GitHub revision. A second build used the revision timestamp 1797475388 and the unchanged Hub publisher. All four local unsigned archives contained exactly the expected seven payloads plus addon metadata. Each payload matched its input byte for byte. The common SHA-256 of shoutr-10.x.tar was `1dead7535f5b448cfe1e33d685dccd3d9421b803807d974050e414b6a92a9e4c`.

## Integrated catalogue and Chrome replay

Checked out Core 638698c76a8efe2764777db632c9513f4fd58ae9 and Hub 9393ee961fdcf51a5a896838510bc093888fc681 into private test directories. Used the Core commit time for the source files and catalogue timestamp. The tag addons-2026.12.1-alpha.113 was a local placeholder. No release or signature was created.

Each PHP version built 101 reviewed packages and verified the 4,690 payload files byte for byte. All four sets produced SHA256SUMS digest `9ed5883e35dcc555a9a82de5440006c41e61308440af0d56344e28c2797388a2`. The independent Hub Shoutr audit passed again on each checkout runtime and its TAR matched the catalogue package in each case.

Chrome loaded the private PHP 8.2 CMS page through a temporary loopback adapter. The adapter served the rendered index.php HTML, CMS JavaScript and native site/messages.php responses with local URLs. Two synthetic administrator sessions were used. The sender submitted through FastCGI using the page's hidden fields and the receiving browser ran the CMS scripts. A preliminary direct POST without the hidden form fields returned HTTP 500 and did not advance either cursor. Use the generated form for replay.

- The three checkboxes started off. Selecting the first selected both room 1 controls, leaving room 2 off. Reload retained that choice.
- Room 1 received the new text in both status regions. Room 2 stayed blank. Clearing the duplicate control cleared both copies.
- With motion off, room 2 received its own text while both room 1 regions retained their original text. Later empty polls used cursors 14 and 15 with no replay. No Chrome console errors were observed.
- The test tab, private listener and workers were stopped. No shared deployment changed.

The test covered browser receipt, preference persistence and multi-room behavior. It did not measure animation frames, run a screen reader, submit by clicking in Chrome, or exercise the ordinary-member polling endpoint. Verify the next signed package and catalogue before closing Core #204.

## Ordinary-member polling

With the candidate payloads installed in private Core alpha.33 copies, a synthetic ordinary CNS member and a separate synthetic administrator used private FastCGI sockets. No HTTP listener was needed. Database and mail isolation checks ran before the fixture changed site state. Each copy began closed and was restored to closed in a finally block.

The member was confirmed to be neither a guest nor a super-admin and to have access to room 1 only. Requests used the native site/messages.php endpoint with action=new, no_reenter_message=1 and event_id=-1. The initial closed response had no chat rows. On each open private copy, the member read the allowed room, saw no rows for room 2, and received no replay at the latest cursor. A separate administrator submitted a unique plain-text message using the installed Shoutr block. The member received that message exactly once, with a larger ID. A subsequent poll was empty. Room 2 remained empty at cursor zero. After restoration the endpoint returned the original closed response.

| PHP | Allowed history rows | Initial cursor | New cursor | Excluded room rows | Closed state restored |
| --- | ---: | ---: | ---: | ---: | --- |
| 8.2.36 | 11 | 14 | 18 | 0 | Yes |
| 8.3.37 | 9 | 12 | 14 | 0 | Yes |
| 8.4.28 | 9 | 12 | 14 | 0 | Yes |
| 8.5.13 | 9 | 12 | 14 | 0 | Yes |

All workers stopped with no new PHP diagnostics. The shared installation was unchanged. The test used the staged files. Published package replay is tracked separately.

## Final staged catalogue and native installation

Hub revision 9de48a431efd8923d5f9a02c9ae9f86db4623d42 used the same Core pin and local placeholder tag. All four PHP versions rebuilt and verified 101 packages containing 4,690 payloads each. The updated limitation note changed build-info.json and SHA256SUMS only. The common SHA256SUMS digest for these builds was `0dbabc6d964ed7cbcb9b4a8f494f638f9076fe9ac26330fcb927869b9dadac35`. The Shoutr archive matched the earlier seven-file candidate.

The native installer consumed this unsigned Shoutr archive on four separate fresh Core alpha.33 quick installs. PHP 8.2.36, 8.3.37, 8.4.28 and 8.5.13 each passed install, first render and repeat render with limits 0, 1 and 5 and the shoutbox helper. All 28 installed payload comparisons passed after the repeat runs. No workers or nonempty PHP logs remained in these four copies. This does not attest to a public signature.
