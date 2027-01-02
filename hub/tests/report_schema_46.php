<?php
/** Test the current module upgrade paths with captured schema operations only. */
if (PHP_SAPI !== 'cli' || $argc !== 2) exit(2);
require $argv[1] . '/site/pages/modules_custom/report_content.php';
$module = new Module_report_content();
if ($module->info()['version'] !== 6 || $module->info()['locked'] !== false) exit(1);
foreach ([null, 1, 2, 3, 4, 5, 6] as $from) {
    $SITE_DB = new class {
        public array $ops = [];
        public function table_exists($table, $real) { return false; }
        public function create_table($table, $fields) { $this->ops[] = $table; }
        public function create_index($table, $index, $fields) { $this->ops[] = $index; }
        public function alter_table_field(...$args) { $this->ops[] = $args; }
    };
    $expected = [];
    if ($from === null) $expected = ['reported_content', 'reported_already'];
    elseif ($from < 3) $expected[] = ['reported_content', 'r_session_id', 'ID_TEXT'];
    if ($from === null || $from < 4) array_push($expected, 'report_rounds', 'report_entries');
    if ($from === null || $from < 5) $expected[] = 'report_guest_review';
    if ($from === null || $from < 6) array_push($expected, 'report_limits', 'report_audit', 'report_item');
    $module->install($from);
    if ($SITE_DB->ops !== $expected) exit(1);
    $module->uninstall();
    if ($SITE_DB->ops !== $expected) exit(1);
}
echo "PASS schema 6\n";
