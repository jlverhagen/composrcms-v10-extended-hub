<?php
// Dedicated schedule only. Never process exports in the general tick.
class Hook_cron_member_xlsx_export
{
    public function run()
    {
        if (get_param_string('limit_hook', '') !== 'member_xlsx_export' || get_param_integer('force', 0) !== 0) {
            return;
        }
        // Share Core's site lock through dispatch, expiry and scratch recovery.
        $base = get_file_base();
        $lock = @fopen($base, 'rb');
        if (!$lock) {
            return;
        }
        try {
            if (!flock($lock, LOCK_SH | LOCK_NB)) {
                return;
            }
            clearstatcache();
            foreach (['extended-addon-maintenance.tmp', 'upgrader.cms.tmp', 'upgrader.tmp'] as $name) {
                $path = $base . '/data_custom/' . $name;
                if (is_link($path) || file_exists($path)) {
                    return;
                }
            }
            $this->dispatch();
        } finally {
            fclose($lock);
        }
    }

    private function dispatch()
    {
        require_code('hooks/systems/tasks/member_xlsx_export');
        require_once get_file_base() . '/sources_custom/member_xlsx_export_recovery.php';
        if (!\Extended\MemberXlsx\Recovery::available(2)
            || in_array(\Extended\MemberXlsx\Recovery::tick(), ['busy', 'migrating'], true)) {
            return;
        }
        Hook_task_member_xlsx_export::expire();
        require_once get_file_base() . '/sources_custom/member_xlsx_export_scratch.php';
        \Extended\MemberXlsx\Scratch::recover();
    }
}
