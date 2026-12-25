<?php
// CLI companion for rehearse_pdf_distribution.py. All state belongs to the disposable run.
if (PHP_SAPI !== 'cli' || $argc !== 6) {
    exit(1);
}
list(, $core, $work, $index, $old, $new) = $argv;
require_once $core . '/sources/addon_install_policy.php';
require_once $core . '/sources_custom/extended_catalogue_high_water.php';
require_once $core . '/sources_custom/extended_addon_browser.php';
require_once $core . '/sources_custom/extended_addon_download.php';

umask(0077);
$dir = $work . '/state-' . $index;
if (!mkdir($dir, 0700)) {
    throw new RuntimeException('Expected fresh state directory');
}
$record = $dir . '/approval';
define('EXTENDED_CATALOGUE_HIGH_WATER_PATH', $record);
file_put_contents($record, '{"version":1,"sources":{}}');
touch($record . '.lock');
$keys = array('trial' => file_get_contents($work . '/public'));
$sources = array('extended-hub', 'extended-github-pilot', 'extended-mirror-pilot');
$verified = $rejected = 0;
foreach (array('old' => $old, 'new' => $new) as $phase => $root) {
    $config = array('schema_version' => 1, 'sources' => array());
    $entries = json_decode(file_get_contents($root . '/catalogue.json'), true, 512, JSON_THROW_ON_ERROR)['addons'];
    foreach ($sources as $id) {
        $base = $work . '/' . $phase . '/' . $id;
        $manifest = $base . '/catalogue.json';
        $signature = $base . '/catalogue.sig.json';
        extended_approve_catalogue_high_water($record, $id, file_get_contents($manifest),
            file_get_contents($signature), $keys, array('trial'));
        $config['sources'][] = array('id' => $id, 'enabled' => true, 'trusted_keys' => $keys,
            'allowed_key_ids' => array('trial'), 'manifest_path' => $manifest, 'signature_path' => $signature);
    }
    $result = extended_browser_load($config, null, $diagnostics);
    if (count($result['addons']) !== count($entries) * count($sources)) {
        throw new RuntimeException(json_encode($diagnostics));
    }
    foreach ($sources as $id) {
        foreach ($entries as $entry) {
            $name = $entry['id'];
            $row = $result['addons'][$id . ':' . $name];
            $url = ($id === 'extended-mirror-pilot') ? "https://mirror.invalid/$phase/$name-10.x.tar" : $entry['download_url'];
            if ($row['download_url'] !== $url || $row['sha256'] !== $entry['sha256']) {
                throw new RuntimeException('Unexpected source mapping for ' . $name);
            }
            extended_verify_local_addon_package($root . '/' . basename($url), $row['sha256'], $name);
            $verified++;
        }
    }
}
foreach ($sources as $id) {
    $base = $work . '/old/' . $id;
    try {
        extended_approve_catalogue_high_water($record, $id, file_get_contents($base . '/catalogue.json'),
            file_get_contents($base . '/catalogue.sig.json'), $keys, array('trial'));
        throw new RuntimeException('Old snapshot accepted');
    } catch (RuntimeException $e) {
        if (!str_contains($e->getMessage(), 'would roll back')) {
            throw $e;
        }
        $rejected++;
    }
}
if (extended_browser_load($config) !== $result) {
    throw new RuntimeException('Approval changed after rollback refusal');
}
echo PHP_VERSION . " verified=$verified rollback_refusals=$rejected\n";
