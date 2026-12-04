"""Extended release exclusions; retained upstream files are not bundled."""


def is_excluded_spreadsheet_payload(name):
    return (name == 'sources_custom/hooks/systems/addon_registry/excel_support.php'
            or name in {'sources_custom/files2.php', 'sources_custom/files_spout.php'}
            or name == 'sources_custom/spout' or name.startswith('sources_custom/spout/'))


def is_excluded_nested_csv_payload(name):
    return name in {
        'sources_custom/hooks/systems/addon_registry/nested_cpf_csv_lists.php',
        'sources_custom/miniblocks/nested_csv_lists_javascript.php',
        'sources_custom/nested_csv.php',
        'lang_custom/EN/nested_csv.ini',
    }


def is_excluded_legacy_release_payload(name):
    """Retire legacy publisher PHP; shared installer/build-input assets remain usable."""
    return name in {
        'sources_custom/hooks/systems/addon_registry/composr_release_build.php',
        'sources_custom/make_release.php',
        'sources_custom/hooks/systems/page_groupings/make_release.php',
        'adminzone/pages/minimodules_custom/make_release.php',
        'adminzone/pages/minimodules_custom/push_bugfix.php',
        'adminzone/pages/minimodules_custom/plug_guid.php',
        'data_custom/build_rewrite_rules.php',
        'data_custom/build_db_meta_file.php',
    }


def is_excluded_git_status_payload(name):
    """Retain legacy source, exclude the superseded browser Git deployment tool."""
    return name in {
        'sources_custom/hooks/systems/addon_registry/git_status.php',
        'sources_custom/hooks/systems/page_groupings/git_status.php',
        'sources_custom/git_status.php',
        'adminzone/pages/minimodules_custom/admin_git_status.php',
        'themes/default/templates_custom/GIT_STATUS_SCREEN.tpl',
        'themes/default/templates_custom/GIT_STATUS_DIFF_SCREEN.tpl',
    }


def is_excluded_performance_compile_payload(name):
    """Owner-excluded HipHop-era override compiler; keep historical source only."""
    return name in {
        'sources_custom/hooks/systems/addon_registry/performance_compile.php',
        'data_custom/compile_in_includes.php',
    }


def is_excluded_stress_test_payload(name):
    """Owner-excluded unmaintained bulk loader; historical source is retained."""
    return name in {
        'sources_custom/hooks/systems/addon_registry/stress_test.php',
        'data_custom/stress_test_loader.php',
    }


def is_excluded_transcoder_payload(name):
    """Owner-retired legacy server/worker; preserve source and existing data only."""
    return (name == 'transcoder' or name.startswith('transcoder/')
            or name in {'sources_custom/hooks/systems/addon_registry/transcoder.php',
                        'data_custom/receive_transcoded_file.php'})


def is_excluded_transifex_payload(name):
    """Owner-retired APIv2 integration; preserve translations and reference source."""
    return name in {'data_custom/transifex_pull.php', 'site/pages/minimodules_custom/transifex.php', 'data_custom/transifex_push.php', 'themes/default/templates_custom/TRANSIFEX_SCREEN.tpl', 'sources_custom/hooks/systems/addon_registry/transifex.php', 'sources_custom/transifex.php'}


def is_excluded_twitter_feed_payload(name):
    """Owner-retired legacy feed; shared twitter_support remains available."""
    return (name == 'themes/default/images_custom/twitter_feed'
            or name.startswith('themes/default/images_custom/twitter_feed/')
            or name in {'sources_custom/blocks/twitter_feed.php', 'themes/default/templates_custom/BLOCK_TWITTER_FEED.tpl', 'sources_custom/hooks/systems/addon_registry/twitter_feed_integration_block.php', 'lang_custom/EN/twitter_feed.ini', 'sources_custom/hooks/systems/config/twitterfeed_update_time.php', 'themes/default/templates_custom/BLOCK_TWITTER_FEED_TWEET.tpl', 'sources_custom/hooks/systems/config/twitterfeed_use_twitter_support_config.php'})


def is_excluded_user_sync_payload(name):
    """Owner-retired account sync, including active customization; keep local data."""
    return name in {
        'sources_custom/hooks/systems/addon_registry/user_sync.php',
        'sources_custom/hooks/systems/cron/user_sync.php',
        'sources_custom/hooks/systems/upon_query/user_sync.php',
        'sources_custom/user_sync.php',
        'sources_custom/user_sync__customise.php',
        'sources_custom/user_sync__customise.php.example',
    }


def is_excluded_weather_payload(name):
    """Owner-retired Yahoo weather addon; preserve installed cache/configuration."""
    return name in {'themes/default/templates_custom/BLOCK_SIDE_WEATHER.tpl', 'sources_custom/hooks/systems/addon_registry/weather.php', 'lang_custom/EN/weather.ini', 'sources_custom/hooks/systems/notifications/error_occurred_weather.php', 'sources_custom/blocks/side_weather.php'}


def is_excluded_workflows_payload(name):
    """Owner-excluded legacy overrides; retain definitions, approval data and source."""
    return name in {
        'adminzone/pages/modules_custom/admin_unvalidated.php',
        'adminzone/pages/modules_custom/admin_workflow.php',
        'cms/pages/modules_custom/cms_galleries.php',
        'lang_custom/EN/workflows.ini',
        'site/pages/modules_custom/galleries.php',
        'sources_custom/form_templates.php',
        'sources_custom/galleries2.php',
        'sources_custom/hooks/modules/admin_unvalidated/images.php',
        'sources_custom/hooks/modules/admin_unvalidated/videos.php',
        'sources_custom/hooks/systems/addon_registry/workflows.php',
        'sources_custom/hooks/systems/notifications/workflow_step.php',
        'sources_custom/hooks/systems/page_groupings/workflows.php',
        'sources_custom/workflows.php',
        'sources_custom/workflows2.php',
        'themes/default/images_custom/icons/24x24/menu/workflows.png',
        'themes/default/images_custom/icons/48x48/menu/workflows.png',
        'themes/default/templates_custom/FORM_SCREEN_INPUT_VARIOUS_TICKS.tpl',
        'themes/default/templates_custom/WORKFLOW_BOX.tpl',
    }
