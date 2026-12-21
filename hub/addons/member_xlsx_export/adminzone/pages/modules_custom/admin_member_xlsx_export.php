<?php
class Module_admin_member_xlsx_export
{
    public function info()
    {
        return ['author' => 'Extended', 'organisation' => 'Extended', 'hacked_by' => null,
            'hack_version' => null, 'version' => 2, 'update_require_upgrade' => true, 'locked' => false];
    }

    public const EXPLICIT_INSTALL_ONLY = true;

    public function install($upgrade_from = null, $upgrade_from_hack = null, $upgrade_from_version = null)
    {
        require_once get_file_base() . '/sources_custom/member_xlsx_export_recovery.php';
        \Extended\MemberXlsx\Recovery::migrate((int)$upgrade_from, 2);
    }

    public function uninstall()
    {
        // Retain grants, job history and unresolved recovery markers.
    }

    public function run()
    {
        // Keep the lock through permission checks, review, listing and download.
        $base = get_file_base();
        $lock = @fopen($base, 'rb');
        $message = 'Spreadsheet maintenance in progress. Try again later.';
        if (!$lock) {
            return make_string_tempcode($message);
        }
        try {
            if (!flock($lock, LOCK_SH | LOCK_NB)) {
                return make_string_tempcode($message);
            }
            clearstatcache();
            foreach (['extended-addon-maintenance.tmp', 'upgrader.cms.tmp', 'upgrader.tmp'] as $name) {
                $path = $base . '/data_custom/' . $name;
                if (is_link($path) || file_exists($path)) {
                    return make_string_tempcode($message);
                }
            }
            require_once $base . '/sources_custom/member_xlsx_export_recovery.php';
            if (!\Extended\MemberXlsx\Recovery::available(2)) {
                return make_string_tempcode($message);
            }
            return $this->runAvailable();
        } finally {
            fclose($lock);
        }
    }

    private function runAvailable()
    {
        require_code('hooks/systems/tasks/member_xlsx_export');
        require_once get_file_base() . '/sources_custom/member_xlsx_export_recovery.php';
        $owner = get_member();
        if (!Hook_task_member_xlsx_export::allowed($owner)) {
            return make_string_tempcode('Export unavailable');
        }
        $db = $GLOBALS['SITE_DB'];
        $title = get_screen_title('MEMBERS');
        // An Admin Zone login can POST back to this page without an export action.
        if ($_SERVER['REQUEST_METHOD'] === 'POST' && isset($_POST['sheet_action'])) {
            $action = post_param_string('sheet_action');
            $optIn = post_param_integer('only_allowed', 0) === 1;
            if (in_array($action, ['archive', 'cancel', 'retry'], true)) {
                require_code('csrf_filter');
                if (!csrf_filter_active() || post_param_integer('confirm_review', 0) !== 1) {
                    return make_string_tempcode('Review confirmation required.');
                }
                check_csrf_token(post_param_string('csrf_token'));
                $result = \Extended\MemberXlsx\Recovery::resolve($owner, post_param_integer('job'),
                    $action, post_param_string('snapshot'));
                return make_string_tempcode(match ($result) {
                    'archived' => 'Journal archived. The next tick will check durable requests.',
                    'retried' => 'Export requeued.',
                    'cancelled' => 'Export cancelled.',
                    'full' => 'Journal archive full. Preserve evidence and contact the operator.',
                    default => 'Review unavailable or changed. Refresh and try again.',
                });
            }
            if ($action === 'queue') {
                require_once get_file_base() . '/sources_custom/member_xlsx_export_recovery.php';
                $id = \Extended\MemberXlsx\Recovery::enqueue($owner, $optIn);
                if (!is_int($id)) {
                    return make_string_tempcode(match ($id) {
                        'owner' => 'Your limit of 8 outstanding exports has been reached.',
                        'site' => 'The site limit of 32 outstanding exports has been reached.',
                        'damaged' => 'The scheduler journal needs administrator review.',
                        default => 'The export queue is busy or unavailable. Try again later.',
                    });
                }
                return make_string_tempcode('Queued XLSX #' . strval($id)
                    . ' <a href="?page=admin_member_xlsx_export">Check downloads</a>');
            }
            if ($action === 'now' || $action === 'collect') {
                try {
                    Hook_task_member_xlsx_export::download($owner, $action === 'now' ? null : post_param_integer('job'), $optIn);
                } catch (OverflowException $e) {
                    return make_string_tempcode('This workbook exceeds 1 MiB. Narrow the selection or use the verified member CSV export with the same filters. Queuing has the same size limit.');
                }
            }
            return make_string_tempcode('Workbook unavailable');
        }
        require_code('csrf_filter');
        $token = escape_html(generate_csrf_token());
        $html = '<form method="post"><input type="hidden" name="csrf_token" value="' . $token . '" />'
            . '<p>Member XLSX export (ID and Username)</p>'
            . '<p>For more than 10,000 members, use the queue. Both options have a 1 MiB workbook limit. Queued files expire 10 minutes after completion.</p>'
            . '<label><input type="checkbox" name="only_allowed" value="1" checked="checked" /> Newsletter opt-ins only</label>'
            . '<button name="sheet_action" value="now">Download XLSX</button>'
            . '<button name="sheet_action" value="queue">Queue XLSX</button></form>';
        foreach ($db->query_select('member_xlsx_export_jobs', ['id', 'job_state', 'expires_at'], ['owner_id' => $owner], ' ORDER BY id DESC', 10) as $row) {
            $id = strval($row['id']);
            $state = $row['job_state'];
            if ($state === 'ready' && $row['expires_at'] <= time()) {
                $state = 'expired';
            }
            if ($state === 'too_large') {
                $state = 'exceeds 1 MiB. Narrow the selection or use the verified member CSV export with the same filters.';
            }
            $html .= '<p>Job #' . $id . ' ' . escape_html($state) . '</p>';
            if ($row['job_state'] === 'ready' && $row['expires_at'] > time()) {
                $html .= '<form method="post"><input type="hidden" name="csrf_token" value="' . $token . '" />'
                    . '<input type="hidden" name="job" value="' . $id . '" />'
                    . '<button name="sheet_action" value="collect">Download #' . $id . '</button></form>';
            }
        }
        return make_string_tempcode($html . \Extended\MemberXlsx\Recovery::controls($owner, $token));
    }
}
