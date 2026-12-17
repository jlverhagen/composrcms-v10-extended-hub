# Shoutr package candidate, December 16, 2026

[Core revision and full-page results](https://github.com/jlverhagen/composrcms-v10-extended/blob/638698c76a8efe2764777db632c9513f4fd58ae9/docs/extended/shoutr-full-page-2026-12-16.md) for Core #204. The reviewed list stays at 101 addons. The only non-documentation changes since the prior pin are five Shoutr payloads. The historical audit also expects the earlier shake.js change.

The private Hub runner used the revised PHP fixture and candidate files over the existing checkout. It passed PHP 8.2.36, 8.3.37, 8.4.28 and 8.5.13, including historical comparison, the bounded negative-limit test and seven-file archive readback. Each version passed 145 current cases and 2,407 assertions.

After pushing Core, all seven file blob IDs and the probe matched the pinned GitHub revision. A second build used the revision timestamp 1797475388 and the unchanged Hub publisher. All four local unsigned archives contained exactly the expected seven payloads plus addon metadata. Each payload matched its input byte for byte. The common SHA-256 of shoutr-10.x.tar was `1dead7535f5b448cfe1e33d685dccd3d9421b803807d974050e414b6a92a9e4c`.

This is a single-addon candidate check. Run the full catalogue validation before publication. Verify the signed catalogue and replay the published archive on a private installation before closing #204.
