"""Owner-excluded legacy Twitter feed paths must not reach staged release packages."""
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'publisher'))
from check_release_staging import check_staging
from build_release_package import build_package
from verify_composr_packages import validate_names
from build_composr_installers import build
from unittest.mock import patch

PATHS = ('sources_custom/hooks/systems/addon_registry/twitter_feed_integration_block.php', 'lang_custom/EN/twitter_feed.ini', 'sources_custom/blocks/twitter_feed.php', 'themes/default/templates_custom/BLOCK_TWITTER_FEED.tpl', 'themes/default/templates_custom/BLOCK_TWITTER_FEED_TWEET.tpl', 'themes/default/images_custom/twitter_feed/bird_black_16.png', 'themes/default/images_custom/twitter_feed/bird_black_32.png', 'themes/default/images_custom/twitter_feed/bird_black_48.png', 'themes/default/images_custom/twitter_feed/bird_blue_16.png', 'themes/default/images_custom/twitter_feed/bird_blue_32.png', 'themes/default/images_custom/twitter_feed/bird_blue_48.png', 'themes/default/images_custom/twitter_feed/bird_gray_16.png', 'themes/default/images_custom/twitter_feed/bird_gray_32.png', 'themes/default/images_custom/twitter_feed/bird_gray_48.png', 'themes/default/images_custom/twitter_feed/favorite.png', 'themes/default/images_custom/twitter_feed/favorite_hover.png', 'themes/default/images_custom/twitter_feed/favorite_on.png', 'themes/default/images_custom/twitter_feed/twitter_feed_icon.png', 'themes/default/images_custom/twitter_feed/index.html', 'themes/default/images_custom/twitter_feed/reply.png', 'themes/default/images_custom/twitter_feed/reply_hover.png', 'themes/default/images_custom/twitter_feed/retweet.png', 'themes/default/images_custom/twitter_feed/retweet_hover.png', 'themes/default/images_custom/twitter_feed/retweet_on.png', 'sources_custom/hooks/systems/config/twitterfeed_update_time.php', 'sources_custom/hooks/systems/config/twitterfeed_use_twitter_support_config.php', 'themes/default/images_custom/twitter_feed/future-icon.png')

class TwitterFeedScopeTests(unittest.TestCase):
    def test_all_payloads_rejected_from_staging_packages_and_installers(self):
        for name in PATHS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                entries = {entry['path']: entry for entry in check_staging(source)}
                self.assertIn('excluded twitter_feed_integration_block addon payload', entries[name]['findings'])
                with self.assertRaisesRegex(ValueError, 'Excluded twitter_feed_integration_block addon payload'):
                    build_package(source, root / 'package', '2026.12.1-alpha.1')
                self.assertFalse((root / 'package').exists())
                with self.assertRaisesRegex(ValueError, 'Excluded release member'):
                    validate_names([name])

    def test_injected_installer_inventory_rejected_before_file_reads(self):
        for name in PATHS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'source'
                source.mkdir()
                with patch('build_composr_installers.inventory', return_value=[name]):
                    with self.assertRaisesRegex(ValueError, 'Excluded twitter_feed_integration_block addon payload'):
                        build(source, root / 'output', '2026.12.1-alpha.1')
                self.assertFalse((root / 'output').exists())

    def test_unrelated_source_still_packages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            source.mkdir()
            (source / 'index.html').write_text('fixture')
            self.assertFalse(any(e['findings'] for e in check_staging(source)))
            self.assertTrue(build_package(source, root / 'package', '2026.12.1-alpha.1').is_file())

    def test_shared_twitter_support_payloads_remain_allowed(self):
        from addon_maintenance_policy import is_excluded_twitter_feed_payload
        for name in ('sources_custom/twitter.php', 'sources_custom/hooks/systems/addon_registry/twitter_support.php'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                self.assertFalse(is_excluded_twitter_feed_payload(name))
                root = Path(directory)
                source = root / 'source'
                path = source / name
                path.parent.mkdir(parents=True)
                path.write_text('fixture')
                self.assertFalse(any(e['findings'] for e in check_staging(source)))
                self.assertTrue(build_package(source, root / 'package', '2026.12.1-alpha.1').is_file())
