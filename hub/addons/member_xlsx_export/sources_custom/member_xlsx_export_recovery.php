<?php
namespace Extended\MemberXlsx;

/** Only this dispatcher may execute durable spreadsheet requests. */
final class Recovery
{
    private const FILE_COUNTS = [1 => 5, 2 => 8];
    private const MIGRATION = 'member_xlsx_export_migration';
    private const GRANTS = 'member_xlsx_export_grants';
    private const JOBS = 'member_xlsx_export_jobs';

    private static function exclusive(callable $work, int $wait = 0)
    {
        $db = $GLOBALS['SITE_DB'];
        if (addon_installed('excel_support') || addon_installed('sheet72_pack')) {
            throw new \RuntimeException('Conflicting spreadsheet installation');
        }
        if ((int)$db->query_value_if_there("SELECT GET_LOCK('member_xlsx_export',$wait)") !== 1) {
            return 'busy';
        }
        try {
            return $work($db);
        } finally {
            $db->query_value_if_there("SELECT RELEASE_LOCK('member_xlsx_export')");
        }
    }

    private static function marker($db, string $name): ?string
    {
        return $db->query_select_value_if_there('values', 'the_value', ['the_name' => $name]);
    }

    private static function record($db, string $name, ?string $value): void
    {
        $key = ['the_name' => $name];
        if ($value === null) {
            $db->query_delete('values', $key);
        } elseif (self::marker($db, $name) === null) {
            $db->query_insert('values', $key + ['the_value' => $value, 'date_and_time' => time()]);
        } else {
            $db->query_update('values', ['the_value' => $value, 'date_and_time' => time()], $key);
        }
    }

    private static function ensure(bool $ok): void
    {
        if (!$ok) {
            throw new \RuntimeException('Unexpected spreadsheet recovery state');
        }
    }

    /** Caller holds the shared site lock. Check durable state after worker exit. */
    public static function available(int $version): bool
    {
        $base = get_file_base();
        $journal = dirname($base) . '/extended-addon-private/extract-' . hash('sha256', $base) . '.json';
        foreach ([$journal, $journal . '.stage'] as $path) {
            if (is_link($path) || file_exists($path)) {
                return false;
            }
        }
        $db = $GLOBALS['SITE_DB'];
        $addon = ['addon_name' => 'member_xlsx_export'];
        if (self::marker($db, self::MIGRATION) !== null
            || (int)$db->query_select_value_if_there('modules', 'module_version',
                ['module_the_name' => 'admin_member_xlsx_export']) !== $version
            || !$db->query_select('addons', ['addon_name'], $addon)) {
            return false;
        }

        // Cached module and addon flags cannot establish complete registration.
        $registry = $base . '/sources_custom/hooks/systems/addon_registry/member_xlsx_export.php';
        if (!is_readable($registry)) {
            return false;
        }
        require_once $registry;
        $paths = (new \Hook_addon_registry_member_xlsx_export())->get_file_list();
        $owned = array_column($db->query_select('addons_files', ['filename'], $addon), 'filename');
        sort($paths);
        sort($owned);
        if ($owned !== $paths || count($paths) !== (self::FILE_COUNTS[$version] ?? 0)) {
            return false;
        }
        foreach ($paths as $path) {
            if (!is_file($base . '/' . $path)) {
                return false;
            }
        }
        return true;
    }

    public static function migrate(int $from, int $to): void
    {
        $result = self::exclusive(function ($db) use ($from, $to) {
            self::ensure(in_array([$from, $to], [[0,1], [0,2], [1,2]], true));
            $plan = $from . '-' . $to;
            $pending = self::marker($db, self::MIGRATION);
            if ($pending === null) {
                foreach ($from ? [self::JOBS] : [self::GRANTS, self::JOBS] as $table) {
                    self::ensure(!$db->table_exists($table, true)
                        && !$db->query_select('db_meta', ['m_name'], ['m_table' => $table])
                        && !$db->query_select('db_meta_indices', ['i_name'], ['i_table' => $table]));
                }
                self::record($db, self::MIGRATION, $plan);
            } else {
                self::ensure($pending === $plan);
            }
            self::table($db, self::GRANTS, ['owner_id' => '*MEMBER', 'enabled' => 'BINARY'], !$from);
            if ($to === 2) {
                self::table($db, self::JOBS, ['id' => '*AUTO', 'owner_id' => 'MEMBER',
                    'job_state' => 'ID_TEXT', 'job_payload' => 'LONG_TEXT', 'expires_at' => 'TIME'], true);
                self::index($db, 'owner_jobs', ['owner_id', 'id']);
                self::index($db, 'expiry', ['job_state', 'expires_at']);
            }
            return 'complete';
        });
        self::ensure($result === 'complete');
    }

    public static function finish(int $version, array $paths): void
    {
        $result = self::exclusive(function ($db) use ($version, $paths) {
            $pending = self::marker($db, self::MIGRATION);
            $addon = ['addon_name' => 'member_xlsx_export'];
            self::ensure($pending === null || in_array($pending, $version === 1 ? ['0-1'] : ['0-2', '1-2'], true));
            self::ensure((int)$db->query_select_value_if_there('modules', 'module_version',
                ['module_the_name' => 'admin_member_xlsx_export']) === $version);
            $info = read_addon_info('member_xlsx_export');
            sort($paths);
            sort($info['files']);
            self::ensure($info['files'] === $paths && count($paths) === (self::FILE_COUNTS[$version] ?? 0));
            foreach ($paths as $path) {
                self::ensure(is_file(get_file_base() . '/' . $path));
                foreach ($db->query_select('addons_files', ['addon_name'], ['filename' => $path]) as $owner) {
                    self::ensure($owner['addon_name'] === 'member_xlsx_export');
                }
            }
            if (!$db->query_select('addons', ['addon_name'], $addon)) {
                // A registry file alone makes Core try an upgrade on fresh retry.
                self::ensure($pending === '0-' . $version
                    && !$db->query_select('addons_files', ['filename'], $addon)
                    && !$db->query_select('addons_dependencies', ['addon_name'], $addon));
                reinstall_addon_soft('member_xlsx_export');
            }
            $registered = array_column($db->query_select('addons_files', ['filename'], $addon), 'filename');
            sort($registered);
            self::ensure($registered === $paths);
            if ($pending !== null) {
                self::record($db, self::MIGRATION, null);
            }
            return 'complete';
        });
        self::ensure($result === 'complete');
    }

    private const BRIDGE = 'member_xlsx_export_bridge';

    private const OWNER_LIMIT = 8;
    private const SITE_LIMIT = 32;
    private const HISTORY = 64;
    private const REVIEW = 'member_xlsx_export_review_';
    private const ARCHIVE = 'member_xlsx_export_damage_';
    private const JOURNAL = '/^([1-9]\d{0,9}):([1-9]\d{0,9}):([01]):([0-3]):([a-f0-9]{32})$/D';

    private static function parse(string $marker): ?array
    {
        if (!preg_match(self::JOURNAL, $marker, $m) || (int)$m[1] > 4294967295 || (int)$m[2] > 2147483647) {
            return null;
        }
        return $m;
    }

    /** Serialize admission with dispatch and review on the same MariaDB connection. */
    public static function enqueue(int $owner, bool $optIn): int|string
    {
        return self::exclusive(function ($db) use ($owner, $optIn) {
            if (!\Hook_task_member_xlsx_export::allowed($owner) || self::marker($db, self::MIGRATION) !== null) {
                return 'unavailable';
            }
            $marker = self::marker($db, self::BRIDGE);
            if ($marker !== null && self::parse($marker) === null) {
                return 'damaged';
            }
            $active = "BINARY job_state IN ('waiting','queued_in','queued_all','blocked_in','blocked_all','ready')";
            if ((int)$db->query_select_value(self::JOBS, 'COUNT(*)', ['owner_id' => $owner], ' AND ' . $active) >= self::OWNER_LIMIT) {
                return 'owner';
            }
            if ((int)$db->query_select_value(self::JOBS, 'COUNT(*)', null, 'WHERE ' . $active) >= self::SITE_LIMIT) {
                return 'site';
            }
            return (int)$db->query_insert(self::JOBS, [
                'owner_id' => $owner, 'job_state' => $optIn ? 'queued_in' : 'queued_all',
                'job_payload' => '', 'expires_at' => 0,
            ], true);
        }, 2);
    }

    /** Only empty terminal rows are disposable. Skip a live acknowledgement or unresolved evidence. */
    private static function prune($db): void
    {
        if (get_param_integer('force', 0) !== 0 || self::marker($db, self::BRIDGE) !== null) {
            return;
        }
        $prefix = $db->get_table_prefix();
        $rows = $db->query_select(self::JOBS, ['id', 'job_state'], null,
            "WHERE BINARY job_state IN ('expired','failed','too_large','denied','cancelled') AND LENGTH(job_payload)=0"
            . " AND NOT EXISTS (SELECT 1 FROM " . $prefix . "values v WHERE v.the_name=CONCAT('member_xlsx_export_review_',"
            . $prefix . self::JOBS . ".id)) ORDER BY id DESC", 16, self::HISTORY);
        foreach ($rows as $row) {
            $db->query_delete(self::JOBS, $row + ['job_payload' => ''], '', 1);
        }
    }

    private static function reviewer(int $owner): bool
    {
        return $GLOBALS['FORUM_DRIVER']->is_super_admin($owner);
    }

    /** Never render marker contents, task arguments, references or workbook data. */
    private static function snapshot($db, int $owner, int $id): ?array
    {
        $bridge = self::marker($db, self::BRIDGE);
        if ($id === 0) {
            if (!self::reviewer($owner) || $bridge === null || self::parse($bridge) !== null) {
                return null;
            }
            return [hash('sha256', serialize([$owner, $bridge])), 'Damaged scheduler journal', ['archive' => 'Archive damaged journal']];
        }
        if ($bridge !== null) {
            return null;
        }
        $job = ['id' => $id, 'owner_id' => $owner];
        $state = $db->query_select_value_if_there(self::JOBS, 'job_state', $job, ' AND LENGTH(job_payload)=0');
        if (!in_array($state, ['blocked_in', 'blocked_all'], true)) {
            return null;
        }
        $marker = self::marker($db, self::REVIEW . $id);
        $claim = $marker === null ? null : self::parse($marker);
        $filter = $state === 'blocked_in';
        $valid = $marker === null || ($claim !== null && (int)$claim[1] === $id && (int)$claim[2] === $owner
            && (int)$claim[3] === (int)$filter);
        $fields = ['id', 't_member_id', 't_locked', 't_send_notification', 't_secure_ref', 't_title', 't_hook', 't_args'];
        $rows = $db->query_select('task_queue', $fields, ['t_title' => 'Spreadsheet export #' . $id], ' ORDER BY id', 2);
        if ($claim !== null) {
            $rows = array_merge($rows, $db->query_select('task_queue', $fields, ['t_secure_ref' => $claim[5]], ' ORDER BY id', 2));
        }
        $actions = ['cancel' => 'Cancel export'];
        $label = 'Export #' . $id . ($filter ? ' (newsletter opt-ins)' : ' (all eligible members)');
        // A repaired claim must be the sole match by both title and reference.
        $restored = $claim !== null && count($rows) === 2 && $rows[0] === $rows[1]
            && $rows[0]['t_hook'] === 'member_xlsx_export' && $rows[0]['t_title'] === 'Spreadsheet export #' . $id
            && (int)$rows[0]['t_locked'] === 1 && (int)$rows[0]['t_send_notification'] === 0
            && (int)$rows[0]['t_member_id'] === $owner && $rows[0]['t_secure_ref'] === $claim[5]
            && $rows[0]['t_args'] === serialize([$owner, $id, $filter]);
        if ($valid && $claim !== null && (int)$claim[4] >= 3) {
            $label .= ' - retry limit reached';
        } elseif (!$valid || ($rows && !$restored)) {
            $label .= !$valid ? ' - damaged review record' : ' - conflicting task still present';
        } else {
            $actions['retry'] = 'Retry export';
        }
        return [hash('sha256', serialize([$job, $state, $marker, $rows])), $label, $actions];
    }

    public static function controls(int $owner, string $token): string
    {
        $db = $GLOBALS['SITE_DB'];
        if (!\Hook_task_member_xlsx_export::allowed($owner)
            || self::marker($db, self::MIGRATION) !== null) {
            return '';
        }
        $blocked = $db->query_select(self::JOBS, ['id'], ['owner_id' => $owner],
            " AND job_state IN ('blocked_in','blocked_all') ORDER BY id", self::OWNER_LIMIT);
        $html = '';
        foreach (array_merge([0], array_column($blocked, 'id')) as $id) {
            $view = self::snapshot($db, $owner, (int)$id);
            if ($view === null) {
                continue;
            }
            [$stamp, $label, $actions] = $view;
            $html .= '<form method="post"><p>' . escape_html($label) . '</p>'
                . '<input type="hidden" name="csrf_token" value="' . $token . '" />'
                . '<input type="hidden" name="job" value="' . (int)$id . '" />'
                . '<input type="hidden" name="snapshot" value="' . $stamp . '" />'
                . '<label><input type="checkbox" name="confirm_review" value="1" required="required" />'
                . ' I have reviewed this action. Existing Core tasks will remain untouched.</label>';
            foreach ($actions as $action => $caption) {
                $html .= '<button name="sheet_action" value="' . $action . '">' . $caption . '</button>';
            }
            $html .= '</form>';
        }
        return $html === '' ? '' : '<h2>Review exports</h2>' . $html;
    }

    public static function resolve(int $owner, int $id, string $action, string $stamp): string
    {
        return self::exclusive(function ($db) use ($owner, $id, $action, $stamp) {
            if (!\Hook_task_member_xlsx_export::allowed($owner)
                || self::marker($db, self::MIGRATION) !== null) {
                return 'unavailable';
            }
            $view = self::snapshot($db, $owner, $id);
            if ($view === null || !isset($view[2][$action]) || !hash_equals($view[0], $stamp)) {
                return 'stale';
            }
            if ($action === 'archive') {
                // Atomic key change preserves the original bytes, even on MyISAM.
                $count = $db->query_select_value('values', 'COUNT(*)', null, "WHERE LEFT(the_name,26)='member_xlsx_export_damage_'");
                if ((int)$count >= 8) {
                    return 'full';
                }
                $db->query_update('values', ['the_name' => self::ARCHIVE . $owner . '_' . bin2hex(random_bytes(8))],
                    ['the_name' => self::BRIDGE], '', 1);
                return 'archived';
            }
            $job = ['id' => $id, 'owner_id' => $owner];
            $state = $db->query_select_value(self::JOBS, 'job_state', $job);
            $review = self::REVIEW . $id;
            if ($action === 'retry' && self::marker($db, $review) !== null) {
                // Move first. A stop before the state update returns to quarantine on the next tick.
                $db->query_update('values', ['the_name' => self::BRIDGE], ['the_name' => $review], '', 1);
            }
            $next = $action === 'retry' ? 'queued_' . substr($state, 8) : 'cancelled';
            $db->query_update(self::JOBS, ['job_state' => $next], $job + ['job_state' => $state, 'job_payload' => ''], '', 1);
            if ($action === 'cancel') {
                self::record($db, $review, null);
            }
            return $action === 'retry' ? 'retried' : 'cancelled';
        });
    }

    private const CURSOR = 'member_xlsx_export_last_owner';
    private static ?array $active = null;

    public static function owns(int $owner, int $id, bool $optIn): bool
    {
        return self::$active === [$owner, $id, $optIn];
    }

    /** Park only the affected request. Leave unfamiliar Core rows available for inspection. */
    private static function conflict($db, array $job, string $expected, ?string $marker): string
    {
        if ($marker !== null) {
            self::record($db, self::REVIEW . $job['id'], $marker);
        }
        $db->query_update(self::JOBS, ['job_state' => 'blocked_' . substr($expected, 7)],
            $job + ['job_state' => $expected], '', 1);
        self::record($db, self::BRIDGE, null);
        return 'changed';
    }

    /** One turn per owner, oldest queued request first. A live claim has bounded priority. */
    private static function bridge($db): string
    {
        $limit = get_param_string('limit_hook', '');
        if ($limit !== 'member_xlsx_export' || get_param_integer('force', 0) !== 0 || self::$active !== null) {
            return 'disabled';
        }
        $marker = self::marker($db, self::BRIDGE);
        if ($marker === null) {
            $last = (int)self::marker($db, self::CURSOR);
            $jobs = $db->query_select(self::JOBS, ['id', 'owner_id', 'job_state'], null,
                "WHERE BINARY job_state IN ('queued_in','queued_all') ORDER BY (owner_id>" . $last . ") DESC,owner_id,id", 1);
            if (!$jobs) {
                return 'idle';
            }
            $id = (int)$jobs[0]['id'];
            $owner = (int)$jobs[0]['owner_id'];
            $optIn = $jobs[0]['job_state'] === 'queued_in';
            $tries = 0;
            $ref = bin2hex(random_bytes(16));
        } else {
            $m = self::parse($marker);
            if ($m === null) {
                return 'damaged';
            }
            $id = (int)$m[1];
            $owner = (int)$m[2];
            $optIn = $m[3] === '1';
            $tries = (int)$m[4];
            $ref = $m[5];
        }
        self::record($db, self::CURSOR, (string)$owner);
        $job = ['id' => $id, 'owner_id' => $owner];
        $state = $db->query_select_value_if_there(self::JOBS, 'job_state', $job);
        $expected = $optIn ? 'queued_in' : 'queued_all';
        $key = ['t_hook' => 'member_xlsx_export', 't_title' => 'Spreadsheet export #' . $id];
        $args = serialize([$owner, $id, $optIn]);
        $rows = $db->query_select('task_queue', ['*'], $key, '', 2);
        if ($marker !== null) {
            $refs = $db->query_select('task_queue', ['id'], ['t_secure_ref' => $ref], '', 2);
            if (array_column($refs, 'id') !== array_column($rows, 'id')) {
                return self::conflict($db, $job, $expected, $marker);
            }
        }
        if ($rows) {
            $row = $rows[0];
            if (count($rows) !== 1 || $marker === null || $row['t_args'] !== $args
                || (int)$row['t_member_id'] !== $owner || $row['t_secure_ref'] !== $ref
                || (int)$row['t_locked'] !== 1 || (int)$row['t_send_notification'] !== 0
                || $row['t_hook'] !== $key['t_hook'] || $row['t_title'] !== $key['t_title']) {
                return self::conflict($db, $job, $expected, $marker);
            }
        }
        if ($state !== $expected && !in_array($state, ['ready', 'denied', 'failed', 'too_large', 'expired'], true)) {
            return self::conflict($db, $job, $expected, $marker);
        }
        if ($state !== $expected || $tries === 3) {
            if ($state === $expected) {
                $db->query_update(self::JOBS, ['job_state' => 'failed'], $job + ['job_state' => $expected]);
            }
            if ($rows) {
                $db->query_delete('task_queue', $key + ['id' => $row['id'], 't_secure_ref' => $ref], '', 1);
            }
            self::record($db, self::BRIDGE, null);
            return 'acknowledged';
        }
        $prefix = $id . ':' . $owner . ':' . (int)$optIn . ':';
        if ($marker === null) {
            self::record($db, self::BRIDGE, $prefix . '0:' . $ref);
        }
        if (!$rows) {
            // Generic cron and direct dispatch both skip locked tasks.
            $row = $key + ['t_args' => $args, 't_member_id' => $owner, 't_secure_ref' => $ref,
                't_send_notification' => 0, 't_locked' => 1];
            $row['id'] = $db->query_insert('task_queue', $row, true);
        }
        self::record($db, self::BRIDGE, $prefix . ($tries + 1) . ':' . $ref);
        // Core's generic runner creates a confirmed session and changes request-wide limits.
        // This private task has no notifications. Run the validated tuple without creating a session.
        require_code('files');
        require_code('hooks/systems/tasks/member_xlsx_export');
        try {
            self::$active = [$owner, $id, $optIn];
            (new \Hook_task_member_xlsx_export())->run($owner, $id, $optIn);
        } finally {
            self::$active = null;
        }
        $db->query_delete('task_queue', $key + ['id' => $row['id'], 't_secure_ref' => $ref,
            't_member_id' => $owner, 't_locked' => 1, 't_send_notification' => 0, 't_args' => $args], '', 1);
        self::record($db, self::BRIDGE, null);
        return 'processed';
    }

    private static function table($db, string $table, array $fields, bool $create): void
    {
        $key = ['m_table' => $table];
        $meta = array_column($db->query_select('db_meta', ['m_name', 'm_type'], $key), 'm_type', 'm_name');
        self::ensure(!array_diff_assoc($meta, $fields));
        if (!$db->table_exists($table, true)) {
            self::ensure($create);
            // Core records column metadata before issuing CREATE TABLE.
            if ($meta) {
                $db->query_delete('db_meta', $key);
            }
            $db->create_table($table, $fields);
            $meta = array_column($db->query_select('db_meta', ['m_name', 'm_type'], $key), 'm_type', 'm_name');
        }
        self::ensure($meta == $fields);
        $full = $db->get_table_prefix() . $table;
        $columns = $db->query('SHOW COLUMNS FROM ' . $full);
        self::ensure(array_column($columns, 'Field') === array_keys($fields));
        $types = ['*AUTO' => 'int unsigned', '*MEMBER' => 'int', 'MEMBER' => 'int',
            'ID_TEXT' => 'varchar(80)', 'LONG_TEXT' => 'longtext', 'TIME' => 'int unsigned', 'BINARY' => 'tinyint'];
        foreach ($columns as $column) {
            $type = $fields[$column['Field']];
            self::ensure(preg_replace('/^(tinyint|int)\(\d+\)/', '$1', $column['Type']) === $types[$type]
                && $column['Null'] === 'NO' && ($column['Key'] === 'PRI') === str_starts_with($type, '*')
                && $column['Extra'] === ($type === '*AUTO' ? 'auto_increment' : ''));
        }
    }

    private static function index($db, string $name, array $fields): void
    {
        $key = ['i_table' => self::JOBS, 'i_name' => $name];
        $meta = $db->query_select_value_if_there('db_meta_indices', 'i_fields', $key);
        self::ensure($meta === null || $meta === implode(',', $fields));
        $read = static function () use ($db, $name) {
            $rows = $db->query('SHOW INDEX FROM ' . $db->get_table_prefix() . self::JOBS);
            $actual = [];
            foreach ($rows as $row) {
                if ($row['Key_name'] === $name) {
                    self::ensure((int)$row['Non_unique'] === 1 && $row['Sub_part'] === null);
                    $actual[(int)$row['Seq_in_index']] = $row['Column_name'];
                }
            }
            ksort($actual);
            return array_values($actual);
        };
        if (!$read()) {
            // A metadata-only index makes Core skip CREATE INDEX on retry.
            if ($meta !== null) {
                $db->query_delete('db_meta_indices', $key + ['i_fields' => $meta]);
            }
            $db->create_index(self::JOBS, $name, $fields);
        }
        self::ensure($read() === $fields && $db->query_select_value_if_there('db_meta_indices', 'i_fields', $key) === implode(',', $fields));
    }

    public static function tick(): string
    {
        return self::exclusive(function ($db) {
            if (self::marker($db, self::MIGRATION) !== null) {
                return 'migrating';
            }
            self::prune($db);
            return self::bridge($db);
        });
    }
}
