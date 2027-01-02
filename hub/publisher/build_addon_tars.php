<?php
/**
 * Offline counterpart to the homesite's build_addons minimodule.
 *
 * Usage: php build_addon_tars.php CORE_CHECKOUT OUTPUT_DIRECTORY [ADDON_ID ...]
 * SOURCE_DATE_EPOCH sets all member timestamps (default Core commit time, or 0 without Git metadata).
 * Run against a trusted, clean Composr source checkout. Registry hooks are PHP code.
 */

if (PHP_SAPI !== 'cli') {
    http_response_code(404);
    exit;
}

$source = realpath($argv[1] ?? '');
$output = isset($argv[2]) ? realpath($argv[2]) : false;
if ($argc < 3 || $source === false || !is_file($source . '/sources/addons2.php')
    || $output === false || !is_dir($output) || !is_writable($output)
    || $output === $source || str_starts_with($output, $source . '/')) {
    fwrite(STDERR, "Usage: php build_addon_tars.php CORE_CHECKOUT EXISTING_OUTPUT_DIRECTORY [ADDON_ID ...]\n");
    exit(2);
}

const HHVM = false;
const GOOGLE_APPENGINE = true;
// Retained upstream source is not a maintained/publishable Extended addon.
// The reviewed builder emits the managed export with mandatory Extended metadata.
$excluded_addons = array('member_xlsx_export', 'sheet72_pack', 'composr_homesite_support_credits', 'excel_support', 'nested_cpf_csv_lists', 'composr_release_build', 'git_status', 'performance_compile', 'stress_test', 'transcoder', 'transifex', 'twitter_feed_integration_block', 'user_sync', 'weather', 'workflows', 'addon_publish', 'cloudinary', 'composr_homesite');
$requested_ids = array_slice($argv, 3);
foreach ($requested_ids as $id) {
    if (in_array($id, $excluded_addons, true)) {
        fwrite(STDERR, "Addon excluded by Extended maintenance policy: $id\n");
        exit(2);
    }
}
function running_script($name) { return false; }
$GLOBALS['DEV_MODE'] = false;
$GLOBALS['SITE_INFO'] = array('prefer_direct_code_call' => '1');
$GLOBALS['FORUM_DRIVER'] = new class {
    public function get_theme() { return 'default'; }
};

function get_file_base() { return $GLOBALS['source']; }
function get_custom_file_base() { return $GLOBALS['output']; }
function get_param_string($name, $default = null) { return $default; }
function get_param_integer($name, $default = null) { return $default; }
function sync_file($filename) {}
function cms_srv($name) { return ''; }
function warn_exit($message) { throw new RuntimeException((string) $message); }
function do_lang_tempcode($key, ...$details) { return implode(' ', array_merge(array($key), $details)); }

function filter_naughty($path)
{
    if (!preg_match('~\A[^/\x00-\x1f\x7f:]+(?:/[^/\x00-\x1f\x7f:]+)*\z~D', $path)
        || str_contains($path, chr(92))
        || array_intersect(explode('/', $path), array('.', '..'))) {
        throw new RuntimeException("Invalid package path: $path");
    }
    return $path;
}

function filter_naughty_harsh($path, $preg = false) { return filter_naughty($path); }

function require_code($name)
{
    $name = filter_naughty($name);
    $custom = get_file_base() . '/sources_custom/' . $name . '.php';
    require_once is_file($custom) ? $custom : get_file_base() . '/sources/' . $name . '.php';
}

function require_package_file($path)
{
    $full = get_file_base() . '/' . filter_naughty($path);
    if (realpath($full) !== $full || !is_file($full) || !is_readable($full)) {
        throw new RuntimeException("Missing or unsupported source file: $path");
    }
    // The signed catalogue accepts standard USTAR paths, without GNU LongLink records.
    if (strlen($path) > 100 && (!function_exists('tar_split_ustar_path') || tar_split_ustar_path($path) === null)) {
        throw new RuntimeException("Path exceeds the catalogue-compatible TAR limit: $path");
    }
}

foreach (array('global3', 'zones', 'version', 'version2', 'addons', 'addons2', 'tar') as $module) {
    require_code($module);
}

// Direct audits of the same checkout must match build_reviewed_addons.py.
// A standalone source snapshot without Git metadata has a stable zero fallback.
$epoch = getenv('SOURCE_DATE_EPOCH');
if ($epoch === false && file_exists($source . '/.git')) {
    $git = proc_open(['git', '-C', $source, 'show', '-s', '--format=%ct', 'HEAD'],
        [1 => ['pipe', 'w']], $pipes);
    if (!is_resource($git)) {
        fwrite(STDERR, "Cannot read Core commit time. Set SOURCE_DATE_EPOCH explicitly.\n");
        exit(2);
    }
    $epoch = trim(stream_get_contents($pipes[1]));
    fclose($pipes[1]);
    if (proc_close($git) !== 0) {
        fwrite(STDERR, "Cannot read Core commit time. Set SOURCE_DATE_EPOCH explicitly.\n");
        exit(2);
    }
} elseif ($epoch === false) {
    $epoch = '0';
}
if (!preg_match('/\A[0-9]{1,10}\z/', $epoch) || (int) $epoch > 077777777777) {
    fwrite(STDERR, "Invalid SOURCE_DATE_EPOCH for a USTAR timestamp.\n");
    exit(2);
}
$epoch = (int) $epoch;

// Core takes UID/GID from sources/global.php and .editfrom times directly from
// disk. Canonicalise only our private, uncompressed Core output before rename.
// Verify each original checksum before replacing it. Never rewrite payload blocks.
function canonicalise_addon_tar(string $path, int $epoch): void
{
    $stream = fopen($path, 'r+b');
    if ($stream === false) {
        throw new RuntimeException('Cannot open staged archive.');
    }
    try {
        $zero = str_repeat("\0", 512);
        $offset = 0;
        while (true) {
            $header = fread($stream, 512);
            if ($header === $zero) {
                if ($offset === 0 || fread($stream, 512) !== $zero || fread($stream, 1) !== '') {
                    throw new RuntimeException('Invalid Core TAR end marker.');
                }
                break;
            }
            if (strlen($header) !== 512 || substr($header, 257, 5) !== 'ustar'
                || !in_array($header[156], ["\0", '0'], true)) {
                throw new RuntimeException('Unexpected Core TAR header.');
            }
            $size = trim(substr($header, 124, 12));
            $checksum = trim(substr($header, 148, 8));
            $header = substr_replace($header, '        ', 148, 8);
            if (!preg_match('/\A[0-7]+\z/', $size) || !preg_match('/\A[0-7]+\z/', $checksum)
                || tar_crc($header) !== octdec($checksum)) {
                throw new RuntimeException('Invalid Core TAR size or checksum.');
            }
            $header = substr_replace($header, str_repeat("0000000\0", 2), 108, 16);
            $header = substr_replace($header, sprintf('%011o', $epoch) . chr(0), 136, 12);
            $header = substr_replace($header, pack('a8', decoct(tar_crc($header)) . ' '), 148, 8);
            if (fseek($stream, $offset) !== 0 || fwrite($stream, $header) !== 512) {
                throw new RuntimeException('Failed to write Core TAR header.');
            }
            $offset += 512 + file_size_to_tar_block_size(octdec($size));
            if (fseek($stream, $offset) !== 0) {
                throw new RuntimeException('Failed to seek to next Core TAR header.');
            }
        }
        if (!fflush($stream)) {
            throw new RuntimeException('Failed to flush Core TAR headers.');
        }
    } finally {
        fclose($stream);
    }
}

// Do not silently use an older create_addon API.
$export_parameters = (new ReflectionFunction('create_addon'))->getParameters();
if (!isset($export_parameters[15]) || $export_parameters[15]->getName() !== 'metadata_mtime') {
    fwrite(STDERR, "Core create_addon lacks generated metadata timestamp support.\n");
    exit(2);
}

$registry = $source . '/sources_custom/hooks/systems/addon_registry/';
$ids = $requested_ids;
if ($ids === array()) {
    $ids = array_map(static fn ($path) => basename($path, '.php'), glob($registry . '*.php'));
    $ids = array_values(array_diff($ids, $excluded_addons));
}
if ($ids === array()) {
    fwrite(STDERR, "No non-bundled addon registry hooks found.\n");
    exit(2);
}

$failed = false;
foreach (array_unique($ids) as $id) {
    $stage = null;
    try {
        if (!preg_match('/\A[A-Za-z0-9_]+\z/', $id) || !is_file($registry . $id . '.php')
            || is_file($source . '/sources/hooks/systems/addon_registry/' . $id . '.php')) {
            throw new RuntimeException('Expected a non-bundled addon registry hook.');
        }
        require_package_file('sources_custom/hooks/systems/addon_registry/' . $id . '.php');
        $info = read_addon_info($id, false, null, null, $registry . $id . '.php');
        $files = array_values(array_filter($info['files'], static fn ($file) => $file !== 'addon.inf' && !str_ends_with($file, '.editfrom')));
        if ($files === array() || count($files) !== count(array_unique($files))) {
            throw new RuntimeException('Expected a non-empty list of unique payload files.');
        }
        foreach ($files as $file) {
            require_package_file($file);
            if (file_exists($source . '/' . $file . '.editfrom')) {
                require_package_file($file . '.editfrom');
            }
            if (preg_match('~^themes/(?!default/|admin/)[^/]+/theme\.ini$~', $file)) {
                throw new RuntimeException('Theme export requires a configured Composr site.');
            }
        }

        // Reviewed revisions retain the CMS series filename. create_addon
        // records the actual revision in addon.inf for upgrade detection.
        $revisions = array('bankr' => '10.01', 'banner_click_points' => '10.01', 'community_billboard' => '10.01', 'composer' => '10.01', 'extended_media_rendering' => '10.01', 'openid' => '10.01', 'referrals' => '10.05', 'stealr' => '10.01', 'translation' => '10.01', 'transliteration' => '10.01', 'youtube_channel_integration_block' => '10.01');
        $filename = (isset($revisions[$id]) && strval($info['version']) === $revisions[$id])
            ? $id . '-10.x.tar'
            : $id . '-' . get_version_branch(floatval($info['version'])) . '.tar';
        $stage = '.addon-build-' . bin2hex(random_bytes(12));
        if (!mkdir($output . '/' . $stage, 0700)) {
            throw new RuntimeException('Could not create a staging directory.');
        }
        create_addon(
            $filename, $files, $info['name'], implode(',', $info['incompatibilities']),
            implode(',', $info['dependencies']), $info['author'], $info['organisation'],
            $info['version'], $info['category'], implode("\n", $info['copyright_attribution']),
            $info['licence'], $info['description'], $stage, null, $source, $epoch
        );
        $archive = $output . '/' . $stage . '/' . $filename;
        canonicalise_addon_tar($archive, $epoch);
        if (!chmod($archive, 0644) || !rename($archive, $output . '/' . $filename)) {
            throw new RuntimeException('Could not move the archive into the output directory.');
        }
        echo $filename . "\n";
    } catch (Throwable $error) {
        fwrite(STDERR, $id . ': ' . $error->getMessage() . "\n");
        $failed = true;
    } finally {
        if ($stage !== null && is_dir($output . '/' . $stage)) {
            foreach (glob($output . '/' . $stage . '/*.tar') as $temporary) {
                unlink($temporary);
            }
            rmdir($output . '/' . $stage);
        }
    }
}
exit($failed ? 1 : 0);

