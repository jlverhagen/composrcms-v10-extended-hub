<?php
// Deliver only to the authorised owner. No public files or attachments.
class Hook_task_member_xlsx_export
{
    public static function allowed(int $owner): bool
    {
        return $owner === get_member() && self::eligible($owner);
    }

    private static function eligible(int $owner): bool
    {
        $db = $GLOBALS['SITE_DB'];
        return !addon_installed('excel_support') && !addon_installed('sheet72_pack')
            && !is_guest($owner)
            && $GLOBALS['FORUM_DRIVER']->is_super_admin($owner)
            && $GLOBALS['FORUM_DB']->query_select_value_if_there('f_members', 'id', [
                'id' => $owner, 'm_validated' => 1, 'm_is_perm_banned' => 0,
            ]) !== null
            && has_zone_access($owner, 'adminzone')
            && has_actual_page_access($owner, 'admin_cns_members', 'adminzone')
            && has_actual_page_access($owner, 'admin_member_xlsx_export', 'adminzone')
            && $db->query_select_value_if_there('member_xlsx_export_grants', 'owner_id', ['owner_id' => $owner, 'enabled' => 1]) !== null;
    }

    private static function generate(int $owner, bool $optIn)
    {
        if (!self::eligible($owner)) {
            return null;
        }
        require_once get_file_base() . '/sources_custom/member_xlsx_export_scratch.php';
        return \Extended\MemberXlsx\Scratch::during(fn() => self::render($optIn));
    }

    private static function render(bool $optIn)
    {
        require_code('hooks/systems/tasks/download_member_csv');
        require_once get_file_base() . '/sources_custom/member_xlsx_export_workbook.php';
        require_once get_file_base() . '/sources_custom/member_xlsx_export_adapter.php';
        require_code('cns_members');
        require_code('cns_groups');
        require_lang('cns');
        $task = new Hook_task_download_member_csv();
        $input = \Extended\MemberXlsx\Scratch::stream();
        if (!$input) {
            throw new RuntimeException('CSV unavailable');
        }
        try {
            $task->write_member_csv($input, $optIn, ['ID', 'Username'], [], 8388608);
            [$file] = \Extended\MemberXlsx\MemberExport::prepareDownload($input);
            try {
                return self::readSpool($file);
            } finally {
                fclose($file);
            }
        } finally {
            fclose($input);
        }
    }

    /** Read a completed, rewound workbook without emitting partial bytes. */
    public static function readSpool($file): string
    {
        $size = fstat($file)['size'];
        if ($size < 1) {
            throw new RuntimeException('Empty workbook');
        }
        if ($size > 1048576) {
            throw new OverflowException('Workbook size limit');
        }
        $bytes = stream_get_contents($file);
        if ($bytes === false || strlen($bytes) !== $size) {
            throw new RuntimeException('Incomplete workbook');
        }
        return $bytes;
    }

    // Run from the isolated scheduler. Expired payloads become inaccessible
    // independently of cleanup. Retain job metadata for the acceptance log.
    public static function expire(): int
    {
        $db = $GLOBALS['SITE_DB'];
        $end = ' AND expires_at<=' . strval(time());
        $where = ['job_state' => 'ready'];
        $count = (int)$db->query_select_value('member_xlsx_export_jobs', 'COUNT(*)', $where, $end);
        if ($count) {
            $db->query_update('member_xlsx_export_jobs', ['job_state' => 'expired', 'job_payload' => ''], $where, $end);
        }
        return $count;
    }

    public function run(int $owner, int $id, bool $optIn)
    {
        $db = $GLOBALS['SITE_DB'];
        if (!class_exists(\Extended\MemberXlsx\Recovery::class, false)
                || !\Extended\MemberXlsx\Recovery::owns($owner, $id, $optIn)) {
            return null;
        }
        $where = ['id' => $id, 'owner_id' => $owner, 'job_state' => ($optIn ? 'queued_in' : 'queued_all')];
        if ($db->query_select_value_if_there('member_xlsx_export_jobs', 'id', $where) === null) {
            return null;
        }
        $update = ['job_state' => 'denied'];
        try {
            $bytes = self::generate($owner, $optIn);
            if ($bytes !== null && self::eligible($owner)) {
                $update = ['job_state' => 'ready', 'job_payload' => base64_encode($bytes), 'expires_at' => time() + 600];
            }
        } catch (OverflowException $e) {
            $update = ['job_state' => 'too_large'];
        } catch (Throwable $e) {
            $update = ['job_state' => 'failed'];
        }
        $db->query_update('member_xlsx_export_jobs', $update, $where, '', 1);
        return null;
    }

    public static function download(int $owner, ?int $id, bool $optIn)
    {
        if (!self::allowed($owner)) {
            return false;
        }
        if ($id === null) {
            $bytes = self::generate($owner, $optIn);
        } else {
            $rows = $GLOBALS['SITE_DB']->query_select('member_xlsx_export_jobs', ['job_payload'], [
                'id' => $id, 'owner_id' => $owner, 'job_state' => 'ready',
            ], ' AND expires_at>' . strval(time()), 1);
            $bytes = isset($rows[0]) ? base64_decode($rows[0]['job_payload'], true) : false;
        }
        if (!$bytes || !self::allowed($owner)) {
            return false;
        }
        cms_ob_end_clean();
        header('Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
        header('Content-Disposition: attachment; filename="members-' . date('Y-m-d') . '.xlsx"');
        header('Cache-Control: private, no-store');
        header('X-Content-Type-Options: nosniff');
        header('Content-Length: ' . strlen($bytes));
        echo $bytes;
        $GLOBALS['SCREEN_TEMPLATE_CALLED'] = '';
        exit;
    }
}
